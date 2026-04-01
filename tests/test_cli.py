import json
from pathlib import Path

from open_monitor.cli import main


def write_config(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "open-monitor.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def test_run_records_success(tmp_path):
    config_path = write_config(
        tmp_path,
        {
            "workspace": str(tmp_path),
            "state_dir": str(tmp_path / ".state"),
            "reports_dir": str(tmp_path / ".state" / "reports"),
            "tasks": [
                {
                    "name": "hello",
                    "command": ["python3", "-c", "print('hello from task')"],
                    "expected_interval_seconds": 3600,
                }
            ],
        },
    )

    exit_code = main(["run", "--config", str(config_path), "hello"])

    assert exit_code == 0
    state = json.loads((tmp_path / ".state" / "tasks" / "hello.json").read_text(encoding="utf-8"))
    assert state["last_status"] == "success"
    assert Path(state["last_stdout_log"]).read_text(encoding="utf-8").strip() == "hello from task"


def test_check_detects_failure_and_runs_repair(tmp_path):
    repair_marker = tmp_path / "repair.txt"
    config_path = write_config(
        tmp_path,
        {
            "workspace": str(tmp_path),
            "state_dir": str(tmp_path / ".state"),
            "reports_dir": str(tmp_path / ".state" / "reports"),
            "tasks": [
                {
                    "name": "broken",
                    "command": ["python3", "-c", "import sys; sys.exit(5)"],
                    "repair": {
                        "command": [
                            "python3",
                            "-c",
                            "from pathlib import Path; Path(r'%s').write_text('fixed', encoding='utf-8')"
                            % repair_marker
                        ]
                    },
                }
            ],
        },
    )

    run_exit = main(["run", "--config", str(config_path), "broken"])
    check_exit = main(["check", "--config", str(config_path), "--repair"])

    assert run_exit == 5
    assert check_exit == 1
    assert repair_marker.read_text(encoding="utf-8") == "fixed"
    reports = list((tmp_path / ".state" / "reports").glob("*.md"))
    assert reports, "Expected at least one incident report"
    report_text = reports[0].read_text(encoding="utf-8")
    assert "Issue type: failed" in report_text
    assert "## Repair" in report_text


def test_check_detects_stale_task(tmp_path):
    state_dir = tmp_path / ".state"
    task_dir = state_dir / "tasks"
    task_dir.mkdir(parents=True)
    task_dir.joinpath("stale-job.json").write_text(
        json.dumps(
            {
                "first_seen_at": "2026-01-01T00:00:00Z",
                "last_status": "success",
                "last_run_id": "run-1",
                "last_finished_at": "2026-01-01T00:00:00Z",
                "last_success_at": "2026-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    config_path = write_config(
        tmp_path,
        {
            "workspace": str(tmp_path),
            "state_dir": str(state_dir),
            "reports_dir": str(state_dir / "reports"),
            "tasks": [
                {
                    "name": "stale-job",
                    "command": ["python3", "-c", "print('unused')"],
                    "expected_interval_seconds": 60,
                }
            ],
        },
    )

    check_exit = main(["check", "--config", str(config_path)])

    assert check_exit == 1
    reports = list((state_dir / "reports").glob("*.md"))
    assert reports, "Expected stale task report"
    assert "Issue type: stale" in reports[0].read_text(encoding="utf-8")
