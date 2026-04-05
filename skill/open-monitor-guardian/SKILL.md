---
name: "open-monitor-guardian"
description: "Use when the user wants to monitor scheduled tasks or background automations, detect silent failures, generate incident reports, and optionally trigger AI-assisted repair with tools such as Claude Code or Codex across macOS, Linux, or Windows."
---

# Open Monitor Guardian

Use this skill when a project has scheduled jobs, background tasks, cron jobs, launchd jobs, systemd timers, or Windows Task Scheduler entries that may fail silently.

## What this skill does

- Installs or uses Open Monitor from this repository.
- Wraps scheduled commands with `open-monitor run`.
- Schedules `open-monitor check --repair` as a separate watchdog.
- Configures repair commands that can call `claude`, `codex`, or another shell-based agent.
- Writes reports that point to logs and state files.

## Workflow

1. Read `../../README.md` for config shape and scheduler examples.
2. Install the package in the target workspace:
   - macOS or Linux: `python3 -m pip install -e /path/to/open-monitor`
   - Windows: `py -m pip install -e C:\path\to\open-monitor`
3. Create an `open-monitor.json` file using `../../examples/open-monitor.example.json` as the template.
4. For each scheduled task:
   - Prefer storing the real command in config under `task.command`.
   - Update the scheduler to call `open-monitor run --config ... <task-name>`.
5. Add a frequent watchdog schedule that calls `open-monitor check --config ... --repair`.
6. If the user wants AI repair:
   - Add `task.repair.command`.
   - Pass `{report_path}` and `{log_path}` into the repair prompt so the agent sees evidence first.

## Repair prompt pattern

Keep the repair prompt concrete:

- Say which task failed.
- Say where the workspace is.
- Say where the report and logs are.
- Ask for a fix plus a short summary.

Examples:

1. Claude Code:
   `claude code --print "Fix task {task_name} in {workspace}. Problem: {issue_summary}. Read {report_path} and {log_path}."`
2. Codex:
   `codex exec "Repair task {task_name} in {workspace}. Use {report_path} and {log_path}. Explain the change."`

## Automatic validation via Claude Code Stop hook

If the user wants validation to run automatically after every Claude session (no manual invocation), add a `Stop` hook to `~/.claude/settings.json`:

```json
"hooks": {
  "Stop": [
    {
      "matcher": "",
      "hooks": [
        {
          "type": "command",
          "command": "bash ~/.claude/scripts/open-monitor-autocheck.sh"
        }
      ]
    }
  ]
}
```

The script (`~/.claude/scripts/open-monitor-autocheck.sh`) walks up from the current directory to find `open-monitor.json`, runs `open-monitor check --repair`, and surfaces any `validation-failed` or unhealthy results directly in the Claude session. If everything passes or no config is found, it exits silently.

## Notes

- Open Monitor is scheduler-agnostic, so do not tie the design to only one operating system.
- If the user already has a scheduler, keep it and only wrap or supervise it.
- If the user cannot wrap the task directly, explain that Open Monitor needs either `run` wrapping or a custom heartbeat integration to observe health.
- The `validate` block runs automatically on every `open-monitor run` — no separate call needed. It checks the actual result, not just the exit code.
