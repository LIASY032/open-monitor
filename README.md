# Open Monitor

Validate the final result of every AI coding session — and auto-repair failures using Claude Code, Codex, OpenClaw, or any other AI tool.

---

## The problem

AI agents exit 0 and say "done" even when the actual result is wrong.  
Open Monitor catches that gap: it runs your test suite (or any validation command) after each session, and if it fails, it automatically calls the AI tool again with the full incident context until the result passes.

---

## Installation

### macOS — Homebrew (recommended)

```bash
brew tap liasy032/tap
brew install open-monitor
```

Or install the latest HEAD directly without a tap:

```bash
brew install --HEAD https://raw.githubusercontent.com/liasy032/open-monitor/main/Formula/open-monitor.rb
```

### Linux — pipx (recommended)

```bash
# Install pipx if you don't have it
python3 -m pip install --user pipx
python3 -m pipx ensurepath

# Install open-monitor
pipx install git+https://github.com/liasy032/open-monitor.git
```

### Linux / macOS — pip

```bash
pip install --user git+https://github.com/liasy032/open-monitor.git
```

Make sure `~/.local/bin` is in your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc   # bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc    # zsh
source ~/.bashrc   # reload
```

### One-line script (Linux / macOS)

```bash
curl -fsSL https://raw.githubusercontent.com/liasy032/open-monitor/main/install.sh | bash
```

### Windows

```powershell
pip install git+https://github.com/liasy032/open-monitor.git
```

### From source

```bash
git clone https://github.com/liasy032/open-monitor.git
cd open-monitor
pip install -e .
```

### Verify

```bash
open-monitor --version
```

---

## Quick start — one command

```bash
cd your-project
open-monitor init
```

That is all.  
`init` auto-detects your AI tool, your test command, creates `open-monitor.json`, and installs the Claude Code Stop hook.  
From that point on, every time a Claude Code session ends the result is validated automatically.

```text
Created: /your-project/open-monitor.json
AI tool:  claude (auto-detected)
Validate: python -m pytest --tb=short -q (auto-detected)
Hook:     installed → /your-project/.claude/settings.json

Done. Claude Code sessions will now be validated automatically.
  Manual check:  open-monitor check --config open-monitor.json --repair
```

### Options for `init`

| Flag | Meaning |
| ------ | --------- |
| `--ai claude\|codex\|openclaw\|opencode\|aider` | Force a specific AI tool instead of auto-detecting |
| `--no-hook` | Skip Claude Code Stop hook installation |
| `--force` | Overwrite an existing `open-monitor.json` |

---

## How the loop works

```text
Claude Code session ends
        │
        ▼
  Stop hook fires
  open-monitor check --repair
        │
   validation?
  ┌─────┴──────┐
pass          fail
  │             │
  ▼             ▼
 done     invoke AI tool
           (claude / codex / …)
                │
           validation?
          ┌─────┴──────┐
         pass          fail
           │             │
           ▼         try next
          done        strategy
                      (cooldown if all fail)
```

A **lock file** (`.open-monitor/.repair-in-progress`) prevents the Stop hook from firing again while a repair is already running, so there is no infinite recursion.

---

## Commands

### `open-monitor init [project-dir]`

One-click setup. See [Quick start](#quick-start--one-command).

### `open-monitor check --config <path> [--repair] [--quiet] [--json]`

Inspect all tasks and detect incidents.

| Flag | Meaning |
| ------ | --------- |
| `--repair` | Attempt configured repair strategies for new incidents |
| `--quiet` | Suppress output when healthy; always exits 0 (safe for hooks) |
| `--json` | Print results as JSON |

Exit code: `0` = all healthy (or `--quiet`), `1` = unresolved incidents.

### `open-monitor run --config <path> <task-name> [-- override-command]`

Run one task and record its result.  
Pass `-- <cmd>` to override the command without changing the config.

```bash
open-monitor run --config ./open-monitor.json nightly-sync -- python3 scripts/sync.py --full
```

Exit code: `0` = success, `1` = validation-failed, task's exit code otherwise.

### `open-monitor hook install|uninstall|status [project-dir]`

Manage the Claude Code Stop hook independently of `init`.

```bash
# Install hook pointing at a specific config
open-monitor hook install --config ./open-monitor.json

# Check whether hook is installed
open-monitor hook status

