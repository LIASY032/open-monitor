# Open Monitor

验证每次 AI 编程会话的最终结果，并在失败时自动调用 Claude Code、Codex、OpenClaw 等 AI 工具修复。

---

## 解决的问题

AI 工具退出码为 0、声称"已完成"，但实际结果是错的。  
Open Monitor 填补这个空缺：在每次会话结束后自动运行你的测试套件（或任意验证命令），如果不通过，则自动把完整的故障上下文发回给 AI 工具，直到结果通过验证为止。

---

## 安装

### macOS — Homebrew（推荐）

```bash
brew tap liasy032/tap
brew install open-monitor
```

或者不添加 tap，直接安装最新代码：

```bash
brew install --HEAD https://raw.githubusercontent.com/liasy032/open-monitor/main/Formula/open-monitor.rb
```

### Linux — pipx（推荐）

```bash
# 如果还没有 pipx，先安装
python3 -m pip install --user pipx
python3 -m pipx ensurepath

# 安装 open-monitor
pipx install git+https://github.com/liasy032/open-monitor.git
```

### Linux / macOS — pip

```bash
pip install --user git+https://github.com/liasy032/open-monitor.git
```

确认 `~/.local/bin` 在 PATH 里：

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc   # bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc    # zsh
source ~/.bashrc   # 重新加载
```

### 一键脚本（Linux / macOS）

```bash
curl -fsSL https://raw.githubusercontent.com/liasy032/open-monitor/main/install.sh | bash
```

### Windows

```powershell
pip install git+https://github.com/liasy032/open-monitor.git
```

### 从源码安装

```bash
git clone https://github.com/liasy032/open-monitor.git
cd open-monitor
pip install -e .
```

### 验证安装

```bash
open-monitor --version
```

---

## 快速开始 — 一条命令搞定

```bash
cd 你的项目目录
open-monitor init
```

就这样。

`init` 自动检测可用的 AI 工具、测试命令，生成 `open-monitor.json`，并安装 Claude Code Stop hook。  
之后每次 Claude Code 会话结束，结果就会被自动验证。

```text
Created: /your-project/open-monitor.json
AI tool:  claude (auto-detected)
Validate: python -m pytest --tb=short -q (auto-detected)
Hook:     installed → /your-project/.claude/settings.json

Done. Claude Code sessions will now be validated automatically.
  Manual check:  open-monitor check --config open-monitor.json --repair
```

### `init` 可选参数

| 参数 | 含义 |
| ------ | --------- |
| `--ai claude\|codex\|openclaw\|opencode\|aider` | 强制指定 AI 工具，不自动检测 |
| `--no-hook` | 跳过 Claude Code Stop hook 安装 |
| `--force` | 覆盖已有的 `open-monitor.json` |

---

## 工作流程

```text
Claude Code 会话结束
        │
        ▼
  Stop hook 触发
  open-monitor check --repair
        │
   验证结果？
  ┌─────┴──────┐
通过           失败
  │             │
  ▼             ▼
结束      调用 AI 工具修复
          (claude / codex / …)
                │
           再次验证？
          ┌─────┴──────┐
         通过           失败
           │             │
           ▼          尝试下一个
          结束          策略
                    （全部失败则冷却）
```

**防递归保护**：修复运行期间会写入锁文件 `.open-monitor/.repair-in-progress`，Stop hook 检测到锁文件时自动跳过，不会无限循环。

---

## 命令参考

### `open-monitor init [project-dir]`

一键初始化。见[快速开始](#快速开始--一条命令搞定)。

### `open-monitor check --config <path> [--repair] [--quiet] [--json]`

检查所有任务，检测故障。

| 参数 | 含义 |
| ------ | --------- |
| `--repair` | 对新故障尝试配置的修复策略 |
| `--quiet` | 健康时无输出；始终 exit 0，适合在 hook 中使用 |
| `--json` | 以 JSON 格式输出结果 |

退出码：`0` = 全部健康（或 `--quiet`），`1` = 有未解决故障。

### `open-monitor run --config <path> <task-name> [-- override-command]`

运行一个任务并记录结果。  
用 `-- <cmd>` 可在不改配置的情况下覆盖命令：

```bash
open-monitor run --config ./open-monitor.json nightly-sync -- python3 scripts/sync.py --full
```

退出码：`0` = 成功，`1` = validation-failed，其他为任务原始退出码。

### `open-monitor hook install|uninstall|status [project-dir]`

独立管理 Claude Code Stop hook，不需要重新跑 `init`。

```bash
# 安装 hook
open-monitor hook install --config ./open-monitor.json

