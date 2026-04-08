from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple, Union

from .config import CommandSpec, MonitorConfig, RepairStrategyConfig, TaskConfig, ValidateConfig
from .detect import detect_ai_tool, is_repair_in_progress, repair_lock_path


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def slugify(value: str) -> str:
    cleaned = []
    for char in value:
        if char.isalnum() or char in {"-", "_"}:
            cleaned.append(char.lower())
        else:
            cleaned.append("-")
    slug = "".join(cleaned).strip("-")
    return slug or "task"


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_json(path: Path, default: Dict[str, object]) -> Dict[str, object]:
    if not path.exists():
        return dict(default)
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Mapping[str, object]) -> None:
    ensure_directory(path.parent)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def task_state_path(config: MonitorConfig, task: TaskConfig) -> Path:
    return config.state_dir / "tasks" / (slugify(task.name) + ".json")


def task_run_dir(config: MonitorConfig, task: TaskConfig) -> Path:
    return config.state_dir / "runs" / slugify(task.name)


def task_log_dir(config: MonitorConfig, task: TaskConfig) -> Path:
    return config.state_dir / "logs" / slugify(task.name)


def report_base_path(config: MonitorConfig, incident_id: str) -> Path:
    return config.reports_dir / incident_id


def display_command(command: CommandSpec) -> str:
    if isinstance(command, str):
        return command
    return shlex.join(command)


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


def format_command(command: CommandSpec, variables: Mapping[str, object]) -> CommandSpec:
    formatter = _SafeFormatDict({key: str(value) for key, value in variables.items()})
    if isinstance(command, str):
        return command.format_map(formatter)
    return [part.format_map(formatter) for part in command]


def run_shell_command(
    command: CommandSpec,
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout: Optional[int] = None,
) -> Tuple[int, str, str]:
    shell = isinstance(command, str)
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            env=dict(env),
            capture_output=True,
            text=True,
            shell=shell,
            check=False,
            timeout=timeout,
        )
        return completed.returncode, completed.stdout, completed.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "Timed out after %ss" % timeout
    except Exception as exc:
        return 127, "", "%s: %s" % (exc.__class__.__name__, exc)


@dataclass
class RunResult:
    task_name: str
    run_id: str
    status: str
    exit_code: int
    stdout_log: str
    stderr_log: str
    command: str
    started_at: str
    finished_at: str
    validation: Optional[Dict[str, object]] = None


@dataclass
class CheckResult:
    task_name: str
    healthy: bool
    incident_type: Optional[str] = None
    summary: Optional[str] = None
    report_path: Optional[str] = None
    repair_status: Optional[str] = None
    repair_strategy_id: Optional[str] = None


def _base_env(task: TaskConfig) -> Dict[str, str]:
    env = os.environ.copy()
    env.update(task.env)
    return env


def load_task_state(config: MonitorConfig, task: TaskConfig) -> Dict[str, object]:
    path = task_state_path(config, task)
    state = read_json(path, {})
    if "first_seen_at" not in state:
        state["first_seen_at"] = to_iso(now_utc())
    return state


def save_task_state(config: MonitorConfig, task: TaskConfig, state: Mapping[str, object]) -> None:
    write_json(task_state_path(config, task), state)


def run_validation(
    validate: ValidateConfig,
    *,
    cwd: Path,
    env: Mapping[str, str],
    log_dir: Path,
    log_prefix: str,
    variables: Mapping[str, object],
) -> Dict[str, object]:
    """Run the validation command and return a result dict.

    Returns a dict with keys:
      passed (bool), exit_code (int), stdout_log (str), stderr_log (str),
      description (str), command (str).
    """
    command = format_command(validate.command, variables)
    stdout_path = log_dir / (log_prefix + ".validate.stdout.log")
    stderr_path = log_dir / (log_prefix + ".validate.stderr.log")
    exit_code, stdout, stderr = run_shell_command(
        command, cwd=cwd, env=env, timeout=validate.timeout_seconds or None
    )
    stdout_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")
    return {
        "passed": exit_code == 0,
        "exit_code": exit_code,
        "command": display_command(command),
        "description": validate.description,
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "output_summary": (stdout + stderr).strip()[:500],
    }


