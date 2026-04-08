"""Zero-prompt project initialization for open-monitor."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .detect import AI_TOOLS, detect_ai_tool, get_repair_command
from .hook import hook_status, install_claude_hook

_CONFIG_NAME = "open-monitor.json"
_CANDIDATE_NAMES = [_CONFIG_NAME, "open-monitor.yaml", "open-monitor.yml"]


def _find_existing_config(project_dir: Path) -> Optional[Path]:
    for name in _CANDIDATE_NAMES:
        p = project_dir / name
        if p.exists():
            return p
    return None


def _detect_validate_command(project_dir: Path) -> Optional[str]:
    """Best-effort detection of a project test command for result validation."""
    # pytest
    has_pytest_cfg = any(
        (project_dir / f).exists()
        for f in ["pytest.ini", "setup.cfg", "pyproject.toml"]
    )
    has_tests_dir = (project_dir / "tests").is_dir() or (project_dir / "test").is_dir()
    if has_pytest_cfg and has_tests_dir:
        return "python -m pytest --tb=short -q"

    # npm / yarn
    if (project_dir / "package.json").exists():
        return "npm test"

    # Makefile with test target
    makefile = project_dir / "Makefile"
    if makefile.exists():
        try:
            content = makefile.read_text(encoding="utf-8", errors="ignore")
            if "test:" in content or "\ntest " in content:
                return "make test"
        except OSError:
            pass

    # Go
    if any(project_dir.glob("*.go")):
        return "go test ./..."

    return None


def _build_config(
    project_dir: Path,
    ai_tool: Optional[str],
    validate_cmd: Optional[str],
) -> dict:
    task: dict = {
        "name": "ai-session",
        "description": "Validate the result of the last AI coding session",
        "expected_interval_seconds": 86400,
    }

    if validate_cmd:
        task["validate"] = {
            "description": "Run project tests to verify AI session output",
            "command": validate_cmd,
            "timeout_seconds": 300,
        }

    if ai_tool:
        task["repair"] = {
            "cooldown_seconds": 300,
            "strategies": [
                {
                    "id": ai_tool,
                    "description": "Re-invoke %s to fix the problem" % ai_tool,
                    "command": get_repair_command(ai_tool),
                }
            ],
        }

    return {
        "workspace": ".",
        "state_dir": ".open-monitor",
        "reports_dir": ".open-monitor/reports",
        "tasks": [task],
    }


def run_init(
    project_dir: Path,
    ai_tool: Optional[str] = None,
    no_hook: bool = False,
    force: bool = False,
) -> int:
    """Initialize open-monitor in *project_dir*.

    Detects available AI tool and test command automatically — zero prompts.
    Returns 0 on success, 1 on error.
    """
    existing = _find_existing_config(project_dir)
    if existing and not force:
        print("Config already exists: %s" % existing)
        print("  Use --force to overwrite, or edit it directly.")
        return 1

    detected_tool = ai_tool or detect_ai_tool()
    validate_cmd = _detect_validate_command(project_dir)

    config_path = project_dir / _CONFIG_NAME
    config_data = _build_config(project_dir, detected_tool, validate_cmd)
    config_path.write_text(json.dumps(config_data, indent=2) + "\n", encoding="utf-8")

    lines = ["Created: %s" % config_path]

    if detected_tool:
        label = "(auto-detected)" if not ai_tool else ""
        lines.append("AI tool:  %s %s" % (detected_tool, label))
    else:
        available = ", ".join(AI_TOOLS.keys())
        lines.append(
            "AI tool:  none found — install one of: %s" % available
        )
        lines.append(
            "          or set OPEN_MONITOR_AI_TOOL=<tool> to specify explicitly"
        )

    if validate_cmd:
        lines.append("Validate: %s (auto-detected)" % validate_cmd)
    else:
        lines.append(
            "Validate: not configured — add a validate.command to open-monitor.json"
        )

    if not no_hook:
        already_installed = hook_status(project_dir)
        if already_installed:
            lines.append("Hook:     already installed in .claude/settings.json")
        else:
            ok, msg = install_claude_hook(project_dir, config_path)
            if ok:
                lines.append("Hook:     installed → %s" % msg)
            else:
                lines.append("Hook:     %s" % msg)
    else:
        lines.append("Hook:     skipped (--no-hook)")

    print("\n".join(lines))
    print("")
    print("Done. Claude Code sessions will now be validated automatically.")
    print("  Manual check:  open-monitor check --config %s --repair" % config_path)
    return 0
