from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mft_cli.cli import main
from mft_cli.services import SystemService


class MftResearchDataStageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config.yaml").write_text('{"mode":"paper","paper_trade":true}', encoding="utf-8")
        self.source = self.root / "research/data/reference_data/instruments.json"
        self.source.parent.mkdir(parents=True)
        self.source.write_text(json.dumps({"instruments": [
            {"exchange": "NSE", "instrument_key": "NSE_EQ|ABC", "symbol": "ABC",
             "segment": "NSE_EQ", "type": "EQ", "lot_size": 1, "tick_size": 0.05},
            {"exchange": "NSE", "instrument_key": "NSE_FO|NIFTY", "symbol": "NIFTY 25000 CE 30 DEC 26",
             "segment": "NSE_FO", "type": "CE", "lot_size": 65, "tick_size": 0.05,
             "expiry": "1798617599000", "strike": 25000},
        ]}), encoding="utf-8")
        self.stats = self.root / "research/data/market_data/stats.json"
        self.stats.parent.mkdir(parents=True)
        self.stats.write_text(json.dumps({"stats": {"NSE_EQ|ABC": {"average_daily_volume": 100000}}}), encoding="utf-8")
        self.service = SystemService(environ={})

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def call(self, *args: str) -> tuple[int, dict]:
        output = io.StringIO()
        code = main([*args, "--output", "json"], service=self.service, root=self.root,
                    run_root=self.root / "runs", stdout=output, stderr=io.StringIO())
        return code, json.loads(output.getvalue())

    def test_universe_stage_redirects_all_writes_under_mft_run(self) -> None:
        source_before = self.source.read_bytes()
        stats_before = self.stats.read_bytes()
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "universe")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["data"]["stage"], "universe")
        self.assertEqual(result["data"]["total_instruments"], 2)
        self.assertFalse(result["data"]["alpha_allowed"])
        self.assertFalse(result["data"]["paper_enable_allowed"])
        self.assertFalse(result["data"]["network_accessed"])
        run_dir = self.root / "runs" / result["run_id"]
        for artifact in result["artifacts"]:
            Path(artifact).resolve().relative_to(run_dir.resolve())
        self.assertTrue((run_dir / "research_data/universe/research_universe_latest.json").is_file())
        self.assertTrue((run_dir / "research_data/universe/instrument_catalog.sqlite").is_file())
        self.assertTrue((run_dir / "research_data/signals/research_universe.json").is_file())
        self.assertTrue((run_dir / "research_data/lake/catalog/catalog.sqlite").is_file())
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertEqual(self.stats.read_bytes(), stats_before)
        self.assertFalse((self.root / "research/data/universe").exists())
        self.assertFalse((self.root / "research/data/lake").exists())
        self.assertFalse((self.root / "intelligence/agents/signals").exists())

    def test_instrument_snapshot_stage_redirects_collector_output_under_mft_run(self) -> None:
        source_before = self.source.read_bytes()
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "instrument_snapshot")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["data"]["stage"], "instrument_snapshot")
        self.assertEqual(result["data"]["collector_status"], "OK")
        self.assertEqual(result["data"]["total_instruments"], 2)
        self.assertFalse(result["data"]["network_accessed"])
        run_dir = self.root / "runs" / result["run_id"]
        for artifact in result["artifacts"]:
            Path(artifact).resolve().relative_to(run_dir.resolve())
        dataset = self.root / result["data"]["dataset_path"]
        dataset.resolve().relative_to(run_dir.resolve())
        self.assertTrue(dataset.is_file())
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertFalse((self.root / "research/data/lake").exists())

    def test_static_option_chain_stage_redirects_collector_output_under_mft_run(self) -> None:
        source_before = self.source.read_bytes()
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "option_static_chains")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["data"]["stage"], "option_static_chains")
        self.assertEqual(result["data"]["collector_status"], "OK")
        self.assertEqual(result["data"]["chain_count"], 1)
        run_dir = self.root / "runs" / result["run_id"]
        for artifact in result["artifacts"]:
            Path(artifact).resolve().relative_to(run_dir.resolve())
        dataset = self.root / result["data"]["dataset_path"]
        dataset.resolve().relative_to(run_dir.resolve())
        self.assertEqual(len(dataset.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertFalse((self.root / "research/data/lake").exists())

    def test_historical_ohlc_stage_is_bounded_and_writes_only_to_run(self) -> None:
        from data.research.collectors import CollectorResult

        class StubClient:
            error_samples: list[str] = []

            def available(self) -> bool:
                return True

            async def historical_candles(self, instrument_key: str, interval: str, days: int) -> list[dict]:
                return [{"instrument_key": instrument_key, "interval": interval, "close": 101.0}]

        source_before = self.source.read_bytes()
        with patch("data.research.collectors.UpstoxResearchClient", StubClient):
            code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "historical_ohlc",
                                     "--instrument-key", "NSE_EQ|ABC", "--days", "3")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["collector_status"], "OK")
        self.assertEqual(result["data"]["row_count"], 1)
        self.assertTrue(result["data"]["network_accessed"])
        run_dir = self.root / "runs" / result["run_id"]
        dataset = self.root / result["data"]["dataset_path"]
        dataset.resolve().relative_to(run_dir.resolve())
        self.assertTrue(dataset.is_file())
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertFalse((self.root / "research/data/lake").exists())

    def test_historical_ohlc_rejects_unlisted_keys_before_client_creation(self) -> None:
        with patch("data.research.collectors.UpstoxResearchClient") as client:
            code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "historical_ohlc",
                                     "--instrument-key", "NOT_IN_REFERENCE")
        self.assertEqual(code, 3)
        self.assertEqual(result["status"], "BLOCKED")
        client.assert_not_called()

    def test_alternative_research_stage_uses_bounded_fixture_collector(self) -> None:
        from data.research.collectors import CollectorResult

        async def fake_collect(_collector):
            output = self.root / "runs" / "PLACEHOLDER"
            return [CollectorResult("alternative/nse_indices", "OK", 1, str(output / "indices.jsonl"))]

        with patch("data.research.collectors.AlternativeResearchCollector.collect", fake_collect):
            code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "alternative_research",
                                     "--index-symbol", "NIFTY", "--equity-symbol", "RELIANCE")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["collector_count"], 1)
        self.assertTrue(result["data"]["network_accessed"])
        self.assertFalse(result["data"]["alpha_allowed"])
        self.assertFalse(result["data"]["paper_enable_allowed"])

    def test_dry_run_network_stage_does_not_construct_network_collectors(self) -> None:
        with patch("data.research.collectors.UpstoxResearchClient") as client:
            code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "historical_ohlc", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["execution"], "not_started")
        client.assert_not_called()

    def test_broad_pipeline_without_stage_stays_unavailable(self) -> None:
        code, result = self.call("pipeline", "run", "--name", "research_data")
        self.assertNotEqual(code, 0)
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["data"]["execution"], "unavailable")
        self.assertFalse((self.root / "research/data/universe").exists())

    def test_dry_run_does_not_build_selected_stage(self) -> None:
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "universe", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["execution"], "not_started")
        run_dir = self.root / "runs" / result["run_id"]
        self.assertFalse((run_dir / "research_data").exists())
        self.assertFalse((self.root / "research/data/universe").exists())

    def test_duplicate_instrument_keys_are_blocked_before_build(self) -> None:
        payload = json.loads(self.source.read_text(encoding="utf-8"))
        payload["instruments"].append(dict(payload["instruments"][0]))
        self.source.write_text(json.dumps(payload), encoding="utf-8")
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "universe")
        self.assertNotEqual(code, 0)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("duplicate", result["data"]["detail"])
        self.assertFalse((self.root / "research/data/universe").exists())

    def test_run_input_snapshot_redacts_token_fields(self) -> None:
        payload = json.loads(self.source.read_text(encoding="utf-8"))
        payload["instruments"][0]["api_token"] = "fixture-secret-value"
        self.source.write_text(json.dumps(payload), encoding="utf-8")
        code, result = self.call("pipeline", "run", "--name", "research_data", "--stage", "universe")
        self.assertEqual(code, 0)
        snapshot = self.root / "runs" / result["run_id"] / "research_data/input/instruments.json"
        self.assertNotIn("fixture-secret-value", snapshot.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