def run_task(
    config: MonitorConfig,
    task: TaskConfig,
    override_command: Optional[CommandSpec] = None,
    *,
    reason: str = "scheduled-run",
) -> RunResult:
    command = override_command or task.command
    if command is None:
        raise ValueError("Task %s has no command. Provide one after `--`." % task.name)

    ensure_directory(config.state_dir)
    ensure_directory(config.reports_dir)
    state = load_task_state(config, task)
    run_started = now_utc()
    run_id = run_started.strftime("%Y%m%dT%H%M%SZ") + "-%s" % os.getpid()
    run_dir = ensure_directory(task_run_dir(config, task))
    log_dir = ensure_directory(task_log_dir(config, task))
    run_path = run_dir / (run_id + ".json")
    stdout_path = log_dir / (run_id + ".stdout.log")
    stderr_path = log_dir / (run_id + ".stderr.log")

    formatted_command = display_command(command)
    workdir = task.working_directory or config.workspace
    state.update(
        {
            "last_run_id": run_id,
            "last_status": "running",
            "last_command": formatted_command,
            "last_started_at": to_iso(run_started),
            "last_finished_at": None,
            "last_reason": reason,
            "working_directory": str(workdir),
        }
    )
    save_task_state(config, task, state)
    write_json(
        run_path,
        {
            "task_name": task.name,
            "run_id": run_id,
            "status": "running",
            "command": formatted_command,
            "started_at": to_iso(run_started),
            "reason": reason,
            "working_directory": str(workdir),
        },
    )

    exit_code, stdout, stderr = run_shell_command(command, cwd=workdir, env=_base_env(task))
    stdout_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")
    finished = now_utc()
    status = "success" if exit_code == 0 else "failed"

    # --- Validation step ---
    # If the task itself succeeded but we have a validate config, run it.
    # A failed validation overrides status to "validation-failed" so that
    # check_tasks() treats it as an incident even when exit_code was 0.
    validation_result: Optional[Dict[str, object]] = None
    if status == "success" and task.validate:
        variables: Dict[str, object] = {
            "task_name": task.name,
            "run_id": run_id,
            "workspace": str(config.workspace),
            "working_directory": str(workdir),
            "stdout_log": str(stdout_path),
            "stderr_log": str(stderr_path),
        }
        validation_result = run_validation(
            task.validate,
            cwd=workdir,
            env=_base_env(task),
            log_dir=log_dir,
            log_prefix=run_id,
            variables=variables,
        )
        if not validation_result["passed"]:
            status = "validation-failed"

    record: Dict[str, object] = {
        "task_name": task.name,
        "run_id": run_id,
        "status": status,
        "exit_code": exit_code,
        "command": formatted_command,
        "started_at": to_iso(run_started),
        "finished_at": to_iso(finished),
        "stdout_log": str(stdout_path),
        "stderr_log": str(stderr_path),
        "reason": reason,
        "working_directory": str(workdir),
    }
    if validation_result is not None:
        record["validation"] = validation_result
    write_json(run_path, record)

    state.update(
        {
            "last_run_id": run_id,
            "last_status": status,
            "last_exit_code": exit_code,
            "last_command": formatted_command,
            "last_started_at": to_iso(run_started),
            "last_finished_at": to_iso(finished),
            "last_stdout_log": str(stdout_path),
            "last_stderr_log": str(stderr_path),
            "last_reason": reason,
            "last_validation": validation_result,
        }
    )
    if status == "success":
        state["last_success_at"] = to_iso(finished)
        state["last_reported_issue_key"] = None
    else:
        state["last_failure_at"] = to_iso(finished)
    save_task_state(config, task, state)

    return RunResult(
        task_name=task.name,
        run_id=run_id,
        status=status,
        exit_code=exit_code,
        stdout_log=str(stdout_path),
        stderr_log=str(stderr_path),
        command=formatted_command,
        started_at=to_iso(run_started),
        finished_at=to_iso(finished),
        validation=validation_result,
    )


