from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ["AGENT_TEST_MODE"] = "true"

from agents.shared.memory.episodic import EpisodicMemory
from agents.shared.memory.long_term import LongTermMemory
from agents.shared.memory.procedural import ProceduralMemory
from agents.shared.memory.short_term import ShortTermMemory


class MemoryTests(unittest.TestCase):
    def test_short_term_rolls(self) -> None:
        mem = ShortTermMemory("test_agent", max_exchanges=1)
        mem.add("user", "hello")
        mem.add("assistant", "ok")
        mem.add("user", " ".join(["NSE_EQ|ABC"] * 250))
        messages = mem.get_messages()
        self.assertEqual(len(messages), 2)
        self.assertEqual(len(messages[-1]["content"].split()), 250)

    def test_long_term_sqlite_wal_read_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem = LongTermMemory(Path(tmp) / "memory.sqlite")
            self.assertTrue(mem.write("agent", "risk", "dll", {"limit": 100}, importance=5, expires_days=1))
            self.assertEqual(mem.read("agent", "dll"), {"limit": 100})
            self.assertEqual(mem.read_category("agent", "risk"), [{"limit": 100}])
            stats = mem.get_stats("agent")
            self.assertGreaterEqual(stats["total_writes"], 1)
            self.assertGreaterEqual(stats["total_reads"], 2)

    def test_episodic_log_and_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mem = EpisodicMemory(Path(tmp) / "events.jsonl")
            ts = mem.log("agent", "RISK_BREACH", "DLL reached 82%", {"dll": 82})
            self.assertTrue(mem.update_outcome(ts, "agent", "POSITIVE"))
            self.assertEqual(mem.get_recent("agent", 1)[0]["outcome"], "POSITIVE")
            self.assertIn("1 events", mem.summarize_recent("agent", 24))

    def test_procedural_rules_load(self) -> None:
        rules = ProceduralMemory()
        text = rules.get_rules("market_risk_agent", 4)
        self.assertIn("DLL", text)
        self.assertGreater(rules.get_word_count(text), 0)


if __name__ == "__main__":
    unittest.main()
