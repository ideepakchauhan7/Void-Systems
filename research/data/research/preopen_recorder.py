#!/usr/bin/env python3
"""Pre-open auction recorder: NSE liquid-500 equities, 08:58 -> 09:14 IST, Upstox Market Data Feed V3.

WHY. The A1 morning designs (exploration approved by the Head of Trading, 2026-10-10) need what the
NSE pre-open call auction shows before the open: the indicative price and the buy/sell imbalance
of each stock between 09:00 and 09:08. NSE sells no affordable history of it, so it is recorded
from now on. Read-only market data: one WebSocket and the local bhavcopy archive; no order,
portfolio or account endpoint. The token comes from `collectors._token` and is never written.

WHAT. Each weekday, the ~500 most liquid NSE EQ names (median turnover over the last 126 bhavcopy
sessions, printed on >= 80% of them, the `liquid_universe` rule), subscribed in `full` mode
(LTP, 5-level depth, total buy/sell quantity). Stops at 09:14:00, before the option recorder
(MFT-223) opens its own connection at 09:14:30, so the two never hold connections at once.

WHERE. Raw frames, exactly as the option recorder writes them (same FrameWriter, same format):
  research/data/lake/preopen_feed/raw/date=D/frames_HHMMSS.bin.zst
  research/data/lake/preopen_feed/raw/date=D/keys.json        the subscribed keys and symbols
  runtime/preopen_recorder/D.log
`decode --date D` turns a day into preopen_feed/decoded/D.parquet (one row per key per message).

    .venv/bin/python research/data/research/preopen_recorder.py plan
    .venv/bin/python research/data/research/preopen_recorder.py record [--until 09:14:00]
    .venv/bin/python research/data/research/preopen_recorder.py decode --date 2026-10-12
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import uuid
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAV, parse, raw_path, stored_days  # noqa: E402
from data.research.collectors import IST  # noqa: E402
from data.research.quote_recorder import (MAX_RECONNECTS, STALL_SECONDS, USER_AGENT, FrameWriter,  # noqa: E402
                                          _at, authorize, decode, read_frames)

ROOT = Path("research/data/lake/preopen_feed")
RUNTIME = Path("runtime/preopen_recorder")
START, STOP = "08:58:00", "09:14:00"
LOOKBACK, MIN_PRINTED, SIZE = 126, 0.80, 500


def liquid_keys(lookback: int = LOOKBACK, size: int = SIZE) -> list[tuple[str, str]]:
    """(instrument key, symbol) for the most liquid EQ names over the last `lookback` bhavcopy days."""
    days = stored_days(BHAV)[-lookback:]
    turnover: dict[str, list[float]] = defaultdict(list)
    symbol: dict[str, str] = {}
    for day in days:
        for row in parse(raw_path(BHAV, day).read_bytes(), day, ("EQ",)):
            if row["isin"].startswith("INE") and row["turnover"] > 0:
                turnover[row["isin"]].append(row["turnover"])
                symbol[row["isin"]] = row["symbol"]
    eligible = {i: statistics.median(t) for i, t in turnover.items() if len(t) >= MIN_PRINTED * len(days)}
    top = sorted(eligible, key=eligible.get, reverse=True)[:size]
    return [(f"NSE_EQ|{i}", symbol[i]) for i in top]


class PreopenRecorder:
    def __init__(self, day: date, keys: list[tuple[str, str]]):
        self.day, self.keys = day, keys
        self.day_dir = ROOT / "raw" / f"date={day}"
        self.writer = FrameWriter(self.day_dir)
        self.frames = self.reconnects = 0
        RUNTIME.mkdir(parents=True, exist_ok=True)
        self.day_dir.mkdir(parents=True, exist_ok=True)
        (self.day_dir / "keys.json").write_text(json.dumps([{"key": k, "symbol": s} for k, s in keys], indent=1))

    def log(self, event: str, detail: str = "") -> None:
        line = f"{datetime.now(IST).isoformat(timespec='seconds')} {event} {detail}".rstrip()
        print(line, flush=True)
        with (RUNTIME / f"{self.day}.log").open("a") as handle:
            handle.write(line + "\n")

    def run(self, token_source, stop_at: datetime) -> int:
        import websocket
        reason, streak = "stop_time", 0
        while datetime.now(IST) < stop_at:
            try:
                ws = websocket.create_connection(authorize(token_source()), timeout=30, enable_multithread=False,
                                                 header=[f"User-Agent: {USER_AGENT}"])
                self.log("connect", f"attempt {self.reconnects}, {len(self.keys)} keys")
                keys = [k for k, _ in self.keys]
                for start in range(0, len(keys), 200):
                    ws.send(json.dumps({"guid": uuid.uuid4().hex, "method": "sub",
                                        "data": {"mode": "full", "instrumentKeys": keys[start:start + 200]}}).encode(),
                            opcode=websocket.ABNF.OPCODE_BINARY)
                last_frame = time.monotonic()
                while datetime.now(IST) < stop_at:
                    try:
                        opcode, data = ws.recv_data()
                    except websocket.WebSocketTimeoutException:
                        opcode, data = None, b""
                    if opcode in (websocket.ABNF.OPCODE_BINARY, websocket.ABNF.OPCODE_TEXT):
                        self.writer.write(time.time_ns(), 0 if opcode == websocket.ABNF.OPCODE_BINARY else 1, data)
                        self.frames += 1
                        last_frame, streak = time.monotonic(), 0
                    elif opcode == websocket.ABNF.OPCODE_CLOSE:
                        raise ConnectionError("server closed the feed")
                    # Before 09:00 the feed can be quiet, so a stall only counts once the auction is open.
                    if datetime.now(IST) >= _at(self.day, "09:00:30") and time.monotonic() - last_frame > STALL_SECONDS:
                        raise ConnectionError(f"no frames for {STALL_SECONDS}s")
                ws.close()
                break
            except urllib.error.HTTPError as error:
                if error.code in (401, 403):
                    # The token is refreshed by hand each morning (MFT-067), often after 08:58. Until the
                    # auction's order window closes, re-read it every 30 s instead of giving up.
                    if datetime.now(IST) < _at(self.day, "09:07:00"):
                        self.log("auth_wait", f"HTTP {error.code}; re-reading the token in 30 s")
                        time.sleep(30)
                        continue
                    reason = f"auth_refused:{error.code}"
                    self.log("auth_refused", f"HTTP {error.code}")
                    break
                self.reconnects += 1
                streak += 1
                self.log("disconnect", f"HTTPError {error.code}")
            except Exception as error:  # noqa: BLE001 -- any feed failure is a reconnect
                self.reconnects += 1
                streak += 1
                message = f"{type(error).__name__}: {str(error)[:200]}"
                self.log("disconnect", message)
                if "limit" in message.lower():
                    reason = "connection_limit"
                    break
            if streak > MAX_RECONNECTS:
                reason = "too_many_reconnects"
                break
            time.sleep(min(30, 2 ** min(streak, 5)))
        self.writer.close()
        if reason == "stop_time" and self.frames == 0:
            reason = "no_frames"
        self.log("stop", f"{reason}, {self.frames} frames, {self.reconnects} reconnects")
        return 0 if reason == "stop_time" else 1


def cmd_plan(_args) -> int:
    keys = liquid_keys()
    assert len(keys) == SIZE and len({k for k, _ in keys}) == SIZE, "universe must be 500 distinct keys"
    assert all(k.startswith("NSE_EQ|INE") for k, _ in keys)
    print(f"{len(keys)} keys from the last {LOOKBACK} bhavcopy sessions (ending {stored_days(BHAV)[-1]}); "
          f"top 5: {', '.join(s for _, s in keys[:5])}; last: {keys[-1][1]}")
    return 0


def cmd_record(args) -> int:
    from data.research.collectors import _token
    day = datetime.now(IST).date()
    if day.weekday() >= 5:
        print("not a weekday; nothing to record")
        return 0
    recorder = PreopenRecorder(day, liquid_keys())
    start = _at(day, START)
    if datetime.now(IST) < start:
        time.sleep((start - datetime.now(IST)).total_seconds())
    return recorder.run(_token, _at(day, args.until))


def cmd_decode(args) -> int:
    import pandas as pd
    day_dir = ROOT / "raw" / f"date={args.date}"
    symbols = {r["key"]: r["symbol"] for r in json.loads((day_dir / "keys.json").read_text())}
    rows = []
    for path in sorted(day_dir.glob("frames_*.bin.zst")):
        for recv_ns, kind, _, payload in read_frames(path):
            if kind != 0:
                continue
            _, _, ticks, segments = decode(payload, recv_ns, {}, (path.name, 0))
            for t in ticks:   # quote_recorder TICK row layout
                rows.append({"recv": t[0], "exch": t[1], "key": t[2], "symbol": symbols.get(t[2], ""),
                             "ltp": t[9], "ltt": t[10], "ltq": t[11], "prev_close": t[12], "volume": t[14],
                             "tbq": t[16], "tsq": t[17], "bid_px": t[18], "bid_qty": t[19], "ask_px": t[20],
                             "ask_qty": t[21], "segment_status": segments.get("NSE_EQ", "")})
    out = ROOT / "decoded" / f"{args.date}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_parquet(out)
    by_min = frame.assign(minute=pd.to_datetime(frame["recv"]).dt.strftime("%H:%M")).groupby("minute")
    print(f"{len(frame)} rows, {frame['key'].nunique()} keys -> {out}")
    print(by_min.agg(rows=("key", "size"), keys=("key", "nunique"), status=("segment_status", "last")).to_string())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan")
    rec = sub.add_parser("record")
    rec.add_argument("--until", default=STOP)
    dec = sub.add_parser("decode")
    dec.add_argument("--date", required=True)
    args = parser.parse_args(argv)
    return {"plan": cmd_plan, "record": cmd_record, "decode": cmd_decode}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
