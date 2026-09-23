from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ["AGENT_TEST_MODE"] = "true"

from agents.shared.hermes.evolution_engine import HermesEvolutionEngine
from agents.shared.hermes.memory_ingestor import HermesMemoryIngestor
from agents.shared.hermes.review_report import HermesReviewReport
from agents.shared.hermes.skill_registry import HermesSkillRegistry
from agents.shared.memory.long_term import LongTermMemory
from agents.shared.storage import SQLiteStore


class NullAPI:
    async def get_health(self) -> dict:
        return {"ok": True, "authorization": "Bearer should-not-leak"}

    async def get_positions(self) -> dict:
        return {"positions": []}

    async def get_pnl(self) -> dict:
        return {"pnl": 0}

    async def get_risk_metrics(self) -> dict:
        return {"risk": "ok"}


class FakeMemory:
    def __init__(self) -> None:
        self.rows = []

    def remember(self, *args, **kwargs) -> bool:
        self.rows.append(("remember", args, kwargs))
        return True

    def log_event(self, *args, **kwargs) -> str:
        self.rows.append(("event", args, kwargs))
        return "2026-05-12T00:00:00+05:30"


class HermesTests(unittest.TestCase):
    def test_redaction_blocks_tokens_and_secret_keys(self) -> None:
        text = 'Authorization: Bearer abcdefghijklmnop access_token="live-token-value" api_secret: verysecretvalue'
        redacted = HermesMemoryIngestor.redact_text(text)
        self.assertNotIn("abcdefghijklmnop", redacted)
        self.assertNotIn("live-token-value", redacted)
        self.assertNotIn("verysecretvalue", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_ingestor_handles_malformed_jsonl_and_missing_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "agents" / "logs"
            logs.mkdir(parents=True)
            (logs / "agent.jsonl").write_text(
                '{"agent":"a","level":"INFO","message":"ok"}\n'
                'not-json bearer abcdefghijklmnopqrstuvwxyz\n',
                encoding="utf-8",
            )
            ingestor = HermesMemoryIngestor(root, api=NullAPI())
            data = asyncio.run(ingestor.collect(max_lines=10, include_internal_snapshot=False))
            self.assertEqual(data["source_counts"]["log_entries"], 2)
            self.assertTrue(any(row.get("malformed") for row in data["recent_events"]))
            encoded = json.dumps(data)
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", encoded)

    def test_skill_registry_writes_review_only_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = HermesSkillRegistry(Path(tmp) / "skills")
            skill = registry.propose({
                "title": "Handle recurring feed warning",
                "source_agents": ["feed_health_agent"],
                "problem_pattern": "token access_token=secret-token-value appeared in source evidence",
                "proposed_skill": "Collect logs and produce a review-only diagnosis.",
            })
            self.assertEqual(skill["status"], "PROPOSED")
            base = Path(tmp) / "skills" / skill["id"]
            self.assertTrue((base / "skill.json").exists())
            self.assertTrue((base / "SKILL_PROPOSAL.md").exists())
            written = (base / "skill.json").read_text(encoding="utf-8")
            self.assertNotIn("secret-token-value", written)
            self.assertIn("[REDACTED]", written)

    def test_evolution_engine_degrades_without_model_and_proposes_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "agents" / "logs"
            logs.mkdir(parents=True)
            (logs / "agents.jsonl").write_text(
                '{"agent":"feed_health_agent","level":"WARNING","message":"stale feed recovered"}\n',
                encoding="utf-8",
            )
            engine = HermesEvolutionEngine(
                ingestor=HermesMemoryIngestor(root, api=NullAPI()),
                registry=HermesSkillRegistry(root / "agents" / "proposals" / "hermes_skills"),
                store=SQLiteStore(root / "agents" / "agents.db"),
                memory=FakeMemory(),
            )
            result = asyncio.run(engine.run_cycle("on_demand", max_lines=10, include_internal_snapshot=False, propose_skill=True))
            self.assertIn("Hermes on_demand cycle reviewed", result["summary"])
            self.assertEqual(len(result["skills"]), 1)
            self.assertEqual(result["skills"][0]["status"], "PROPOSED")

    def test_review_report_persists_openclaw_review_outcomes_to_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reviews = root / "intelligence" / "openclaw" / "reviews" / "20260512"
            reviews.mkdir(parents=True)
            review_doc = {
                "metadata": {
                    "id": "20260512-review",
                    "title": "Accept stale-feed playbook",
                    "source": "openclaw",
                    "decision": "ACCEPTED",
                    "tags": ["feed", "ops"],
                    "created_ns": 1,
                    "markdown_path": str(reviews / "review.md"),
                    "json_path": str(reviews / "review.json"),
                },
                "body": "Accepted as review-only playbook.",
            }
            (reviews / "review.json").write_text(json.dumps(review_doc), encoding="utf-8")
            logs = root / "intelligence" / "agents" / "logs"
            logs.mkdir(parents=True)
            (logs / "agents.jsonl").write_text(
                '{"agent":"feed_health_agent","level":"WARNING","message":"stale feed recovered"}\n',
                encoding="utf-8",
            )
            registry = HermesSkillRegistry(root / "intelligence" / "agents" / "proposals" / "hermes_skills")
            registry.propose({"id": "skill-one", "title": "Skill One"})
            memory = LongTermMemory(root / "memory.sqlite")
            report = HermesReviewReport(
                root,
                store=SQLiteStore(root / "intelligence" / "agents" / "agents.db"),
                memory=memory,
                registry=registry,
            ).generate(persist_review_memory=True)
            self.assertEqual(report["review_decisions"]["ACCEPTED"], 1)
            self.assertIn("20260512-review", report["remembered_reviews"])
            remembered = memory.read("orchestrator", "20260512-review")
            self.assertEqual(remembered["decision"], "ACCEPTED")
            self.assertTrue(Path(report["paths"]["markdown_path"]).exists())


def test_default_paths_are_the_real_agent_directories_whatever_the_cwd() -> None:
    """Both defaults used to be cwd-relative "void-systems/intelligence/agents/..."
    strings, and both constructors mkdir(parents=True) -- so every default-built
    store and registry silently wrote into a shadow tree inside the repo."""
    from agents.shared.hermes import skill_registry
    from agents.shared import storage

    agents_dir = Path(__file__).resolve().parents[2] / "intelligence" / "agents"
    assert storage.DEFAULT_DB_PATH == agents_dir / "agents.db"
    assert skill_registry.DEFAULT_ROOT == agents_dir / "proposals" / "hermes_skills"
    assert storage.DEFAULT_DB_PATH.is_absolute() and skill_registry.DEFAULT_ROOT.is_absolute()


if __name__ == "__main__":
    unittest.main()