# 查看 hook 状态
open-monitor hook status

# 卸载 hook
open-monitor hook uninstall
```

### `open-monitor --version`

显示已安装版本。

---

## 配置文件说明

`open-monitor.json`（也支持 `.yaml`）：

```json
{
  "workspace": ".",
  "state_dir": ".open-monitor",
  "reports_dir": ".open-monitor/reports",
  "tasks": [
    {
      "name": "ai-session",
      "description": "验证最近一次 AI 编程会话的输出",
      "command": ["python3", "scripts/run.py"],
      "expected_interval_seconds": 86400,
      "max_runtime_seconds": 1800,
      "validate": {
        "description": "运行测试验证输出",
        "command": "python -m pytest --tb=short -q",
        "timeout_seconds": 300
      },
      "repair": {
        "cooldown_seconds": 300,
        "strategies": [
          {
            "id": "claude",
            "description": "让 claude 修复",
            "command": "claude --print \"修复 {workspace} 中的 {task_name}。问题：{issue_summary}。报告：{report_path}\""
          },
          {
            "id": "codex",
            "description": "让 codex 修复",
            "command": "codex -q \"修复 {task_name}：{issue_summary}。见 {report_path}\""
          }
        ]
      }
    }
  ]
}
```

### 顶层字段

| 字段 | 默认值 | 含义 |
| ------- | --------- | --------- |
| `workspace` | 配置文件所在目录 | 任务的工作目录 |
| `state_dir` | 各系统默认路径（见下） | 状态和日志的存储位置 |
| `reports_dir` | `<state_dir>/reports` | 故障报告存储位置 |

### 任务字段

| 字段 | 含义 |
| ------- | --------- |
| `name` | 唯一任务名称 |
| `description` | 人类可读的描述 |
| `command` | Shell 命令或字符串数组 |
| `expected_interval_seconds` | 超过此时间无成功运行则报警 |
| `max_runtime_seconds` | 运行超过此时间则报警（hung） |
| `env` | 额外的环境变量（对象） |
| `validate` | 结果验证步骤（见下） |
| `repair` | 修复配置（见下） |

### `validate` 块

```json
"validate": {
  "command": "python -m pytest",
  "description": "运行测试",
  "timeout_seconds": 300
}
```

每次任务成功执行后自动运行。若退出非零，该次运行被标记为 `validation-failed`——即使任务本身 exit 0。

### `repair` 块

```json
"repair": {
  "cooldown_seconds": 300,
  "strategies": [
    { "id": "claude", "command": "...", "description": "..." },
    { "id": "codex",  "command": "...", "description": "..." }
  ]
}
```

策略按顺序尝试，第一个通过后验证的策略即为成功，停止继续尝试。  
也支持直接写 `"command"` 字符串（单策略，向后兼容）。

---

## 修复命令模板变量

在任意修复命令中使用 `{变量}` 占位符：

| 变量 | 值 |
| ---------- | ------- |
| `{ai_tool}` | 自动检测到的 AI 工具名（`claude`、`codex`、`openclaw`…） |
| `{task_name}` | 任务名称 |
| `{task_description}` | 任务描述 |
| `{issue_type}` | `failed` / `validation-failed` / `stale` / `hung` / `never-ran` |
| `{issue_summary}` | 故障摘要 |
| `{validate_output}` | 验证命令 stdout+stderr 前 500 字符 |
| `{workspace}` | 工作目录路径 |
| `{state_dir}` | 状态目录路径 |
| `{report_path}` | 故障 Markdown 报告路径 |
| `{report_json_path}` | 故障 JSON 报告路径 |
| `{log_path}` | 最相关的日志文件路径 |
| `{last_run_id}` | 上次运行 ID |
| `{last_exit_code}` | 上次退出码 |
| `{strategy_id}` | 当前策略 ID（多策略时） |
| `{strategy_description}` | 当前策略描述（多策略时） |

**使用 `{ai_tool}` 的例子** — 同一份配置无论安装了哪个 AI 工具都能用：

```json
"command": "{ai_tool} --print \"修复 {task_name}：{issue_summary}。见 {report_path}。\""
```

---

## AI 工具自动检测

`open-monitor init` 和 `open-monitor check --repair` 会自动检测可用的 AI 工具。

检测优先级（第一个已安装的胜出）：

1. `OPEN_MONITOR_AI_TOOL` 环境变量（显式指定）
2. `claude`（Claude Code）
3. `codex`（OpenAI Codex CLI）
4. `openclaw`
5. `opencode`
6. `aider`

临时覆盖：

```bash
OPEN_MONITOR_AI_TOOL=codex open-monitor check --repair --config ./open-monitor.json
```

---

## 故障类型

| 类型 | 含义 |
| ------ | --------- |
| `failed` | 任务退出非零 |
| `validation-failed` | 任务 exit 0 但验证命令失败 |
| `stale` | 超过 `expected_interval_seconds` 无成功运行 |
| `hung` | 运行时间超过 `max_runtime_seconds` |
| `never-ran` | 首次观察到后从未运行 |

---

## 状态与日志文件

默认存储在系统标准目录：

| 系统 | 默认位置 |
| ---- | ----------------- |
| macOS | `~/Library/Application Support/open-monitor` |
| Linux | `$XDG_STATE_HOME/open-monitor` 或 `~/.local/state/open-monitor` |
| Windows | `%APPDATA%\open-monitor` |

可通过配置文件的 `state_dir` 字段或 `OPEN_MONITOR_STATE_DIR` 环境变量覆盖。

文件结构：

```text
.open-monitor/
  tasks/<task>.json               # 每个任务的最新状态
  runs/<task>/<run-id>.json       # 每次运行的记录
  logs/<task>/<run-id>.stdout.log
  logs/<task>/<run-id>.stderr.log
  reports/<incident-id>.md        # 人类可读报告
  reports/<incident-id>.json      # 机器可读报告
