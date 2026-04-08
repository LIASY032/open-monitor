"""AI coding tool detection for open-monitor."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional

# Registry of known AI coding tools.
# repair_command uses the same {variable} template syntax as repair.strategies[].command.
AI_TOOLS: dict = {
    "claude": {
        "command": "claude",
        "env_hints": ["ANTHROPIC_API_KEY", "CLAUDE_API_KEY"],
        "repair_command": (
            'claude --print "Task {task_name} failed validation in {workspace}. '
            "Issue ({issue_type}): {issue_summary}. "
            "Read the incident report at {report_path} and the error log at {log_path}. "
            'Fix the problem so validation passes."'
        ),
    },
    "codex": {
        "command": "codex",
        "env_hints": ["OPENAI_API_KEY"],
        "repair_command": (
            'codex -q "Fix {task_name} in {workspace}. '
            "Issue: {issue_summary}. "
            'See report: {report_path}, logs: {log_path}."'
        ),
    },
    "openclaw": {
        "command": "openclaw",
        "env_hints": [],
        "repair_command": (
            'openclaw "Fix {task_name} in {workspace}. '
            "Issue: {issue_summary}. "
            'See report: {report_path}."'
        ),
    },
    "opencode": {
        "command": "opencode",
        "env_hints": [],
        "repair_command": (
            'opencode run "Fix {task_name} in {workspace}. '
            "Issue: {issue_summary}. "
            'See report: {report_path}."'
        ),
    },
    "aider": {
        "command": "aider",
        "env_hints": [],
        "repair_command": (
            'aider --yes --message "Fix {task_name}: {issue_summary}. '
            'Context: {report_path}"'
        ),
    },
}

# Detection order — first installed tool wins.
_DETECTION_ORDER = ["claude", "codex", "openclaw", "opencode", "aider"]

# Lock file name placed under state_dir during an active repair.
REPAIR_LOCK_NAME = ".repair-in-progress"


def detect_ai_tool() -> Optional[str]:
    """Return the best AI coding tool available.

    Priority:
    1. ``OPEN_MONITOR_AI_TOOL`` environment variable.
    2. First installed tool in preference order (claude > codex > openclaw > opencode > aider).
    """
    override = os.environ.get("OPEN_MONITOR_AI_TOOL", "").strip()
    if override:
        return override

    for name in _DETECTION_ORDER:
        if shutil.which(AI_TOOLS[name]["command"]):
            return name

    return None


def get_repair_command(tool: str) -> str:
    """Return the default repair command template for the given AI tool name."""
    info = AI_TOOLS.get(tool)
    if info:
        return info["repair_command"]
    # Generic fallback for unknown/custom tool names.
    return '{tool} "Fix {{task_name}} in {{workspace}}: {{issue_summary}}. See {{report_path}}."'.format(
        tool=tool
    )


def repair_lock_path(state_dir: Path) -> Path:
    """Absolute path to the repair-in-progress lock file."""
    return state_dir / REPAIR_LOCK_NAME


def is_repair_in_progress(state_dir: Path) -> bool:
    """Return True if a repair is currently running (lock file exists)."""
    return repair_lock_path(state_dir).exists()