# Remove hook
open-monitor hook uninstall
```

### `open-monitor --version`

Print the installed version.

---

## Configuration reference

`open-monitor.json` (or `.yaml`):

```json
{
  "workspace": ".",
  "state_dir": ".open-monitor",
  "reports_dir": ".open-monitor/reports",
  "tasks": [
    {
      "name": "ai-session",
      "description": "Validate the last AI coding session",
      "command": ["python3", "scripts/run.py"],
      "expected_interval_seconds": 86400,
      "max_runtime_seconds": 1800,
      "validate": {
        "description": "Run tests to verify output",
        "command": "python -m pytest --tb=short -q",
        "timeout_seconds": 300
      },
      "repair": {
        "cooldown_seconds": 300,
        "strategies": [
          {
            "id": "claude",
            "description": "Ask claude to fix it",
            "command": "claude --print \"Fix {task_name} in {workspace}. Issue: {issue_summary}. See {report_path}.\""
          },
          {
            "id": "codex",
            "description": "Ask codex to fix it",
            "command": "codex -q \"Fix {task_name}: {issue_summary}. See {report_path}.\""
          }
        ]
      }
    }
  ]
}
```

### Top-level fields

| Field | Default | Meaning |
| ------- | --------- | --------- |
| `workspace` | config file directory | Working directory for tasks |
| `state_dir` | OS-specific (see below) | Where state and logs are stored |
| `reports_dir` | `<state_dir>/reports` | Where incident reports are written |

### Task fields

| Field | Meaning |
| ------- | --------- |
| `name` | Unique task name |
| `description` | Human-readable description |
| `command` | Shell command or list of strings |
| `expected_interval_seconds` | Alert if no successful run within this window |
| `max_runtime_seconds` | Alert if task is still running after this long |
| `env` | Extra environment variables (object) |
| `validate` | Result validation step (see below) |
| `repair` | Repair configuration (see below) |

### `validate` block

```json
"validate": {
  "command": "python -m pytest",
  "description": "Run tests",
  "timeout_seconds": 300
}
```

Runs after every successful task execution. If it exits non-zero, the run is marked `validation-failed` — even when the task itself exited 0.

### `repair` block

```json
"repair": {
  "cooldown_seconds": 300,
  "strategies": [
    { "id": "claude", "command": "...", "description": "..." },
    { "id": "codex",  "command": "...", "description": "..." }
  ]
}
```

Strategies are tried in order. Open Monitor stops when one passes post-repair validation.  
A single `"command"` string is also accepted (backward-compatible).

---

## Repair command template variables

Use `{variable}` placeholders in any repair command:

| Variable | Value |
| ---------- | ------- |
| `{ai_tool}` | Auto-detected AI tool name (`claude`, `codex`, `openclaw`, …) |
| `{task_name}` | Configured task name |
| `{task_description}` | Task description |
| `{issue_type}` | `failed` / `validation-failed` / `stale` / `hung` / `never-ran` |
| `{issue_summary}` | Human-readable incident summary |
| `{validate_output}` | First 500 chars of validator stdout+stderr |
| `{workspace}` | Workspace root path |
| `{state_dir}` | State folder path |
| `{report_path}` | Incident markdown report path |
| `{report_json_path}` | Incident JSON report path |
| `{log_path}` | Most relevant log file path |
| `{last_run_id}` | Last recorded run id |
| `{last_exit_code}` | Last recorded exit code |
| `{strategy_id}` | Current strategy id (multi-strategy) |
| `{strategy_description}` | Current strategy description (multi-strategy) |

**Example using `{ai_tool}`** — lets the same config work regardless of which AI tool is installed:

```json
"command": "{ai_tool} --print \"Fix {task_name}: {issue_summary}. See {report_path}.\""
```

---

## AI tool auto-detection

`open-monitor init` and `open-monitor check --repair` automatically detect which AI tool to use.

Detection order (first installed wins):

1. `OPEN_MONITOR_AI_TOOL` environment variable (explicit override)
2. `claude` (Claude Code)
3. `codex` (OpenAI Codex CLI)
4. `openclaw`
5. `opencode`
6. `aider`

Override at any time:

```bash
OPEN_MONITOR_AI_TOOL=codex open-monitor check --repair --config ./open-monitor.json
```

---

## Incident types

| Type | Meaning |
| ------ | --------- |
| `failed` | Task exited non-zero |
| `validation-failed` | Task exited 0 but validate command failed |
| `stale` | No successful run within `expected_interval_seconds` |
| `hung` | Task has been running longer than `max_runtime_seconds` |
| `never-ran` | Task has never run since first observation |

---

## State and log files

By default stored in an OS-appropriate folder:

| OS | Default location |
| ---- | ----------------- |
| macOS | `~/Library/Application Support/open-monitor` |
| Linux | `$XDG_STATE_HOME/open-monitor` or `~/.local/state/open-monitor` |
| Windows | `%APPDATA%\open-monitor` |

Override with `state_dir` in config or `OPEN_MONITOR_STATE_DIR` environment variable.

File layout:

```text
.open-monitor/
  tasks/<task>.json           # latest task state
  runs/<task>/<run-id>.json   # per-run record
  logs/<task>/<run-id>.stdout.log
  logs/<task>/<run-id>.stderr.log
  reports/<incident-id>.md    # human-readable report
  reports/<incident-id>.json  # machine-readable report
```

---

## Scheduler integration (cron, launchd, systemd)

Open Monitor is scheduler-agnostic. You can use it with any job scheduler.

**cron (Linux / macOS):**

```cron
0 * * * * cd /path/to/project && open-monitor run --config ./open-monitor.json hourly-job
*/5 * * * * cd /path/to/project && open-monitor check --config ./open-monitor.json --repair
```

**launchd (macOS):**

```xml
<key>ProgramArguments</key>
<array>
  <string>open-monitor</string>
  <string>run</string>
  <string>--config</string>
  <string>/path/to/open-monitor.json</string>
  <string>my-task</string>
</array>
```

**systemd (Linux):**

```ini
# /etc/systemd/system/open-monitor-check.service
[Service]
ExecStart=open-monitor check --config /path/to/open-monitor.json --repair
WorkingDirectory=/path/to/project
```

**Windows Task Scheduler:**

- Program: `py`
- Arguments: `-m open_monitor check --config C:\path\open-monitor.json --repair`

---

## Publishing the Homebrew tap

1. Create a GitHub repo named `homebrew-tap` (or `homebrew-open-monitor`).
2. Copy `Formula/open-monitor.rb` into a `Formula/` folder in that repo.
3. Tag a release (`git tag v0.2.0 && git push --tags`).
4. Generate the sha256: `curl -L <tarball-url> | shasum -a 256`
5. Update `sha256` in the formula.

Users can then install with:

```bash
brew tap <your-github-username>/tap
brew install open-monitor
```

---

## Development

```bash
git clone https://github.com/liasy032/open-monitor.git
cd open-monitor
pip install -e ".[dev]"
python3 -m pytest
```

---

Also available: [中文文档 README.zh.md](README.zh.md)