def detect_incident(task: TaskConfig, state: Mapping[str, object], now: Optional[datetime] = None) -> Optional[Dict[str, object]]:
    now = now or now_utc()
    last_status = state.get("last_status")
    last_run_id = str(state.get("last_run_id", "")) or "no-run"
    last_finished = parse_iso(state.get("last_finished_at")) if isinstance(state.get("last_finished_at"), str) else None
    last_started = parse_iso(state.get("last_started_at")) if isinstance(state.get("last_started_at"), str) else None
    first_seen = parse_iso(state.get("first_seen_at")) if isinstance(state.get("first_seen_at"), str) else now

    if last_status == "running" and task.max_runtime_seconds and last_started:
        running_seconds = int((now - last_started).total_seconds())
        if running_seconds > task.max_runtime_seconds:
            return {
                "type": "hung",
                "key": "hung:%s" % last_run_id,
                "summary": "Task %s has been running for %ss, which is longer than max_runtime_seconds=%s."
                % (task.name, running_seconds, task.max_runtime_seconds),
            }

    if last_status == "failed":
        return {
            "type": "failed",
            "key": "failed:%s" % last_run_id,
            "summary": "Task %s failed on run %s with exit code %s."
            % (task.name, last_run_id, state.get("last_exit_code", "unknown")),
        }

    # validation-failed: task exited 0 but the result check failed.
    # This is the case where an AI agent says "done" but the actual
    # outcome does not meet requirements.
    if last_status == "validation-failed":
        last_validation = state.get("last_validation") or {}
        validate_summary = ""
        if isinstance(last_validation, dict):
            validate_summary = str(last_validation.get("output_summary", ""))
        summary = "Task %s exited successfully but result validation failed on run %s." % (
            task.name, last_run_id,
        )
        if validate_summary:
            summary += " Validator output: %s" % validate_summary
        return {
            "type": "validation-failed",
            "key": "validation-failed:%s" % last_run_id,
            "summary": summary,
            "validate_output": validate_summary,
        }

    if task.expected_interval_seconds:
        if last_finished:
            silence_seconds = int((now - last_finished).total_seconds())
            if silence_seconds > task.expected_interval_seconds:
                return {
                    "type": "stale",
                    "key": "stale:%s" % last_run_id,
                    "summary": "Task %s has been silent for %ss, which is longer than expected_interval_seconds=%s."
                    % (task.name, silence_seconds, task.expected_interval_seconds),
                }
        elif first_seen:
            unseen_seconds = int((now - first_seen).total_seconds())
            if unseen_seconds > task.expected_interval_seconds:
                return {
                    "type": "never-ran",
                    "key": "never-ran:%s" % to_iso(first_seen),
                    "summary": "Task %s has no recorded run for %ss after first observation."
                    % (task.name, unseen_seconds),
                }

    return None


def build_report_payload(
    config: MonitorConfig,
    task: TaskConfig,
    incident: Mapping[str, object],
    state: Mapping[str, object],
    repair_result: Optional[Mapping[str, object]],
) -> Dict[str, object]:
    incident_id = "%s-%s" % (
        slugify(task.name),
        str(incident["key"]).replace(":", "-").replace("/", "-"),
    )
    report_path = report_base_path(config, incident_id).with_suffix(".md")
    report_json_path = report_base_path(config, incident_id).with_suffix(".json")
    payload = {
        "incident_id": incident_id,
        "generated_at": to_iso(now_utc()),
        "task": {
            "name": task.name,
            "description": task.description,
            "working_directory": str(task.working_directory or config.workspace),
        },
        "incident": dict(incident),
        "state": dict(state),
        "paths": {
            "report_path": str(report_path),
            "report_json_path": str(report_json_path),
            "stdout_log": state.get("last_stdout_log"),
            "stderr_log": state.get("last_stderr_log"),
        },
        "repair": dict(repair_result) if repair_result else None,
    }
    return payload


