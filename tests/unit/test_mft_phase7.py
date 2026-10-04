from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from mft_cli.cli import main
from mft_cli.services import SystemService


class MftCandidatePipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "config.yaml").write_text('{"mode":"paper","paper_trade":true}', encoding="utf-8")
        asof = "2026-10-03"
        feature_root = self.root / "research/data/analytics/research"
        feature_root.mkdir(parents=True)
        self.feature_path = feature_root / "alpha_feature_store_20261003.json"
        self.feature_path.write_text(json.dumps({
            "asof_date": asof,
            "market_features": {"flow_bias": "ACCUMULATION", "macro_bias": "WATCH"},
            "symbol_features": [
                {"symbol": "ABC", "event_score": 12.0, "theme_score": 6.0,
                 "theme_counts": {"deal_activity": 2, "earnings": 1},
                 "research_tags": ["deal_activity", "earnings"], "latest_headline": "ABC sample"},
                {"symbol": "XYZ", "event_score": 10.0, "theme_score": 4.0,
                 "theme_counts": {"investor_event": 3}, "research_tags": ["investor_event"],
                 "latest_headline": "XYZ sample"},
            ],
        }), encoding="utf-8")
        quality = {"classification": "RESEARCH_CLEAN", "alpha_allowed": True, "reason": "fixture"}
        (feature_root / "data_quality_20261003.json").write_text(json.dumps(quality), encoding="utf-8")
        signals = self.root / "intelligence/agents/signals"
        signals.mkdir(parents=True)
        for name in ("research_data_quality.json", "research_historical_data_quality_days_1.json"):
            (signals / name).write_text(json.dumps(quality), encoding="utf-8")
        self.service = SystemService(environ={})

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def call(self, *args: str) -> tuple[int, dict]:
        output = io.StringIO()
        code = main([*args, "--output", "json"], service=self.service, root=self.root,
                    run_root=self.root / "runs", stdout=output, stderr=io.StringIO())
        return code, json.loads(output.getvalue())

    def test_candidate_pipeline_writes_all_outputs_inside_mft_run(self) -> None:
        source_before = self.feature_path.read_bytes()
        code, result = self.call("pipeline", "run", "--name", "candidate_research")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "WARN")
        self.assertEqual(result["data"]["execution"], "completed")
        self.assertTrue(result["data"]["review_only"])
        self.assertGreater(result["data"]["candidate_count"], 0)
        self.assertGreater(result["data"]["unsupported_engine_experiments"], 0)
        run_dir = self.root / "runs" / result["run_id"]
        for artifact in result["data"].get("artifacts", result["artifacts"]):
            Path(artifact).resolve().relative_to(run_dir.resolve())
        self.assertEqual(self.feature_path.read_bytes(), source_before)
        self.assertFalse((self.root / "research/data/analytics/research/alpha_candidates_20261003.json").exists())
        self.assertFalse((self.root / "research/data/analytics/research/alpha_experiment_plan_20261003.json").exists())
        self.assertFalse((self.root / "intelligence/agents/proposals/alpha_candidates/promotion_gate_20261003.json").exists())
        self.assertFalse((self.root / "intelligence/agents/signals/research_alpha_candidates.json").exists())
        self.assertTrue((run_dir / "lake/catalog/catalog.sqlite").is_file())
        self.assertTrue((run_dir / "pipeline.json").is_file())
        plans = list((run_dir / "analytics").glob("alpha_experiment_plan_*.json"))
        self.assertEqual(len(plans), 1)
        plan = json.loads(plans[0].read_text(encoding="utf-8"))["experiment_plan"]
        self.assertTrue(all(row["status"] == "UNAVAILABLE_ENGINE_FACTORY" for row in plan))
        self.assertTrue(all("command" not in row for row in plan))

    def test_candidate_pipeline_blocks_and_writes_no_candidates_when_governing_quality_is_dirty(self) -> None:
        signals = self.root / "intelligence/agents/signals"
        dirty = {"classification": "PARTIAL", "alpha_allowed": False, "reason": "fixture partial"}
        for name in ("research_data_quality.json", "research_historical_data_quality_days_1.json"):
            (signals / name).write_text(json.dumps(dirty), encoding="utf-8")
        code, result = self.call("pipeline", "run", "--name", "candidate_research")
        self.assertEqual(code, 3)
        self.assertEqual(result["data"]["data_quality_status"], "BLOCKED")
        self.assertEqual(result["data"]["candidate_count"], 0)
        run_dir = self.root / "runs" / result["run_id"]
        signal = json.loads((run_dir / "signals/research_alpha_candidates.json").read_text(encoding="utf-8"))
        self.assertEqual(signal["promotion_gate"]["status"], "BLOCKED_DATA_QUALITY")
        lake_rows = list((run_dir / "lake/raw/features/alpha_candidate_baskets").rglob("*.json"))
        self.assertTrue(lake_rows)
        self.assertGreater(lake_rows[0].stat().st_size, 0)

    def test_candidate_pipeline_dry_run_does_not_read_or_write_adapter_outputs(self) -> None:
        code, result = self.call("pipeline", "run", "--name", "candidate_research", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["execution"], "not_started")
        run_dir = self.root / "runs" / result["run_id"]
        self.assertFalse((run_dir / "lake").exists())
        self.assertFalse((run_dir / "analytics").exists())

    def test_candidate_pipeline_rejects_non_finite_feature_values(self) -> None:
        raw = self.feature_path.read_text(encoding="utf-8").replace('"flow_bias": "ACCUMULATION"', '"flow_bias": 1e999')
        self.feature_path.write_text(raw, encoding="utf-8")
        code, result = self.call("pipeline", "run", "--name", "candidate_research")
        self.assertEqual(code, 3)
        self.assertIn("non-finite", result["checks"]["feature_store"]["detail"])
        self.assertFalse((self.root / "runs" / result["run_id"] / "lake").exists())


if __name__ == "__main__":
    unittest.main()
