from __future__ import annotations

import io
import json
import re
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from intelligence.agents.shared.strategy_capability import DIAGNOSTIC_STRATEGIES, NON_TRADING_STRATEGIES
from mft_cli.cli import build_parser, main
from mft_cli.context import Context, REPO_ROOT
from mft_cli.research import ResearchService, _research_imports
from mft_cli.runs import sha256_file


class Phase3Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)

    def invoke(self, *args: str) -> tuple[int, dict]:
        out = io.StringIO()
        rc = main([*args, "--output", "json"], root=REPO_ROOT,
                  run_root=self.tmp_path / "runs", stdout=out, stderr=io.StringIO())
        return rc, json.loads(out.getvalue())

    def test_nested_help_and_source_registry(self) -> None:
        parser = build_parser()
        for path in (("data", "sources", "list"), ("data", "quality", "check"),
                     ("data", "features", "build"), ("backtest", "run")):
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
                parser.parse_args([*path, "--help"])
            self.assertEqual(caught.exception.code, 0)
        rc, payload = self.invoke("data", "sources", "validate")
        self.assertEqual(rc, 0)
        self.assertEqual(payload["status"], "PASS")
        rc, payload = self.invoke("data", "sources", "list")
        self.assertEqual(rc, 0)
        self.assertEqual(payload["mode"], "paper")
        self.assertEqual(payload["data"]["kind"], "data_requirements_not_connectors")
        rc, payload = self.invoke("data", "sources", "list", "--env", "live")
        self.assertEqual(rc, 3)
        self.assertEqual(payload["checks"]["selected_env"]["status"], "BLOCKED")

    def test_quality_audit_is_run_local_and_cannot_promote(self) -> None:
        root = self.tmp_path / "ticks" / "20261003"
        root.mkdir(parents=True)
        (root / "ticks.jsonl").write_text(
            '{"symbol":"NSE_EQ|TEST","capture_ns":1000000000,"ts_ns":1000000000}\n', encoding="utf-8")
        signal = REPO_ROOT / "intelligence/agents/signals/research_data_quality.json"
        before = sha256_file(signal)
        rc, payload = self.invoke("data", "quality", "check", "--date", "2026-10-03", "--tick-root", str(root.parent))
        self.assertEqual(rc, 3)
        self.assertEqual(payload["status"], "BLOCKED")
        self.assertTrue(Path(payload["artifacts"][1]).is_file())
        self.assertEqual(before, sha256_file(signal))

    def test_candle_quality_check_is_bounded_and_does_not_promote(self) -> None:
        signal = REPO_ROOT / "intelligence/agents/signals/research_historical_data_quality_days_1.json"
        before = sha256_file(signal)
        rc, payload = self.invoke("data", "quality", "check", "--dataset", "candles",
                                  "--from", "2026-10-01", "--to", "2026-10-03",
                                  "--instrument-key", "NSE_EQ|TEST", "--lake-root", str(self.tmp_path / "empty_lake"))
        self.assertEqual(rc, 3)
        self.assertEqual(payload["data"]["dataset"], "candles")
        self.assertEqual(before, sha256_file(signal))

    def test_ingest_plan_and_research_gate(self) -> None:
        rc, payload = self.invoke("data", "ingest", "plan", "--source", "upstox-intraday",
                                  "--from", "2026-10-01", "--to", "2026-10-03", "--symbols", "RELIANCE")
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["execution"], "not_started")
        self.assertEqual(payload["data"]["plan"]["bounded_requests"], 1)
        rc, payload = self.invoke("data", "ingest", "plan", "--source", "upstox-intraday",
                                  "--from", "2026-10-01", "--to", "2026-10-03",
                                  "--symbols", "RELIANCE,TCS", "--limit-instruments", "1")
        self.assertEqual(rc, 3)
        rc, payload = self.invoke("research", "run", "--strategy", "a2_momentum")
        self.assertEqual(rc, 3)
        self.assertEqual(payload["status"], "BLOCKED")
        rc, report = self.invoke("research", "report", payload["run_id"])
        self.assertEqual(rc, 0)
        self.assertEqual(report["data"]["runs"][0]["status"], "BLOCKED")
        self.assertEqual(report["data"]["runs"][0]["checks"]["gate"]["status"], "BLOCKED")

    def test_ingest_run_calls_only_the_named_bounded_adapter(self) -> None:
        global_args = Namespace(config="config.yaml", env=None, dry_run=False, output="json",
                                verbose=False, quiet=False, no_color=True)
        ctx = Context.from_args(global_args, "fixture", REPO_ROOT, self.tmp_path / "runs")
        args = Namespace(source="upstox-intraday", start="2026-10-01", end="2026-10-03",
                         symbols="RELIANCE", unit="minutes", interval=1,
                         limit_instruments=1, limit_windows=1)
        preview = SimpleNamespace(returncode=0, stdout=json.dumps({"dry_run": True,
            "instrument_count": 1, "instrument_keys": ["NSE_EQ|INE002A01018"],
            "window_counts": {"NSE_EQ|INE002A01018": 1}}))
        with patch("mft_cli.research.subprocess.run", side_effect=[preview, SimpleNamespace(returncode=0)]) as run:
            result = ResearchService().ingest(ctx, "run", args)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("no backfill summary", result["checks"]["ingest"]["detail"])
        self.assertEqual(run.call_count, 2)
        self.assertIn("--dry-run", run.call_args_list[0].args[0])
        command = run.call_args_list[1].args[0]
        self.assertEqual(command[1:3], ["-m", "data.research.intraday_backfill"])
        self.assertIn("--limit-instruments", command)
        self.assertEqual(run.call_args.kwargs["env"]["VOID_SYSTEMS_MODE"], "paper")

    def test_universe_build_writes_only_into_run_directory(self) -> None:
        source = self.tmp_path / "instruments.json"
        source.write_text(json.dumps({"instruments": [{
            "exchange": "NSE", "instrument_key": "NSE_EQ|INE002A01018",
            "symbol": "RELIANCE", "segment": "NSE_EQ", "type": "EQ",
            "lot_size": 1, "tick_size": 0.05, "expiry": "", "strike": 0,
        }]}), encoding="utf-8")
        governing = REPO_ROOT / "intelligence/agents/signals/research_universe.json"
        before = sha256_file(governing)
        rc, payload = self.invoke("universe", "build", "--instruments", str(source),
                                  "--max-tier-a", "1", "--max-tier-b", "1")
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["total_instruments"], 1)
        self.assertEqual(payload["data"]["activation"], "review_required")
        run_dir = Path(payload["artifacts"][-1]).parent
        for path in payload["artifacts"][:-1]:
            self.assertTrue(Path(path).is_file())
            self.assertTrue(Path(path).is_relative_to(run_dir))
        self.assertEqual(before, sha256_file(governing))

    def test_research_run_accepts_ranker_list_report_without_promoting(self) -> None:
        _research_imports(REPO_ROOT)
        from agents.research import alpha_candidate_ranker

        global_args = Namespace(config="config.yaml", env=None, dry_run=False, output="json",
                                verbose=False, quiet=False, no_color=True)
        ctx = Context.from_args(global_args, "fixture", REPO_ROOT, self.tmp_path / "runs")
        ctx.run_dir.mkdir(parents=True)
        service = ResearchService()
        service.system._quality = lambda _: {"status": "PASS"}

        def fake_ranker(**kwargs):
            Path(kwargs["report_path"]).write_text("[]\n", encoding="utf-8")
            return []

        with patch.object(alpha_candidate_ranker, "rank_candidates", side_effect=fake_ranker):
            result = service.research(ctx, "run", Namespace(strategy="a2_momentum"))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["data"]["promotion"], "review_required")
        self.assertTrue(Path(result["artifacts"][0]).is_file())

    def test_a2_study_adapter_keeps_evidence_run_local_and_full_pool(self) -> None:
        _research_imports(REPO_ROOT)
        from agents.research import alpha_candidate_ranker

        canonical, extra = self.tmp_path / "canonical", self.tmp_path / "extra"
        canonical.mkdir()
        extra.mkdir()
        base = {"alpha_name": "fixture_alpha", "sharpe_ratio": 1.0,
                "study": {"strategy": "A2 cross-sectional momentum, monthly rebalance"}}
        (canonical / "backtest_fixture_alpha_20260101.json").write_text(json.dumps(base), encoding="utf-8")
        (extra / "backtest_fixture_alpha_20261004.json").write_text(json.dumps({**base, "sharpe_ratio": 2.0}), encoding="utf-8")
        corpus, superseded = alpha_candidate_ranker.load_deduped_evidence_corpus(
            str(canonical), extra_directory=extra)
        self.assertEqual((len(corpus), superseded, corpus[0].sharpe), (1, 1, 2.0))

        global_args = Namespace(config="config.yaml", env=None, dry_run=False, output="json",
                                verbose=False, quiet=False, no_color=True)
        ctx = Context.from_args(global_args, "fixture", REPO_ROOT, self.tmp_path / "runs")
        ctx.run_dir.mkdir(parents=True)
        pit = self.tmp_path / "pit"
        pit.mkdir()
        service = ResearchService()
        service.system._quality = lambda _: {"status": "PASS"}

        def fake_study(command, **kwargs):
            out_dir = Path(command[command.index("--out-dir") + 1])
            out_dir.mkdir()
            (out_dir / "backtest_fixture_alpha_20261004.json").write_text(json.dumps(base), encoding="utf-8")
            self.assertEqual(command[command.index("--price-source") + 1], "pit")
            return SimpleNamespace(returncode=0)

        def fake_ranker(**kwargs):
            self.assertEqual(kwargs["extra_evidence_dir"], ctx.run_dir / "evidence")
            Path(kwargs["report_path"]).write_text("[]\n", encoding="utf-8")
            return []

        with patch("mft_cli.research.subprocess.run", side_effect=fake_study), \
             patch.object(alpha_candidate_ranker, "rank_candidates", side_effect=fake_ranker):
            result = service.research(ctx, "run", Namespace(strategy="a2_momentum", execute_study=True,
                end_date="2026-10-03", pit_root=str(pit), timeout_sec=30))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["data"]["source"], "historical_and_run_evidence")
        self.assertEqual(len(result["data"]["evidence"]), 1)

    def test_factory_capability_mirror_and_scorecard_preflight(self) -> None:
        source = (REPO_ROOT / "markets/strategies/base/strategy_factory.h").read_text(encoding="utf-8")
        non_trading = source.split("inline bool is_non_trading_strategy", 1)[1].split("}", 1)[0]
        diagnostic = source.split("inline bool is_diagnostic_strategy", 1)[1].split("}", 1)[0]
        self.assertEqual(set(re.findall(r'name == "([^"]+)"', non_trading)), NON_TRADING_STRATEGIES)
        self.assertEqual(set(re.findall(r'name == "([^"]+)"', diagnostic)), DIAGNOSTIC_STRATEGIES)
        sys.path.insert(0, str(REPO_ROOT / "research"))
        from data.research.backtest_scorecard import preflight_command

        self.assertEqual(preflight_command(["build/backtest_runner", "--strategy=statarb_v3"]), "unsupported_alpha_strategy")
        self.assertEqual(preflight_command(["build/backtest_runner", "--strategy=momentum_intraday"]), "unsupported_alpha_strategy")
        self.assertEqual(preflight_command(["build/backtest_runner", "--strategy=observe_only"]), "diagnostic_not_alpha")
        self.assertEqual(preflight_command(["build/backtest_runner", "--strategy=paper_smoke"]), "diagnostic_not_alpha")

    def test_unsupported_backtest_rejected_and_synthetic_replay_is_diagnostic(self) -> None:
        replay = "research/data/market_data/prod_replay.jsonl"
        rc, blocked = self.invoke("backtest", "run", "--strategy", "statarb_v3", "--replay", replay)
        self.assertEqual(rc, 3)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertFalse((Path(blocked["artifacts"][0]).parent / "backtest").exists())
        rc, payload = self.invoke("backtest", "run", "--strategy", "observe_only", "--replay", replay)
        self.assertEqual(rc, 0)
        self.assertEqual(payload["data"]["plan"]["purpose"], "DIAGNOSTIC_NO_ALPHA")
        self.assertFalse(payload["data"]["alpha_evidence"])
        self.assertTrue(Path(payload["artifacts"][1]).is_file())
        rc, compared = self.invoke("backtest", "compare", payload["run_id"])
        self.assertEqual(rc, 0)
        self.assertEqual(compared["data"]["runs"][0]["metrics"], payload["data"]["metrics"])


if __name__ == "__main__":
    unittest.main()
