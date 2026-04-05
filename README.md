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
- **Exit code 0 does not mean the result is correct.** An AI agent can say "I fixed it" while the real outcome still fails — for example, a model that must produce positive P&L but still produces negative P&L. Open Monitor's `validate` step catches this.
- A report matters because it turns "something feels wrong" into evidence you can inspect.
- Automated repair matters because some failures are repetitive and can be fixed faster by an AI coding agent.
- **Multi-strategy repair** means Open Monitor can try several different AI approaches in order and stop as soon as one actually passes validation — not just exits 0.

Examples:

1. Everyday example: a daily backup job stops running for 2 days and nobody notices.
2. Engineering example: a sync job starts failing after an API key changes.
3. Operations example: a cleanup task hangs forever and blocks later runs.
4. AI delivery example: an agent reports "model P&L fixed" but the validator still sees negative P&L. Open Monitor flags it and tries the next repair strategy.

## What Open Monitor Does

1. `run`
Runs a job through Open Monitor, records start and finish times, saves output logs, and marks the task as success or failure.
After the task exits 0, if a `validate` command is configured it runs immediately to check the actual result.
If validation fails the run is marked `validation-failed` and treated as an incident.

Examples:

- Everyday example: wrap a nightly export script so every run leaves a trace.
- Field example: wrap a P&L model and add a validator that asserts the result is positive.

2. `check`
Looks at the latest state for each configured task and decides whether the task is healthy or unhealthy.
Detects four incident types: `failed`, `validation-failed`, `stale`, `hung`, and `never-ran`.

Examples:

- Everyday example: a job should run every hour, but the last success was 5 hours ago.
- Field example: a task exited 0 but the result validator says the output is still wrong.

3. `repair`
Optionally launches a repair command when a new problem is detected.
Supports a single command (backward-compatible) or a ranked list of strategies.
After each strategy, the validator re-runs; Open Monitor stops when one strategy passes.
All attempts are recorded in the incident report.

Examples:

- Everyday example: call a script that opens a ticket and posts a notification.
- Field example: try Claude first with one approach, then Codex with a different approach, stop on the first one that passes the validator.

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

Minimal config (single repair command, no validation):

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
        "cooldown_seconds": 3600
      }
    }
  ]
}
```

Config with result validation and multi-strategy repair:

```json
{
  "workspace": ".",
  "tasks": [
    {
      "name": "pnl-model",
      "description": "Run the P&L model. Result must be positive.",
      "command": ["python3", "scripts/run_pnl_model.py"],
      "expected_interval_seconds": 3600,
      "validate": {
        "description": "Assert that computed P&L is positive",
        "command": ["python3", "scripts/check_pnl.py", "--assert-positive"],
        "timeout_seconds": 60
      },
      "repair": {
        "cooldown_seconds": 1800,
        "strategies": [
          {
            "id": "claude-fix-params",
            "description": "Fix by adjusting model parameters",
            "command": "claude code --print \"Fix the P&L model in {workspace}. Validator output: {validate_output}. Read {report_path}.\""
          },
          {
            "id": "codex-rewrite",
            "description": "Rewrite the core logic",
            "command": "codex exec \"P&L model in {workspace} exits 0 but validator says: {validate_output}. Rewrite scripts/run_pnl_model.py so result is positive.\""
          }
        ]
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

## Result Validation

Add a `validate` block to any task to check the actual outcome after a successful run.

```json
"validate": {
  "description": "Assert that computed P&L is positive",
  "command": ["python3", "scripts/check_pnl.py", "--assert-positive"],
  "timeout_seconds": 60
}
```

The validate command receives the same placeholders as the repair command (`{workspace}`, `{task_name}`, etc.).
If it exits non-zero the run is marked `validation-failed` and becomes an incident even when the task's own exit code was 0.

This solves the common AI-agent failure mode: the agent reports "done" but the actual result does not meet requirements.

## Multi-Strategy Repair

Instead of a single `repair.command`, list several strategies.
Open Monitor tries them in order and stops as soon as one passes post-repair validation.

```json
"repair": {
  "cooldown_seconds": 1800,
  "strategies": [
    { "id": "fast-fix",  "command": "...", "description": "Quick parameter tweak" },
    { "id": "deep-fix",  "command": "...", "description": "Full logic rewrite" }
  ]
}
```

Every attempt is recorded in the incident report, so you can see exactly which strategy worked and which ones failed.
Using a single `repair.command` still works exactly as before.

## Repair Command Design

The repair command is a normal shell command with placeholders.

Supported placeholders:

- `{task_name}`: the configured task name
- `{task_description}`: the task description
- `{issue_type}`: failed, stale, validation-failed, never-ran, or hung
- `{issue_summary}`: short human summary
- `{validate_output}`: the first 500 chars of the validator's stdout+stderr (empty if no validator)
- `{workspace}`: workspace root path
- `{state_dir}`: monitor state folder
- `{report_path}`: generated markdown report path
- `{report_json_path}`: generated JSON report path
- `{log_path}`: most relevant log path
- `{last_run_id}`: last known run id
- `{last_exit_code}`: last known exit code
- `{strategy_id}`: current strategy id (multi-strategy only)
- `{strategy_description}`: current strategy description (multi-strategy only)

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