def write_report(payload: Mapping[str, object]) -> Tuple[Path, Path]:
    report_path = Path(payload["paths"]["report_path"])  # type: ignore[index]
    report_json_path = Path(payload["paths"]["report_json_path"])  # type: ignore[index]
    ensure_directory(report_path.parent)
    write_json(report_json_path, payload)

    incident = payload.get("incident") or {}
    repair = payload.get("repair")
    state = payload.get("state") or {}

    # --- Validation section ---
    last_validation = state.get("last_validation")
    validation_lines: List[str] = []
    if isinstance(last_validation, dict):
        validation_lines.extend(
            [
                "## Validation",
                "",
                "- Description: %s" % (last_validation.get("description") or "result check"),
                "- Passed: %s" % last_validation.get("passed", "unknown"),
                "- Exit code: %s" % last_validation.get("exit_code", "unknown"),
                "- Command: `%s`" % last_validation.get("command", ""),
                "- Stdout log: `%s`" % last_validation.get("stdout_log", ""),
                "- Stderr log: `%s`" % last_validation.get("stderr_log", ""),
            ]
        )
        output_summary = last_validation.get("output_summary", "")
        if output_summary:
            validation_lines.extend(["", "Validator output:", "", "```", str(output_summary), "```"])
        validation_lines.append("")

    # --- Repair section ---
    repair_lines: List[str] = []
    if repair:
        repair_lines.extend(
            [
                "## Repair",
                "",
                "- Status: %s" % repair.get("status", "unknown"),
            ]
        )
        winning_strategy = repair.get("winning_strategy_id")
        if winning_strategy:
            repair_lines.append("- Winning strategy: %s" % winning_strategy)

        # Multi-strategy attempts
        attempts = repair.get("attempts")
        if isinstance(attempts, list) and attempts:
            repair_lines.extend(["", "### Strategy Attempts", ""])
            for attempt in attempts:
                a_id = attempt.get("strategy_id", "?")
                a_status = "passed" if attempt.get("validation_passed") else "failed"
                repair_lines.append("- **%s**: repair exit=%s, validation=%s" % (
                    a_id, attempt.get("repair_exit_code", "?"), a_status,
                ))
                if attempt.get("description"):
                    repair_lines.append("  - %s" % attempt["description"])
                repair_lines.append("  - Repair log: `%s`" % attempt.get("repair_stdout_log", ""))
                if attempt.get("validation_stdout_log"):
                    repair_lines.append("  - Validation log: `%s`" % attempt["validation_stdout_log"])
            repair_lines.append("")
        else:
            # Single strategy
            repair_lines.extend(
                [
                    "- Command: `%s`" % repair.get("command", ""),
                    "- Exit code: %s" % repair.get("exit_code", "unknown"),
                    "- Stdout log: `%s`" % repair.get("stdout_log", ""),
                    "- Stderr log: `%s`" % repair.get("stderr_log", ""),
                ]
            )
            rerun = repair.get("rerun")
            if isinstance(rerun, dict):
                repair_lines.extend(
                    [
                        "- Verification rerun status: %s" % rerun.get("status", "unknown"),
                        "- Verification rerun exit code: %s" % rerun.get("exit_code", "unknown"),
                    ]
                )
            repair_lines.append("")

    lines = [
        "# Open Monitor Incident Report",
        "",
        "- Generated at: %s" % payload.get("generated_at", ""),
        "- Task: %s" % payload["task"]["name"],  # type: ignore[index]
        "- Issue type: %s" % incident.get("type", ""),
        "- Summary: %s" % incident.get("summary", ""),
        "",
        "## Last Known State",
        "",
        "- Last status: %s" % state.get("last_status", "unknown"),
        "- Last run id: %s" % state.get("last_run_id", "unknown"),
        "- Last exit code: %s" % state.get("last_exit_code", "unknown"),
        "- Last started at: %s" % state.get("last_started_at", "unknown"),
        "- Last finished at: %s" % state.get("last_finished_at", "unknown"),
        "- Working directory: `%s`" % payload["task"]["working_directory"],  # type: ignore[index]
        "",
        "## Evidence",
        "",
        "- Stdout log: `%s`" % payload["paths"].get("stdout_log", ""),  # type: ignore[index]
        "- Stderr log: `%s`" % payload["paths"].get("stderr_log", ""),  # type: ignore[index]
        "- JSON report: `%s`" % payload["paths"].get("report_json_path", ""),  # type: ignore[index]
        "",
    ]
    lines.extend(validation_lines)
    lines.extend(repair_lines)
    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return report_path, report_json_path


def _effective_strategies(task: TaskConfig) -> List[RepairStrategyConfig]:
    """Return the list of strategies to try, normalising the single-command form."""
    if not task.repair:
        return []
    if task.repair.strategies:
        return task.repair.strategies
    if task.repair.command:
        from .config import RepairStrategyConfig as _RSC
        return [_RSC(id="default", command=task.repair.command, description="")]
    return []


