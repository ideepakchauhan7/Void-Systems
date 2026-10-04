from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from mft_cli.cli import build_parser, main
from mft_cli.output import redact, render
from mft_cli.services import SystemService
import duckdb


class FakeNetwork:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url: str, headers: dict | None = None):
        self.urls.append(url)
        if url.endswith("/internal/health"):
            return 200, {"ok": True, "mode": "paper", "paper_trade": True, "strategy": {"active": "observe_only"}}
        return 200, {}


class MftCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config.yaml").write_text(json.dumps({
            "mode": "paper", "paper_trade": True, "max_order_value": 1000,
            "upstox_access_token": "must-not-appear", "nested": {"account_number": "123456"},
        }), encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def invoke(self, *args: str, service: SystemService | None = None) -> tuple[int, dict, str]:
        out, err = io.StringIO(), io.StringIO()
        rc = main(args, root=self.root, run_root=self.root / "runs", service=service, stdout=out, stderr=err)
        return rc, json.loads(out.getvalue()) if out.getvalue() else {}, err.getvalue()

    def test_global_options_and_help_are_available_before_or_after_action(self) -> None:
        parser = build_parser()
        self.assertEqual(parser.prog, "mft")
        before = parser.parse_args(["--output", "json", "system", "status"])
        after = parser.parse_args(["system", "status", "--output", "json"])
        self.assertEqual(before.output, after.output)
        self.assertEqual(before.command_spec.path, ("system", "status"))
        for domain, action in (("system", "status"), ("system", "doctor"), ("config", "show"), ("config", "validate")):
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
                parser.parse_args([domain, action, "--help"])
            self.assertEqual(caught.exception.code, 0)

    def test_config_show_redacts_output_and_manifest(self) -> None:
        rc, data, _ = self.invoke("config", "show", "--output", "json")
        self.assertEqual(rc, 0)
        self.assertEqual(data["data"]["config"]["upstox_access_token"], "[REDACTED]")
        self.assertEqual(data["data"]["config"]["nested"]["account_number"], "[REDACTED]")
        manifest = Path(data["artifacts"][0]).read_text(encoding="utf-8")
        self.assertNotIn("must-not-appear", manifest)
        self.assertNotIn("123456", manifest)

    def test_invalid_mode_and_env_mismatch_block(self) -> None:
        rc, data, _ = self.invoke("config", "validate", "--env", "live", "--output", "json")
        self.assertEqual(rc, 3)
        self.assertEqual(data["checks"]["selected_env"]["status"], "BLOCKED")
        (self.root / "config.yaml").write_text('{"mode": 4}', encoding="utf-8")
        rc, data, _ = self.invoke("config", "validate", "--output", "json")
        self.assertEqual(rc, 3)
        self.assertEqual(data["checks"]["mode"]["status"], "BLOCKED")

    def test_status_keeps_alpha_block_separate_from_paper_health(self) -> None:
        network = FakeNetwork()
        rc, data, _ = self.invoke("system", "status", "--output", "json", service=SystemService(network=network, environ={}))
        self.assertEqual(rc, 0)
        self.assertEqual(data["status"], "WARN")
        self.assertEqual(data["checks"]["data_quality"]["status"], "UNAVAILABLE")
        self.assertEqual(data["checks"]["engine"]["status"], "PASS")
        self.assertEqual(network.urls, ["http://127.0.0.1:18081/internal/health"])

    def test_doctor_online_uses_get_only_and_can_pass_on_fixture(self) -> None:
        signals = self.root / "intelligence/agents/signals"
        signals.mkdir(parents=True)
        quality = {"classification": "RESEARCH_CLEAN", "alpha_allowed": True}
        for name in ("research_data_quality.json", "research_historical_data_quality_days_1.json"):
            (signals / name).write_text(json.dumps(quality), encoding="utf-8")
        for name in ("research/data/lake/catalog/catalog.sqlite", "intelligence/agents/agents.db"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            sqlite3.connect(path).close()
        warehouse = self.root / "research/data/lake/warehouse/lake.duckdb"
        warehouse.parent.mkdir(parents=True, exist_ok=True)
        duckdb.connect(str(warehouse)).close()
        for name in (
            ".venv/bin/python", "build/backtest_runner",
            "research/data/research/alpha_data_pipeline.py", "research/data/research/data_quality_gate.py",
            "intelligence/agents/layer10_orchestrator/orchestrator.py",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        network = FakeNetwork()
        service = SystemService(network=network, environ={"UPSTOX_ACCESS_TOKEN": "fixture-secret"})
        rc, data, _ = self.invoke("system", "doctor", "--online", "--output", "json", service=service)
        self.assertEqual(rc, 0)
        self.assertEqual(data["status"], "PASS")
        self.assertIn("https://api.upstox.com/v2/user/profile", network.urls)
        self.assertNotIn("fixture-secret", json.dumps(data))

    def test_run_id_cannot_overwrite_completed_manifest(self) -> None:
        rc, data, _ = self.invoke("config", "validate", "--run-id", "fixture_1", "--output", "json")
        self.assertEqual(rc, 0)
        manifest = Path(data["artifacts"][0])
        original = manifest.read_bytes()
        rc, _, err = self.invoke("config", "validate", "--run-id", "fixture_1", "--output", "json")
        self.assertEqual(rc, 2)
        self.assertIn("cannot create run", err)
        self.assertEqual(original, manifest.read_bytes())

    def test_output_formats(self) -> None:
        payload = {"command": "system status", "status": "WARN", "mode": "paper", "run_id": "x", "checks": {}, "data": {}, "warnings": []}
        self.assertIn("status: WARN", render(payload, "yaml"))
        self.assertIn("system status: WARN", render(payload, "table"))
        self.assertEqual(redact({"url": "https://user:pass@host/path"})["url"], "[REDACTED]")
        self.assertTrue(redact({"redact_secrets": True})["redact_secrets"])


if __name__ == "__main__":
    unittest.main()
