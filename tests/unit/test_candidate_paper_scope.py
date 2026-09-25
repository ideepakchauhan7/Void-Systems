"""MFT-137: the per-candidate paper scope comes from the PIT universe, holds only
NSE_EQ keys, and reports names it cannot resolve instead of dropping them."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from agents.research.candidate_paper_scope import build_scope
from data.research.liquid_universe import UniverseParams, save_panel, select_universe
from data.research.momentum_study import pit_notional_panel

NAME = "test_cand"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CandidatePaperScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        pit = self.tmp / "pit"
        pit.mkdir()
        # 30 entities; AAA split (two ISINs), ZZZ has no live listing.
        entities = [{"entity_id": f"S{i:02d}:INE{i:03d}X01010", "symbol": f"S{i:02d}",
                     "isins": [f"INE{i:03d}X01010"]} for i in range(28)]
        entities.append({"entity_id": "AAA:INE900A01010", "symbol": "AAA",
                         "isins": ["INE900A01010", "INE900A01028"]})
        entities.append({"entity_id": "ZZZ:INE999Z01010", "symbol": "ZZZ", "isins": ["INE999Z01010"]})
        (pit / "entities.jsonl").write_text("\n".join(json.dumps(e) for e in entities) + "\n")
        ids = [e["entity_id"] for e in entities]
        dates = pd.bdate_range("2025-01-01", "2025-09-10")
        rng = np.random.default_rng(0)
        save_panel(pd.DataFrame(rng.uniform(1e6, 1e8, (len(dates), len(ids))), index=dates, columns=ids),
                   pit / "turnover.npz")
        save_panel(pd.DataFrame(100.0, index=dates, columns=ids), pit / "adjusted_close.npz")

        master = [{"segment": "NSE_EQ", "isin": f"INE{i:03d}X01010"} for i in range(28)]
        master += [{"segment": "NSE_EQ", "isin": "INE900A01028"},       # AAA's post-split ISIN only
                   {"segment": "NSE_FO", "isin": "INE999Z01010"}]       # F&O row must not resolve ZZZ
        (self.tmp / "master.json").write_text(json.dumps({"instruments": master}))

        evidence = self.tmp / "evidence.json"
        evidence.write_text(json.dumps({"study": {"last_session": "2025-09-05", "universe_fingerprint": "x"}}))
        protocol = self.tmp / "protocol.json"
        protocol.write_text("{}")
        (self.tmp / "quality.json").write_text(json.dumps({
            "global_platform_quality_remains_binding": True,
            "protocol_path": str(protocol), "protocol_sha256": _sha(protocol),
            "approval": {"date": "2025-09-06"},
            "candidates": {NAME: {"evidence_path": str(evidence), "evidence_sha256": _sha(evidence),
                                  "classification": "RESEARCH_CLEAN", "alpha_allowed": True}},
        }))
        self.pit = pit

    def build(self):
        return build_scope(NAME, pit_root=self.pit, master_path=self.tmp / "master.json",
                           quality_path=self.tmp / "quality.json")

    def test_scope_is_the_pit_universe_at_last_completed_rebalance(self) -> None:
        scope = self.build()
        # 2025-09-05 is mid-month: the last completed rebalance is August's.
        self.assertEqual(scope["membership_date"], "2025-08-29")
        mask = select_universe(pit_notional_panel(self.pit), UniverseParams())
        expected = sorted(mask.columns[mask.loc["2025-08-29"].to_numpy()])
        got = sorted([m["pit_column"] for m in scope["members"]] + [u["pit_column"] for u in scope["unresolved"]])
        self.assertEqual(got, expected)
        self.assertEqual(scope["member_count"], 30)

    def test_only_nse_eq_keys_and_unresolved_reported(self) -> None:
        scope = self.build()
        self.assertTrue(scope["instrument_keys"])
        self.assertTrue(all(k.startswith("NSE_EQ|") for k in scope["instrument_keys"]))
        self.assertEqual(scope["by_segment"], {"NSE_EQ": scope["instrument_count"]})
        self.assertIn("NSE_EQ|INE900A01028", scope["instrument_keys"])  # newest ISIN after the split
        self.assertEqual(scope["unresolved_count"], 1)
        self.assertEqual(scope["unresolved"][0]["symbol"], "ZZZ")
        self.assertEqual(scope["instrument_count"] + scope["unresolved_count"], scope["member_count"])

    def test_data_quality_comes_from_verified_candidate_assessment(self) -> None:
        self.assertTrue(self.build()["policy"]["data_quality_activation_allowed"])
        (self.tmp / "evidence.json").write_text("{\"study\": {\"last_session\": \"2025-09-05\"}}")
        self.assertFalse(self.build()["policy"]["data_quality_activation_allowed"])


if __name__ == "__main__":
    unittest.main()
