# Open Monitor

Open Monitor is a small guard dog for scheduled jobs.

Simple version:

- A scheduled task (automatic job) is like a robot that should wake up and do work on time.
- This project watches that robot.
- If the robot crashes, stays silent for too long, or gets stuck, Open Monitor writes a report.
- It can also call an AI repair tool such as Claude Code or Codex through a normal shell command.

Professional version:

- Open Monitor is a cross-platform command-line monitor for scheduled automation.
- It wraps job execution, stores state, detects failed runs, stale schedules, and hung tasks, then generates incident reports.
- Repairs are handled through a configurable repair command, so you can plug in `claude`, `codex`, or any other command-line agent.
- It is scheduler-agnostic (not tied to one scheduler), which makes it usable with `cron` (Unix task timer), `launchd` (macOS job scheduler), `systemd timers` (Linux service timer), and Windows Task Scheduler.

## Why It Matters

- Silent failure is dangerous because a task can stop working without telling anyone.
- A report matters because it turns "something feels wrong" into evidence you can inspect.
- Automated repair matters because some failures are repetitive and can be fixed faster by an AI coding agent.

Examples:

1. Everyday example: a daily backup job stops running for 2 days and nobody notices.
2. Engineering example: a sync job starts failing after an API key changes.
3. Operations example: a cleanup task hangs forever and blocks later runs.

## What Open Monitor Does

1. `run`
Runs a job through Open Monitor, records start and finish times, saves output logs, and marks the task as success or failure.

Examples:

- Everyday example: wrap a nightly export script so every run leaves a trace.
- Field example: wrap a data pipeline command and keep stdout and stderr logs.

2. `check`
Looks at the latest state for each configured task and decides whether the task is healthy or unhealthy.

Examples:

- Everyday example: a job should run every hour, but the last success was 5 hours ago.
- Field example: a task is still marked `running` after its maximum runtime passed.

3. `repair`
Optionally launches a repair command when a new problem is detected.

Examples:

- Everyday example: call a script that opens a ticket and posts a notification.
- Field example: call `claude` or `codex` with the report path and error logs.

## Installation

```bash
python3 -m pip install -e .
```

Windows example:

```powershell
py -m pip install -e .
```

## Quick Start

1. Create a config file from `examples/open-monitor.example.json`.
2. Schedule your real work through `open-monitor run`.
3. Schedule `open-monitor check --repair` on a short interval.

Example config:

```json
{
  "workspace": ".",
  "state_dir": ".open-monitor",
  "reports_dir": ".open-monitor/reports",
  "tasks": [
    {
      "name": "nightly-sync",
      "description": "Pull data from the upstream service every night.",
      "command": ["python3", "scripts/nightly_sync.py"],
      "expected_interval_seconds": 86400,
      "max_runtime_seconds": 1800,
      "repair": {
        "command": "claude code --print \"Fix task {task_name} in {workspace}. Problem: {issue_summary}. Read {report_path} and {log_path}.\"",
        "cooldown_seconds": 3600,
        "rerun_after_repair": false
      }
    }
  ]
}
```

Run a task:

```bash
open-monitor run --config ./open-monitor.json nightly-sync
```

Run a task with an override command:

```bash
open-monitor run --config ./open-monitor.json nightly-sync -- python3 scripts/nightly_sync.py --full
```

Check health and attempt repair:

```bash
open-monitor check --config ./open-monitor.json --repair
```

## How It Works

Open Monitor keeps simple JSON state and log files. That means it does not need a database (structured data storage service) to start.

By default it stores files in an operating-system-friendly state folder:

- macOS: `~/Library/Application Support/open-monitor`
- Linux: `$XDG_STATE_HOME/open-monitor` or `~/.local/state/open-monitor`
- Windows: `%APPDATA%\\open-monitor`

If you set `state_dir` in the config, it uses that instead.

Files you will usually see:

- `tasks/<task>.json`: latest known state for each task
- `runs/<task>/<run>.json`: one file per recorded run
- `logs/<task>/<run>.stdout.log`: saved standard output
- `logs/<task>/<run>.stderr.log`: saved error output
- `reports/<incident>.md`: human-readable report
- `reports/<incident>.json`: machine-readable report

## Cross-Platform Scheduling Examples

The monitor is scheduler-agnostic. That means you can use the same monitor with different schedulers.

Examples:

1. `cron` example on Linux or macOS:

```cron
0 * * * * cd /path/to/project && /usr/bin/env open-monitor run --config ./open-monitor.json hourly-job
*/5 * * * * cd /path/to/project && /usr/bin/env open-monitor check --config ./open-monitor.json --repair
```

2. `launchd` example on macOS:

- Run `open-monitor run --config /path/to/open-monitor.json hourly-job` as the task program.
- Run `open-monitor check --config /path/to/open-monitor.json --repair` every 5 minutes in a second plist file.

3. Windows Task Scheduler example:

- Program: `py`
- Arguments: `-m open_monitor.cli check --config C:\path\open-monitor.json --repair`
- Start in: `C:\path\to\project`

Counterexample:

- If you schedule the real job directly and never call `open-monitor run`, Open Monitor cannot know whether that run succeeded unless you add your own heartbeat integration.

## Repair Command Design

The repair command is a normal shell command with placeholders.

Supported placeholders:

- `{task_name}`: the configured task name
- `{task_description}`: the task description
- `{issue_type}`: failed, stale, never-ran, or hung
- `{issue_summary}`: short human summary
- `{workspace}`: workspace root path
- `{state_dir}`: monitor state folder
- `{report_path}`: generated markdown report path
- `{report_json_path}`: generated JSON report path
- `{log_path}`: most relevant log path
- `{last_run_id}`: last known run id
- `{last_exit_code}`: last known exit code

Examples:

1. Claude Code example:

```bash
claude code --print "Fix task {task_name} in {workspace}. Problem: {issue_summary}. Read {report_path} and {log_path}."
```

2. Codex example:

```bash
codex exec "Repair the failing task {task_name} in {workspace}. Use {report_path} and {log_path}, then explain what changed."
```

3. Plain shell example:

```bash
python3 scripts/send_alert.py --task {task_name} --report {report_path}
```

## Skill

This repository also includes a reusable skill at `skill/open-monitor-guardian/SKILL.md`.

Simple meaning:

- The skill teaches an AI agent how to install Open Monitor, wrap jobs, enable checking, and wire in repair commands.

Professional meaning:

- The skill is a compact operating guide that helps Codex-style agents add scheduled-task monitoring to another project with consistent setup steps.

## Development

Run tests:

```bash
python3 -m pytest
```

## Short Recap

- Open Monitor watches automatic jobs.
- It reports failures, silence, and hangs.
- It can call an AI repair tool.
- It is designed to work on macOS, Linux, and Windows.
