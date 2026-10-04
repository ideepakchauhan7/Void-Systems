from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from mft_cli.cli import main
from mft_cli.orchestration import AGENTS
from mft_cli.services import SystemService


class Phase5Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "config.yaml").write_text(json.dumps({"mode": "paper", "paper_trade": True}), encoding="utf-8")
        for spec in AGENTS.values():
            path = self.root / spec.path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('parser.add_argument("--test", action="store_true")\n', encoding="utf-8")
        self.service = SystemService(environ={})

    def tearDown(self) -> None:
        self.temp.cleanup()

    def call(self, *args: str) -> tuple[int, dict]:
        out = io.StringIO()
        code = main([*args, "--output", "json"], service=self.service, root=self.root,
                    run_root=self.root / "runs", stdout=out, stderr=io.StringIO())
        return code, json.loads(out.getvalue())

    def test_workflow_run_is_audited_and_never_deploys(self) -> None:
        code, row = self.call("workflow", "run", "--name", "research_to_paper",
                              "--strategy", "a2mom_12m1_quintile_longonly")
        self.assertEqual(code, 3)
        self.assertEqual(row["data"]["decision"], "REVIEW_ONLY")
        self.assertEqual(row["data"]["actions_taken"], [])
        self.assertEqual(row["data"]["orders_emitted"], 0)
        self.assertTrue(Path(row["artifacts"][0]).is_file())

    def test_workflow_status_stays_blocked_when_config_fails(self) -> None:
        (self.root / "config.yaml").write_text("not-json", encoding="utf-8")
        code, row = self.call("workflow", "run", "--name", "research_to_paper",
                              "--strategy", "a2mom_12m1_quintile_longonly")
        self.assertEqual(code, 3)
        self.assertEqual(row["status"], "BLOCKED")
        self.assertEqual(row["data"]["stages"][0]["status"], "BLOCKED")

    def test_workflow_status_and_logs_read_prior_run(self) -> None:
        code, run = self.call("workflow", "run", "--name", "paper_to_live", "--strategy", "sample")
        self.assertEqual(code, 3)
        target = run["run_id"]
        code, status = self.call("workflow", "status", "--target-run-id", target)
        self.assertEqual(code, 0)
        self.assertEqual(status["data"]["record"]["workflow"], "paper_to_live")
        code, logs = self.call("workflow", "logs", "--target-run-id", target)
        self.assertEqual(code, 0)
        self.assertTrue(logs["data"]["events"])

    def test_agent_registry_and_logs_never_expose_free_form_payloads(self) -> None:
        code, registry = self.call("agents", "registry", "validate")
        self.assertEqual(code, 0)
        log = self.root / "intelligence/agents/logs/alpha_candidate_ranker.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text(json.dumps({"ts_ist": "2026-10-04T10:00:00+05:30", "level": "INFO",
            "agent": "alpha_candidate_ranker", "message": "api_key=must-not-appear"}) + "\n", encoding="utf-8")
        code, logs = self.call("agent", "logs", "--agent", "alpha_candidate_ranker")
        self.assertEqual(code, 0)
        self.assertNotIn("must-not-appear", json.dumps(logs))
        self.assertNotIn("message", json.dumps(logs))

    def test_agent_run_requires_safe_test_mode_and_explicit_artifact_ack(self) -> None:
        code, row = self.call("agent", "run", "--agent", "alpha_candidate_ranker")
        self.assertEqual(code, 3)
        self.assertEqual(row["checks"]["mode"]["status"], "BLOCKED")
        code, row = self.call("agent", "run", "--agent", "alpha_candidate_ranker", "--test")
        self.assertEqual(code, 3)
        self.assertEqual(row["checks"]["artifacts"]["status"], "BLOCKED")
        code, row = self.call("agent", "run", "--agent", "alpha_candidate_ranker", "--test", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(row["data"]["execution"], "not_started")

    def test_pipeline_run_defaults_to_nonexecution(self) -> None:
        code, preview = self.call("pipeline", "run", "--name", "research_data", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(preview["data"]["execution"], "not_started")
        code, blocked = self.call("pipeline", "run", "--name", "research_data")
        self.assertEqual(code, 4)
        self.assertIn("no run-local adapter", blocked["checks"]["pipeline"]["detail"])

    def test_debate_dry_run_does_not_call_model_router(self) -> None:
        code, row = self.call("agent", "debate", "--topic", "Review a hypothetical risk gate",
            "--agents", "quant-researcher,risk-manager", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(row["data"]["execution"], "not_started")
        code, blocked = self.call("agent", "debate", "--topic", "api_key=secret", "--dry-run")
        self.assertEqual(code, 3)
        self.assertIn("credential", blocked["checks"]["topic"]["detail"])


if __name__ == "__main__":
    unittest.main()
