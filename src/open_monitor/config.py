from __future__ import annotations

import json
import os
import platform
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Union

CommandSpec = Union[str, List[str]]


def _default_state_home() -> Path:
    override = os.environ.get("OPEN_MONITOR_STATE_DIR")
    if override:
        return Path(override).expanduser()
    system = platform.system()
    home = Path.home()
    if system == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "open-monitor"
        return home / "AppData" / "Roaming" / "open-monitor"
    if system == "Darwin":
        return home / "Library" / "Application Support" / "open-monitor"
    xdg_state = os.environ.get("XDG_STATE_HOME")
    if xdg_state:
        return Path(xdg_state) / "open-monitor"
    return home / ".local" / "state" / "open-monitor"


def _load_data(path: Path) -> Mapping[str, object]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix in {".yml", ".yaml"}:
        try:
            import yaml  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "YAML config requires PyYAML. Install with `python -m pip install PyYAML` "
                "or use JSON config."
            ) from exc
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    raise ValueError("Config file must end with .json, .yml, or .yaml")


def _coerce_command(value: object, field_name: str) -> Optional[CommandSpec]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        result = []
        for item in value:
            if not isinstance(item, str):
                raise TypeError("%s entries must be strings" % field_name)
            result.append(item)
        return result
    raise TypeError("%s must be a string or a list of strings" % field_name)


def _resolve_path(path_value: Optional[str], root: Path, default: Optional[Path] = None) -> Path:
    if path_value is None:
        if default is None:
            raise ValueError("Path value is required")
        return default
    candidate = Path(path_value).expanduser()
    if candidate.is_absolute():
        return candidate
    return (root / candidate).resolve()


@dataclass
class ValidateConfig:
    """Command that verifies the task's actual result, not just its exit code.

    Run after every successful task execution. If this command exits non-zero,
    the run is marked ``validation-failed`` and treated as an incident — even
    when the task's own exit code was 0.

    Example: a P&L model that exits 0 but still produces a negative result.
    """
    command: CommandSpec
    description: str = ""
    timeout_seconds: int = 120


@dataclass
class RepairStrategyConfig:
    """One concrete repair approach to try when an incident is detected.

    Multiple strategies can be listed under ``repair.strategies``.  Open Monitor
    tries them in order (sequence mode) and stops as soon as one passes
    post-repair validation.
    """
    id: str
    command: CommandSpec
    description: str = ""


@dataclass
class RepairConfig:
    """Repair configuration for a task.

    Backward-compatible: set ``command`` for a single strategy.
    Set ``strategies`` for multiple approaches tried in order.
    After each strategy, validation is re-run (if configured); the first
    strategy whose repair passes validation is the winner.
    """
    command: Optional[CommandSpec] = None      # single-strategy (backward compat)
    strategies: List[RepairStrategyConfig] = field(default_factory=list)
    cooldown_seconds: int = 1800
    rerun_after_repair: bool = False           # kept for backward compat


@dataclass
class TaskConfig:
    name: str
    description: str = ""
    command: Optional[CommandSpec] = None
    working_directory: Optional[Path] = None
    expected_interval_seconds: Optional[int] = None
    max_runtime_seconds: Optional[int] = None
    env: Dict[str, str] = field(default_factory=dict)
    validate: Optional[ValidateConfig] = None  # result verification step
    repair: Optional[RepairConfig] = None


@dataclass
class MonitorConfig:
    config_path: Path
    workspace: Path
    state_dir: Path
    reports_dir: Path
    tasks: Dict[str, TaskConfig]