```

---

## 与调度器集成（cron / launchd / systemd）

Open Monitor 与调度器无关，可配合任意任务调度器使用。

**cron（Linux / macOS）：**

```cron
0 * * * * cd /path/to/project && open-monitor run --config ./open-monitor.json hourly-job
*/5 * * * * cd /path/to/project && open-monitor check --config ./open-monitor.json --repair
```

**launchd（macOS）：**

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

**systemd（Linux）：**

```ini
# /etc/systemd/system/open-monitor-check.service
[Service]
ExecStart=open-monitor check --config /path/to/open-monitor.json --repair
WorkingDirectory=/path/to/project
```

**Windows 任务计划程序：**

- 程序：`py`
- 参数：`-m open_monitor check --config C:\path\open-monitor.json --repair`

---

## 发布 Homebrew tap

1. 在 GitHub 创建名为 `homebrew-tap` 的仓库。
2. 将 `Formula/open-monitor.rb` 放入该仓库的 `Formula/` 目录。
3. 打 tag：`git tag v0.2.0 && git push --tags`
4. 生成 sha256：`curl -L <tarball-url> | shasum -a 256`
5. 将 sha256 填入 formula。

用户安装：

```bash
brew tap <your-github-username>/tap
brew install open-monitor
```

---

## 开发

```bash
git clone https://github.com/liasy032/open-monitor.git
cd open-monitor
pip install -e ".[dev]"
python3 -m pytest
```

---

English documentation: [README.md](README.md)
