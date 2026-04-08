from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional

from . import __version__
from .config import load_config
from .engine import check_tasks, run_task


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="open-monitor",
        description="Validate AI coding session results and trigger auto-repair.",
    )
    parser.add_argument(
        "--version", action="version", version="open-monitor %s" % __version__
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # ── run ──────────────────────────────────────────────────────────────────
    run_p = subparsers.add_parser("run", help="Run one configured task and record its result.")
    run_p.add_argument("--config", required=True, help="Path to the JSON or YAML config file.")
    run_p.add_argument("task_name", help="Configured task name.")
    run_p.add_argument("override", nargs=argparse.REMAINDER, help="Optional command override after `--`.")

    # ── check ─────────────────────────────────────────────────────────────────
    check_p = subparsers.add_parser("check", help="Inspect tasks and create incident reports.")
    check_p.add_argument("--config", required=True, help="Path to the JSON or YAML config file.")
    check_p.add_argument("--repair", action="store_true", help="Attempt repair for new incidents.")
    check_p.add_argument("--json", action="store_true", help="Print JSON instead of text.")
    check_p.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress output when all tasks are healthy. Always exits 0 (safe for hooks).",
    )

    # ── init ──────────────────────────────────────────────────────────────────
    init_p = subparsers.add_parser(
        "init",
        help="One-click project setup: create config and install Claude Code hook.",
    )
    init_p.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="Project directory (default: current directory).",
    )
    init_p.add_argument(
        "--ai",
        dest="ai_tool",
        default=None,
        help="AI tool to use for repair (claude, codex, openclaw, opencode, aider). "
             "Auto-detected if omitted.",
    )
    init_p.add_argument(
        "--no-hook",
        action="store_true",
        help="Skip Claude Code Stop hook installation.",
    )
    init_p.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing open-monitor.json.",
    )

    # ── hook ──────────────────────────────────────────────────────────────────
    hook_p = subparsers.add_parser("hook", help="Manage the Claude Code Stop hook.")
    hook_sub = hook_p.add_subparsers(dest="hook_action", required=True)

    hook_install = hook_sub.add_parser("install", help="Install the Stop hook.")
    hook_install.add_argument(
        "--config",
        required=True,
        help="Path to open-monitor.json (used to build the hook command).",
    )
    hook_install.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="Project directory containing .claude/ (default: current directory).",
    )

    hook_uninstall = hook_sub.add_parser("uninstall", help="Remove the Stop hook.")
    hook_uninstall.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="Project directory containing .claude/ (default: current directory).",
    )

    hook_status_p = hook_sub.add_parser("status", help="Show current hook status.")
    hook_status_p.add_argument(
        "project_dir",
        nargs="?",
        default=".",
        help="Project directory containing .claude/ (default: current directory).",
    )

    return parser


def _strip_command_prefix(parts: List[str]) -> List[str]:
    if parts and parts[0] == "--":
        return parts[1:]
    return parts


def main(argv: Optional[List[str]] = None) -> int:  # noqa: C901
    parser = build_parser()
    args = parser.parse_args(argv)

    # ── run ──────────────────────────────────────────────────────────────────
    if args.subcommand == "run":
        config = load_config(args.config)
        task = config.tasks.get(args.task_name)
        if not task:
            raise SystemExit(
                "Unknown task %r. Available: %s" % (args.task_name, ", ".join(sorted(config.tasks)))
            )
        override_command = _strip_command_prefix(list(args.override))
        result = run_task(config, task, override_command or None)

        v_tag = ""
        if result.validation is not None:
            v_tag = " validation=%s" % ("passed" if result.validation.get("passed") else "FAILED")
        print(
            "%s %s exit=%s%s logs=%s,%s"
            % (result.task_name, result.status, result.exit_code, v_tag, result.stdout_log, result.stderr_log)
        )
        if result.status == "success":
            return 0
        if result.status == "validation-failed":
            return 1
        return result.exit_code

    # ── check ─────────────────────────────────────────────────────────────────
    if args.subcommand == "check":
        config = load_config(args.config)
        quiet = getattr(args, "quiet", False)
        results, unresolved = check_tasks(config, repair=args.repair)

        if args.json:
            print(json.dumps([asdict(item) for item in results], indent=2))
            return 0 if quiet else (0 if unresolved == 0 else 1)

        any_printed = False
        for item in results:
            if item.healthy and not item.incident_type:
                if not quiet:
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
            any_printed = True

        # In quiet/hook mode always exit 0 so Claude Code session is not blocked.
        if quiet:
            return 0
        return 0 if unresolved == 0 else 1

    # ── init ──────────────────────────────────────────────────────────────────
    if args.subcommand == "init":
        from .wizard import run_init
        return run_init(
            project_dir=Path(args.project_dir).resolve(),
            ai_tool=args.ai_tool,
            no_hook=args.no_hook,
            force=args.force,
        )

    # ── hook ──────────────────────────────────────────────────────────────────
    if args.subcommand == "hook":
        from .hook import hook_status, install_claude_hook, uninstall_claude_hook

        project_dir = Path(getattr(args, "project_dir", ".")).resolve()

        if args.hook_action == "install":
            config_path = Path(args.config).resolve()
            ok, msg = install_claude_hook(project_dir, config_path)
            if ok:
                print("Hook installed: %s" % msg)
                return 0
            print(msg)
            return 1

        if args.hook_action == "uninstall":
            ok, msg = uninstall_claude_hook(project_dir)
            if ok:
                print("Hook removed: %s" % msg)
                return 0
            print(msg)
            return 1

        if args.hook_action == "status":
            cmd = hook_status(project_dir)
            if cmd:
                print("installed: %s" % cmd)
                return 0
            print("not installed")
            return 1

    parser.error("Unknown command")
    return 2
