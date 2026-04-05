from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from typing import List, Optional

from .config import load_config
from .engine import check_tasks, run_task


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="open-monitor",
        description="Monitor scheduled tasks, write reports, and optionally trigger AI-assisted repair.",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    run_parser = subparsers.add_parser("run", help="Run one configured task and record its result.")
    run_parser.add_argument("--config", required=True, help="Path to the JSON or YAML config file.")
    run_parser.add_argument("task_name", help="Configured task name.")
    run_parser.add_argument("override", nargs=argparse.REMAINDER, help="Optional command override after `--`.")

    check_parser = subparsers.add_parser("check", help="Inspect tasks and create incident reports.")
    check_parser.add_argument("--config", required=True, help="Path to the JSON or YAML config file.")
    check_parser.add_argument(
        "--repair",
        action="store_true",
        help="Attempt configured repair commands for new incidents.",
    )
    check_parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of text.",
    )

    return parser


def _resolve_task(config_path: str, task_name: str):
    config = load_config(config_path)
    task = config.tasks.get(task_name)
    if not task:
        raise SystemExit("Unknown task %r. Available tasks: %s" % (task_name, ", ".join(sorted(config.tasks))))
    return config, task


def _strip_command_prefix(parts: List[str]) -> List[str]:
    if parts and parts[0] == "--":
        return parts[1:]
    return parts


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.subcommand == "run":
        config, task = _resolve_task(args.config, args.task_name)
        override_command = _strip_command_prefix(list(args.override))
        command = override_command if override_command else None
        result = run_task(config, task, command)

        validation = result.validation
        if validation is not None:
            v_tag = " validation=%s" % ("passed" if validation.get("passed") else "FAILED")
        else:
            v_tag = ""

        print(
            "%s %s exit=%s%s logs=%s,%s"
            % (result.task_name, result.status, result.exit_code, v_tag, result.stdout_log, result.stderr_log)
        )
        if result.status == "success":
            return 0
        if result.status == "validation-failed":
            return 1  # exit 0 from task but validation failed
        return result.exit_code  # preserve raw exit code for failed runs

    if args.subcommand == "check":
        config = load_config(args.config)
        results, unresolved = check_tasks(config, repair=args.repair)
        if args.json:
            print(json.dumps([asdict(item) for item in results], indent=2))
        else:
            for item in results:
                if item.healthy and not item.incident_type:
                    print("%s healthy" % item.task_name)
                    continue
                line = "%s unhealthy type=%s" % (item.task_name, item.incident_type)
                if item.repair_status:
                    line += " repair=%s" % item.repair_status
                if item.repair_strategy_id:
                    line += " strategy=%s" % item.repair_strategy_id
                if item.report_path:
                    line += " report=%s" % item.report_path
                print(line)
        return 0 if unresolved == 0 else 1

    parser.error("Unknown command")
    return 2