def attempt_repair(
    config: MonitorConfig,
    task: TaskConfig,
    incident: Mapping[str, object],
    state: Dict[str, object],
    report_payload: Mapping[str, object],
) -> Optional[Dict[str, object]]:
    if not task.repair:
        return None

    now = now_utc()
    last_repair_at = parse_iso(state.get("last_repair_at")) if isinstance(state.get("last_repair_at"), str) else None
    same_issue = state.get("last_repair_issue_key") == incident.get("key")
    if same_issue and last_repair_at and task.repair.cooldown_seconds:
        elapsed = (now - last_repair_at).total_seconds()
        if elapsed < task.repair.cooldown_seconds:
            return {
                "status": "skipped-cooldown",
                "command": "",
                "exit_code": 0,
                "stdout_log": "",
                "stderr_log": "",
                "attempts": [],
            }

    log_dir = ensure_directory(task_log_dir(config, task))
    workdir = task.working_directory or config.workspace
    env = _base_env(task)

    ai_tool = detect_ai_tool() or ""
    base_variables: Dict[str, object] = {
        "task_name": task.name,
        "task_description": task.description,
        "issue_type": incident.get("type", ""),
        "issue_summary": incident.get("summary", ""),
        "validate_output": incident.get("validate_output", ""),
        "workspace": str(config.workspace),
        "state_dir": str(config.state_dir),
        "report_path": report_payload["paths"]["report_path"],  # type: ignore[index]
        "report_json_path": report_payload["paths"]["report_json_path"],  # type: ignore[index]
        "log_path": state.get("last_stderr_log") or state.get("last_stdout_log") or "",
        "last_run_id": state.get("last_run_id", ""),
        "last_exit_code": state.get("last_exit_code", ""),
        # {ai_tool} resolves to the detected or env-specified AI coding tool name.
        "ai_tool": ai_tool,
    }

    strategies = _effective_strategies(task)
    attempts: List[Dict[str, object]] = []
    winning_strategy_id: Optional[str] = None
    final_status = "failed"

    # Acquire a lock file so that any AI tool invoked for repair cannot
    # trigger the Claude Code Stop hook and start a recursive repair cycle.
    lock = repair_lock_path(config.state_dir)
    try:
        ensure_directory(config.state_dir)
        lock.touch()
    except OSError:
        pass

    try:
        for strategy in strategies:
            repair_id = "repair-%s-%s" % (slugify(strategy.id), now.strftime("%Y%m%dT%H%M%SZ"))
            stdout_path = log_dir / (repair_id + ".stdout.log")
            stderr_path = log_dir / (repair_id + ".stderr.log")

            variables = dict(base_variables)
            variables["strategy_id"] = strategy.id
            variables["strategy_description"] = strategy.description

            command = format_command(strategy.command, variables)
            repair_exit_code, repair_stdout, repair_stderr = run_shell_command(
                command, cwd=workdir, env=env
            )
            stdout_path.write_text(repair_stdout, encoding="utf-8")
            stderr_path.write_text(repair_stderr, encoding="utf-8")

            attempt: Dict[str, object] = {
                "strategy_id": strategy.id,
                "description": strategy.description,
                "repair_command": display_command(command),
                "repair_exit_code": repair_exit_code,
                "repair_stdout_log": str(stdout_path),
                "repair_stderr_log": str(stderr_path),
                "validation_passed": None,
                "validation_stdout_log": None,
                "validation_stderr_log": None,
            }

            # Re-run the original task after repair (backward-compat rerun_after_repair)
            rerun_result: Optional[Dict[str, object]] = None
            if repair_exit_code == 0 and task.repair.rerun_after_repair and task.command and not task.validate:
                rerun = run_task(config, task, None, reason="repair-verification")
                rerun_result = asdict(rerun)
                attempt["rerun"] = rerun_result

            # Run validation to check actual result
            validation_passed: Optional[bool] = None
            if repair_exit_code == 0 and task.validate:
                validate_variables: Dict[str, object] = dict(base_variables)
                validate_variables["run_id"] = str(state.get("last_run_id", ""))
                validate_result = run_validation(
                    task.validate,
                    cwd=workdir,
                    env=env,
                    log_dir=log_dir,
                    log_prefix=repair_id,
                    variables=validate_variables,
                )
                validation_passed = bool(validate_result["passed"])
                attempt["validation_passed"] = validation_passed
                attempt["validation_stdout_log"] = validate_result["stdout_log"]
                attempt["validation_stderr_log"] = validate_result["stderr_log"]
                attempt["validation_output_summary"] = validate_result.get("output_summary", "")
            elif rerun_result is not None:
                # fall back to rerun exit code
                validation_passed = rerun_result.get("status") == "success"
                attempt["validation_passed"] = validation_passed

            attempts.append(attempt)

            # Mark as success only when the result is verified:
            # - validation passed (validate step), OR
            # - rerun succeeded (backward-compat rerun_after_repair)
            rerun_succeeded = (
                isinstance(attempt.get("rerun"), dict)
                and isinstance(attempt["rerun"], dict)
                and attempt["rerun"].get("status") == "success"
            )
            if validation_passed is True or rerun_succeeded:
                winning_strategy_id = strategy.id
                final_status = "success"
                break  # stop trying more strategies

    finally:
        try:
            lock.unlink()
        except OSError:
            pass

    state["last_repair_at"] = to_iso(now)
    state["last_repair_issue_key"] = incident.get("key")
    state["last_repair_status"] = final_status
    if winning_strategy_id:
        state["last_repair_strategy_id"] = winning_strategy_id

    result: Dict[str, object] = {
        "status": final_status,
        "winning_strategy_id": winning_strategy_id,
        "attempts": attempts,
        # Keep legacy fields for backward compat with single-strategy callers
        "command": display_command(strategies[0].command) if strategies else "",
        "exit_code": attempts[0]["repair_exit_code"] if attempts else 0,
        "stdout_log": attempts[0]["repair_stdout_log"] if attempts else "",
        "stderr_log": attempts[0]["repair_stderr_log"] if attempts else "",
    }
    if attempts and attempts[0].get("rerun"):
        result["rerun"] = attempts[0]["rerun"]

    return result


