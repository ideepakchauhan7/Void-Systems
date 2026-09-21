from __future__ import annotations

import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.config_manager import ConfigManager
from agents.shared.utils import token_from_env, write_json


class HistoricalDataAgent(AgentBase):
    def __init__(self) -> None:
        super().__init__("historical_data_agent", 24 * 60 * 60, market_hours_only=False)
        self.config = ConfigManager()

    async def run_once(self) -> None:
        cfg = self.config.read()
        watchlist = cfg.get("instrument_keys") or [cfg.get("symbol", "")]
        watchlist = [s for s in watchlist if s]
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "historical_data_test_mode", watchlist_count=len(watchlist))
            return
        out_dir = Path("void-systems/research/data/market_data")
        out_dir.mkdir(parents=True, exist_ok=True)
        stats = {}
        missing = []
        for symbol in watchlist:
            candles = await self._fetch_candles(symbol)
            if not candles:
                missing.append(symbol)
                continue
            path = out_dir / f"{symbol.replace('|', '_')}_daily.json"
            write_json(path, {"ts_ns": time.time_ns(), "instrument": symbol, "candles": candles})
            closes = [float(c.get("close", 0)) for c in candles if isinstance(c, dict) and c.get("close")]
            vols = [float(c.get("volume", 0)) for c in candles if isinstance(c, dict)]
            stats[symbol] = {
                "rolling_20d_vol": self._realized_vol(closes[-20:]),
                "average_daily_volume": sum(vols[-20:]) / max(1, len(vols[-20:])),
                "high_52w": max(closes) if closes else 0,
                "low_52w": min(closes) if closes else 0,
            }
        write_json("void-systems/research/data/market_data/stats.json", {"ts_ns": time.time_ns(), "stats": stats, "missing": missing})
        if missing:
            await self.alert(f"Historical data missing for {len(missing)} instruments", "WARNING")
        self.log("INFO", "historical_data", instruments=len(watchlist), missing=missing)

    async def _fetch_candles(self, symbol: str) -> list[dict]:
        token = token_from_env()
        if not token:
            return []
        try:
            base = os.getenv("UPSTOX_ACCOUNT_BASE_URL", "https://api.upstox.com").rstrip("/")
            encoded = quote(symbol, safe="")
            end = date.today()
            start = end - timedelta(days=90)
            url = f"{base}/v2/historical-candle/{encoded}/day/{end.isoformat()}/{start.isoformat()}"
            try:
                import httpx
            except Exception:
                return self._fetch_candles_urllib(url, token)
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                        "User-Agent": "curl/8.0",
                    },
                )
                if response.status_code >= 400:
                    return []
                data = response.json()
                return self._normalize_candles(data)
        except Exception as exc:
            self.log("ERROR", "historical_data_fetch_failed", instrument=symbol, error=str(exc))
            return []

    def _fetch_candles_urllib(self, url: str, token: str) -> list[dict]:
        try:
            import json
            from urllib.request import Request, urlopen
            request = Request(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "User-Agent": "curl/8.0",
                },
            )
            with urlopen(request, timeout=15.0) as response:
                if getattr(response, "status", 200) >= 400:
                    return []
                data = json.loads(response.read().decode("utf-8"))
                return self._normalize_candles(data)
        except Exception as exc:
            self.log("ERROR", "historical_data_urllib_failed", error=str(exc))
            return []

    def _normalize_candles(self, data: dict) -> list[dict]:
        raw = data.get("data", {}).get("candles", []) if isinstance(data, dict) else []
        candles = []
        for c in raw:
            if not isinstance(c, list) or len(c) < 5:
                continue
            candles.append({
                "ts": c[0],
                "open": c[1],
                "high": c[2],
                "low": c[3],
                "close": c[4],
                "volume": c[5] if len(c) > 5 else 0,
            })
        return candles

    @staticmethod
    def _realized_vol(closes: list[float]) -> float:
        if len(closes) < 2:
            return 0.0
        returns = [(closes[i] / closes[i - 1] - 1.0) for i in range(1, len(closes)) if closes[i - 1] > 0]
        if not returns:
            return 0.0
        mean = sum(returns) / len(returns)
        return (sum((r - mean) ** 2 for r in returns) / len(returns)) ** 0.5


if __name__ == "__main__":
    run_agent_cli(HistoricalDataAgent())
