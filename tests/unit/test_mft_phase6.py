from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from mft_cli.cli import main
from mft_cli.services import SystemService


class FakeOperationsNetwork:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url: str, headers: dict | None = None):
        self.urls.append(url)
        if url.endswith("/internal/health"):
            return 200, {"ok": True, "mode": "paper", "paper_trade": True, "paused": False,
                         "risk_locked": False, "messages": 4, "strategy": {"active": "observe_only"},
                         "api_key": "never-return-this"}
        if url.endswith("/api/v1/alerts"):
            return 200, {"status": "success", "data": {"alerts": [{
                "labels": {"alertname": "HighLatency", "severity": "warning", "account_number": "123"},
                "state": "firing", "activeAt": "2026-10-04T10:00:00Z", "value": "secret-value"}]}}
        if url.endswith("/-/ready"):
            return 200, None
        if url.endswith("/api/health"):
            return 200, {"database": "ok", "version": "fixture"}
        return 404, None

    def get_text(self, url: str, max_bytes: int = 262_144):
        self.urls.append(url)
        return 200, '# HELP engine_messages_total Count\nengine_messages_total{account_number="123"} 42\n'


class MftPhase6Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config.yaml").write_text('{"mode":"paper","paper_trade":true}', encoding="utf-8")
        self.network = FakeOperationsNetwork()
        self.service = SystemService(network=self.network, environ={})

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def call(self, *args: str) -> tuple[int, dict]:
        out = io.StringIO()
        code = main([*args, "--output", "json"], service=self.service, root=self.root,
                    run_root=self.root / "runs", stdout=out, stderr=io.StringIO())
        return code, json.loads(out.getvalue())

    def _prior_run(self) -> Path:
        directory = self.root / "runs" / "prior_run"
        directory.mkdir(parents=True)
        (directory / "started.json").write_text(json.dumps({"run_id": "prior_run", "started_at_utc": "2026-10-04T00:00:00Z"}), encoding="utf-8")
        artifact = directory / "report.json"
        artifact.write_text('{"result":"ok"}', encoding="utf-8")
        (directory / "events.jsonl").write_text(
            '{"ts_utc":"2026-10-04T00:00:00Z","event":"started","status":"RUNNING"}\n'
            '{"ts_utc":"2026-10-04T00:00:01Z","event":"finished","status":"PASS","message":"api_key=hidden"}\n',
            encoding="utf-8")
        (directory / "manifest.json").write_text(json.dumps({
            "run_id": "prior_run", "started_at_utc": "2026-10-04T00:00:00Z", "command": "config show",
            "result": {"status": "PASS", "data": {"api_key": "hidden"},
                       "artifacts": [str(artifact), str(self.root / "outside.json")]},
        }), encoding="utf-8")
        return directory

    def test_runs_list_show_artifacts_and_logs_are_bounded_and_redacted(self) -> None:
        directory = self._prior_run()
        code, listed = self.call("runs", "list", "--limit", "5")
        self.assertEqual(code, 0)
        self.assertIn("prior_run", [row["run_id"] for row in listed["data"]["runs"]])
        code, shown = self.call("runs", "show", "prior_run")
        self.assertEqual(code, 0)
        self.assertEqual(shown["data"]["manifest"]["result"]["data"]["api_key"], "[REDACTED]")
        code, artifacts = self.call("runs", "artifacts", "prior_run")
        self.assertEqual(code, 0)
        self.assertEqual(artifacts["data"]["artifacts"], [{"path": "report.json", "size_bytes": 15}])
        code, logs = self.call("runs", "logs", "prior_run", "--tail", "1")
        self.assertEqual(code, 0)
        self.assertEqual(len(logs["data"]["events"]), 1)
        self.assertNotIn("message", json.dumps(logs))
        self.assertTrue((directory / "manifest.json").is_file())

    def test_runs_reject_symlinked_run_directories(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "manifest.json").write_text('{"status":"PASS"}', encoding="utf-8")
        (self.root / "runs").mkdir()
        (self.root / "runs" / "linked_run").symlink_to(outside, target_is_directory=True)
        code, result = self.call("runs", "show", "linked_run")
        self.assertEqual(code, 4)
        self.assertEqual(result["status"], "UNAVAILABLE")

    def test_ops_services_and_metrics_use_fixed_local_gets_and_hide_labels(self) -> None:
        code, result = self.call("ops", "services", "status", "--service", "engine")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["services"]["engine"]["data"]["active_strategy"], "observe_only")
        self.assertNotIn("never-return-this", json.dumps(result))
        code, metrics = self.call("ops", "metrics")
        self.assertEqual(code, 0)
        self.assertEqual(metrics["data"]["metric_names"], ["engine_messages_total"])
        self.assertNotIn("account_number", json.dumps(metrics))
        self.assertTrue(all(url.startswith("http://127.0.0.1:") for url in self.network.urls))

    def test_ops_services_status_supports_all_read_only_local_probes(self) -> None:
        code, result = self.call("ops", "services", "status")
        self.assertEqual(code, 0)
        self.assertEqual({key: row["status"] for key, row in result["data"]["services"].items()},
                         {"engine": "PASS", "prometheus": "PASS", "grafana": "PASS"})
        self.assertTrue(any(url.endswith("/-/ready") for url in self.network.urls))
        self.assertTrue(any(url.endswith("/api/health") for url in self.network.urls))

    def test_ops_alerts_expose_only_allowlisted_fields(self) -> None:
        code, result = self.call("ops", "alerts")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["active_alerts"][0]["alertname"], "HighLatency")
        rendered = json.dumps(result)
        self.assertNotIn("account_number", rendered)
        self.assertNotIn("secret-value", rendered)
        self.assertNotIn("value", result["data"]["active_alerts"][0])

    def test_ops_logs_scrub_sensitive_engine_lines_and_omit_agent_messages(self) -> None:
        engine = self.root / "logs/system.log"
        engine.parent.mkdir(parents=True)
        engine.write_text('2026-10-04 INFO service healthy\n2026-10-04 INFO api_key=private\n'
                          '{"level":"INFO","account_number":"fixture-account"}\n', encoding="utf-8")
        agents = self.root / "intelligence/agents/logs"
        agents.mkdir(parents=True)
        (agents / "worker.jsonl").write_text(json.dumps({"ts_ist": "2026-10-04T12:00:00+05:30",
            "level": "INFO", "agent": "worker", "message": "private payload"}) + "\n", encoding="utf-8")
        code, result = self.call("ops", "logs", "--service", "engine")
        self.assertEqual(code, 0)
        self.assertNotIn("api_key=private", json.dumps(result))
        self.assertNotIn("fixture-account", json.dumps(result))
        self.assertIn("REDACTED", json.dumps(result))
        code, result = self.call("ops", "logs", "--service", "agents")
        self.assertEqual(code, 0)
        self.assertNotIn("private payload", json.dumps(result))

    def test_dashboard_views_are_allowlisted_and_open_is_dry_run_only_in_fixture(self) -> None:
        script = self.root / "infrastructure/ops/monitoring/live_dashboard.py"
        script.parent.mkdir(parents=True)
        script.touch()
        code, result = self.call("dashboard", "status", "--view", "risk")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["views"][0]["panel"], "RISK")
        self.assertTrue(result["data"]["views"][0]["read_only"])
        code, preview = self.call("--dry-run", "dashboard", "open", "--view", "live")
        self.assertEqual(code, 0)
        self.assertEqual(preview["data"]["execution"], "not_started")
        self.assertTrue(preview["data"]["mode_is_display_expectation_only"])

    def test_ops_jobs_use_only_allowlisted_pid_files_and_mft_run_records(self) -> None:
        runtime = self.root / "runtime"
        runtime.mkdir()
        (runtime / "trading_firm.pid").write_text("not-a-pid\n", encoding="ascii")
        prior = self.root / "runs" / "prior_job"
        prior.mkdir(parents=True)
        (prior / "started.json").write_text(json.dumps({"run_id": "prior_job", "started_at_utc": "2026-10-04T00:00:00Z"}), encoding="utf-8")
        code, listed = self.call("ops", "jobs", "list")
        self.assertEqual(code, 0)
        by_id = {row["id"]: row for row in listed["data"]["jobs"]}
        self.assertEqual(by_id["trading_engine"]["status"], "INVALID_PID_FILE")
        self.assertEqual(by_id["mft:prior_job"]["status"], "RUNNING")
        code, status = self.call("ops", "jobs", "status", "--job", "mft:prior_job")
        self.assertEqual(code, 0)
        self.assertEqual(status["data"]["job"]["kind"], "mft_run")
        code, rejected = self.call("ops", "jobs", "status", "--job", "arbitrary_pid:123")
        self.assertEqual(code, 4)
        self.assertEqual(rejected["status"], "UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
