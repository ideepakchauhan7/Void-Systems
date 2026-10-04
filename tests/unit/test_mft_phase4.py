from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from mft_cli.cli import main
from mft_cli.services import SystemService


class FixtureNetwork:
    def __init__(self, mode: str = "paper") -> None:
        self.mode = mode
        self.locked = False
        self.urls: list[str] = []

    def get(self, url: str, headers: dict | None = None):
        self.urls.append(url)
        endpoint = url.rsplit("/", 1)[-1]
        snapshots = {
            "health": {"ok": True, "mode": self.mode, "paper_trade": self.mode == "paper",
                       "strategy": {"active": "observe_only"}, "messages": 12},
            "risk_metrics": {"risk_locked": self.locked, "overnight_position_guard": False,
                             "portfolio": {"locked": False, "reason": "private reason"},
                             "daily_loss_limit_paise": 100000, "rejects": 0},
            "orders": {"count": 1, "orders": [{"id": 7, "symbol": "ABC", "side": "BUY", "status": "OPEN",
                                               "qty": 10, "exchange_order_id": "do-not-show",
                                               "tag": "secret-payload", "price": 100}]},
            "positions": {"count": 1, "positions": {"ABC": {"qty": 10, "value_paise": 10000,
                                                              "product": "INTRADAY", "account_number": "do-not-show"}}},
            "pnl": {"gross_exposure_paise": 10000, "account_number": "do-not-show"},
        }
        return 200, snapshots[endpoint]


class Phase4Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "config.yaml").write_text(json.dumps({"mode": "paper", "paper_trade": True,
            "max_order_value": 1000, "portfolio_max_drawdown_pct": 25}), encoding="utf-8")
        self.network = FixtureNetwork()
        self.service = SystemService(network=self.network, environ={})

    def tearDown(self) -> None:
        self.temp.cleanup()

    def call(self, *args: str) -> tuple[int, dict]:
        out = io.StringIO()
        code = main([*args, "--output", "json"], service=self.service, root=self.root,
                    run_root=self.root / "runs", stdout=out, stderr=io.StringIO())
        return code, json.loads(out.getvalue())

    def test_paper_and_live_status_require_observed_matching_mode(self) -> None:
        code, row = self.call("paper", "status")
        self.assertEqual(code, 0)
        self.assertEqual(row["data"]["observed_mode"], "paper")
        code, row = self.call("live", "status")
        self.assertEqual(code, 4)
        self.assertEqual(row["status"], "UNAVAILABLE")
        self.assertEqual(len(self.network.urls), 1)

    def test_orders_positions_and_risk_expose_only_safe_fields(self) -> None:
        for command in (("orders", "list"), ("orders", "status", "--id", "7"),
                        ("positions", "list"), ("positions", "exposure"),
                        ("risk", "check"), ("risk", "breaches")):
            code, row = self.call(*command)
            self.assertEqual(code, 0, command)
            self.assertEqual(row["status"], "PASS")
            self.assertNotIn("do-not-show", json.dumps(row))
            self.assertNotIn("secret-payload", json.dumps(row))
            self.assertNotIn("private reason", json.dumps(row))
        self.assertEqual(self.call("risk", "limits")[1]["data"]["limits"]["max_order_value"], 1000)

    def test_mode_mismatch_prevents_snapshot_reads(self) -> None:
        self.network.mode = "live"
        code, row = self.call("orders", "list")
        self.assertEqual(code, 4)
        self.assertEqual(row["status"], "UNAVAILABLE")
        self.assertEqual(len(self.network.urls), 1)

    def test_risk_lock_is_blocked_and_route_status_is_descriptive(self) -> None:
        self.network.locked = True
        code, row = self.call("risk", "check")
        self.assertEqual(code, 3)
        self.assertEqual(row["checks"]["locks"]["status"], "BLOCKED")
        code, row = self.call("execution", "routes", "status")
        self.assertEqual(code, 0)
        self.assertEqual(row["data"]["route_health"], "not_exposed_by_engine")

    def test_promotion_request_is_run_local_and_blocked(self) -> None:
        code, row = self.call("promotions", "request", "--strategy", "a2mom_12m1_quintile_longonly")
        self.assertEqual(code, 3)
        self.assertEqual(row["data"]["promotion"], "NOT_APPROVED")
        self.assertEqual(row["checks"]["engine_alpha"]["status"], "BLOCKED")
        self.assertTrue(Path(row["artifacts"][0]).is_file())
        self.assertEqual(self.network.urls, [])
        code, row = self.call("promotions", "review", "--strategy", "../bad")
        self.assertEqual(code, 3)

    def test_controls_never_touch_engine(self) -> None:
        for command in (("paper", "deploy"), ("live", "flatten"),
                        ("orders", "cancel"), ("promotions", "approve")):
            code, row = self.call(*command)
            self.assertEqual(code, 4)
            self.assertFalse(row["data"]["action_taken"])
        self.assertEqual(self.network.urls, [])


if __name__ == "__main__":
    unittest.main()
