"""Claude Code hook installation for open-monitor."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Optional, Tuple

_HOOK_MARKER = "open-monitor"


def _load_settings(path: Path) -> Dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_settings(path: Path, data: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _hook_command(config_path: Path) -> str:
    """Build the shell command string injected into the Stop hook.

    The guard ``[ -z "$OPEN_MONITOR_REPAIR" ]`` prevents the hook from firing
    when open-monitor itself launched this Claude Code session for repair.
    The lock-file guard prevents running while a repair is already in progress.
    ``|| true`` ensures Claude Code's session end is never blocked.
    """
    abs_config = config_path.resolve()
    state_dir = abs_config.parent / ".open-monitor"
    lock = state_dir / ".repair-in-progress"
    return (
        f'[ -z "$OPEN_MONITOR_REPAIR" ] && '
        f'[ ! -f "{lock}" ] && '
        f"open-monitor check --config {abs_config} --repair --quiet "
        f"|| true"
    )


def install_claude_hook(project_dir: Path, config_path: Path) -> Tuple[bool, str]:
    """Install an open-monitor Stop hook into .claude/settings.json.

    Returns ``(True, settings_path)`` on first install,
    ``(False, message)`` when already installed.
    """
    settings_path = project_dir / ".claude" / "settings.json"
    settings = _load_settings(settings_path)

    # Check for existing open-monitor hook
    for entry in settings.get("hooks", {}).get("Stop", []):
        for h in entry.get("hooks", []):
            if _HOOK_MARKER in h.get("command", ""):
                return False, "Hook already installed in %s" % settings_path

    hooks = settings.setdefault("hooks", {})
    stop_hooks = hooks.setdefault("Stop", [])
    stop_hooks.append({
        "matcher": "",
        "hooks": [{"type": "command", "command": _hook_command(config_path)}],
    })

    _save_settings(settings_path, settings)
    return True, str(settings_path)


def uninstall_claude_hook(project_dir: Path) -> Tuple[bool, str]:
    """Remove the open-monitor Stop hook from .claude/settings.json."""
    settings_path = project_dir / ".claude" / "settings.json"
    if not settings_path.exists():
        return False, "No Claude settings at %s" % settings_path

    settings = _load_settings(settings_path)
    stop_hooks = settings.get("hooks", {}).get("Stop", [])
    filtered = [
        e for e in stop_hooks
        if not any(_HOOK_MARKER in h.get("command", "") for h in e.get("hooks", []))
    ]

    if len(filtered) == len(stop_hooks):
        return False, "No open-monitor hook found in %s" % settings_path

    settings["hooks"]["Stop"] = filtered
    _save_settings(settings_path, settings)
    return True, str(settings_path)


def hook_status(project_dir: Path) -> Optional[str]:
    """Return the installed hook command string, or None if not installed."""
    settings_path = project_dir / ".claude" / "settings.json"
    if not settings_path.exists():
        return None
    settings = _load_settings(settings_path)
    for entry in settings.get("hooks", {}).get("Stop", []):
        for h in entry.get("hooks", []):
            cmd = h.get("command", "")
            if _HOOK_MARKER in cmd:
                return cmd
    return None