def load_config(path: Union[str, Path]) -> MonitorConfig:
    config_path = Path(path).expanduser().resolve()
    raw = _load_data(config_path)
    workspace = _resolve_path(raw.get("workspace"), config_path.parent, config_path.parent)
    state_dir = _resolve_path(raw.get("state_dir"), workspace, _default_state_home())
    reports_dir = _resolve_path(raw.get("reports_dir"), workspace, state_dir / "reports")

    raw_tasks = raw.get("tasks")
    if not raw_tasks:
        raise ValueError("Config must include at least one task")

    task_map: Dict[str, TaskConfig] = {}
    if isinstance(raw_tasks, list):
        iterable = raw_tasks
    elif isinstance(raw_tasks, dict):
        iterable = []
        for name, payload in raw_tasks.items():
            if not isinstance(payload, dict):
                raise TypeError("Task %s must be an object" % name)
            merged = dict(payload)
            merged.setdefault("name", name)
            iterable.append(merged)
    else:
        raise TypeError("tasks must be a list or an object")

    for item in iterable:
        if not isinstance(item, dict):
            raise TypeError("Each task must be an object")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each task needs a non-empty string name")

        # --- validate block ---
        validate: Optional[ValidateConfig] = None
        validate_payload = item.get("validate")
        if validate_payload is not None:
            if not isinstance(validate_payload, dict):
                raise TypeError("validate for task %s must be an object" % name)
            validate_command = _coerce_command(validate_payload.get("command"), "validate.command")
            if validate_command is None:
                raise ValueError("validate.command is required when validate is configured")
            validate = ValidateConfig(
                command=validate_command,
                description=str(validate_payload.get("description", "")),
                timeout_seconds=int(validate_payload.get("timeout_seconds", 120)),
            )

        # --- repair block ---
        repair: Optional[RepairConfig] = None
        repair_payload = item.get("repair")
        if repair_payload is not None:
            if not isinstance(repair_payload, dict):
                raise TypeError("repair for task %s must be an object" % name)
            repair_command = _coerce_command(repair_payload.get("command"), "repair.command")

            strategies: List[RepairStrategyConfig] = []
            raw_strategies = repair_payload.get("strategies")
            if raw_strategies:
                if not isinstance(raw_strategies, list):
                    raise TypeError("repair.strategies for task %s must be a list" % name)
                for idx, s in enumerate(raw_strategies):
                    if not isinstance(s, dict):
                        raise TypeError("repair.strategies[%d] for task %s must be an object" % (idx, name))
                    s_command = _coerce_command(s.get("command"), "repair.strategies[%d].command" % idx)
                    if s_command is None:
                        raise ValueError("repair.strategies[%d].command is required" % idx)
                    s_id = str(s.get("id", "strategy-%d" % idx))
                    strategies.append(
                        RepairStrategyConfig(
                            id=s_id,
                            command=s_command,
                            description=str(s.get("description", "")),
                        )
                    )

            if repair_command is None and not strategies:
                raise ValueError(
                    "repair for task %s must have either 'command' or 'strategies'" % name
                )

            repair = RepairConfig(
                command=repair_command,
                strategies=strategies,
                cooldown_seconds=int(repair_payload.get("cooldown_seconds", 1800)),
                rerun_after_repair=bool(repair_payload.get("rerun_after_repair", False)),
            )

        env = {}
        for key, value in dict(item.get("env", {})).items():
            env[str(key)] = str(value)

        working_directory = item.get("working_directory")
        task = TaskConfig(
            name=name,
            description=str(item.get("description", "")),
            command=_coerce_command(item.get("command"), "command"),
            working_directory=_resolve_path(working_directory, workspace) if working_directory else workspace,
            expected_interval_seconds=int(item["expected_interval_seconds"])
            if item.get("expected_interval_seconds") is not None
            else None,
            max_runtime_seconds=int(item["max_runtime_seconds"])
            if item.get("max_runtime_seconds") is not None
            else None,
            env=env,
            validate=validate,
            repair=repair,
        )
        task_map[name] = task

    return MonitorConfig(
        config_path=config_path,
        workspace=workspace,
        state_dir=state_dir,
        reports_dir=reports_dir,
        tasks=task_map,
    )