def check_tasks(config: MonitorConfig, repair: bool = False) -> Tuple[List[CheckResult], int]:
    ensure_directory(config.state_dir)
    ensure_directory(config.reports_dir)
    now = now_utc()
    # Never attempt repair if a repair is already running (prevents recursive invocation
    # when the Claude Code Stop hook fires mid-repair).
    if repair and is_repair_in_progress(config.state_dir):
        repair = False
    results: List[CheckResult] = []
    unresolved = 0

    for task in config.tasks.values():
        state = load_task_state(config, task)
        incident = detect_incident(task, state, now=now)
        if not incident:
            state["last_reported_issue_key"] = None
            save_task_state(config, task, state)
            results.append(CheckResult(task_name=task.name, healthy=True))
            continue

        already_reported = state.get("last_reported_issue_key") == incident["key"]
        repair_result = None
        report_path = None
        if not already_reported:
            initial_payload = build_report_payload(config, task, incident, state, None)
            if repair:
                repair_result = attempt_repair(config, task, incident, state, initial_payload)
            payload = build_report_payload(config, task, incident, state, repair_result)
            report_markdown_path, _ = write_report(payload)
            report_path = str(report_markdown_path)
        else:
            incident_id = "%s-%s" % (
                slugify(task.name),
                str(incident["key"]).replace(":", "-").replace("/", "-"),
            )
            report_path = str(report_base_path(config, incident_id).with_suffix(".md"))

        resolved = False
        if repair_result:
            resolved = repair_result.get("status") == "success"

        winning_strategy_id: Optional[str] = None
        if repair_result:
            winning_strategy_id = repair_result.get("winning_strategy_id")  # type: ignore[assignment]

        if resolved:
            state["last_reported_issue_key"] = None
            state["last_resolved_issue_key"] = incident["key"]
            state["last_resolved_at"] = to_iso(now_utc())
        else:
            state["last_reported_issue_key"] = incident["key"]
            unresolved += 1

        save_task_state(config, task, state)
        results.append(
            CheckResult(
                task_name=task.name,
                healthy=resolved,
                incident_type=str(incident["type"]),
                summary=str(incident["summary"]),
                report_path=report_path,
                repair_status=repair_result.get("status") if repair_result else None,
                repair_strategy_id=winning_strategy_id,
            )
        )

    return results, unresolved
