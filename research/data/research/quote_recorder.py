#!/usr/bin/env python3
"""MFT-223 -- option order-book recorder: Upstox Market Data Feed V3 -> raw frames + ClickHouse.

WHY. Every option study on this desk was judged at an ASSUMED spread (102.7 bps
of premium a side, a Corwin-Schultz estimate that log 42 itself calls biased
upward). This records the real order book so spreads and depth are measured.

WHAT (design approved by the Head of Trading, 2026-10-05; MFT-223):
  * contracts, chosen at the start of each session from a fresh Upstox
    instrument master and the previous session's NSE F&O bhavcopy:
      NIFTY current weekly ATM+-5, NIFTY monthly ATM+-5, BANKNIFTY monthly ATM+-5,
      the 30 stocks with the most option turnover at current-month ATM+-2,
      and the underlyings (NIFTY, BANKNIFTY, the 30 stocks, index futures);
  * `full_d30` (30 levels, Upstox Plus, at most 50 keys) on NIFTY weekly +-5,
    NIFTY monthly +-3 and BANKNIFTY monthly +-3; `full` (5 levels) on the rest;
  * a strike set is widened (never narrowed) when spot moves more than
    RECENTER_STRIKES strikes from its opening ATM.

WHERE. Raw frames are the permanent truth; ClickHouse is a serving layer that
`replay` rebuilds from them:
  <root>/raw/date=D/frames_HHMM.bin.zst    every WebSocket message, as received
  <root>/raw/date=D/subscriptions.jsonl    every key subscribed that day, and why
  ClickHouse void_md.{book_ticks, book_corrections, book_clean, subscriptions, recorder_runs}
  runtime/quote_recorder/status.json + D.log
<root> is VOID_OPTION_FEED_ROOT, default research/data/lake/option_feed (gitignored).
Frame record: int64 receive time (ns, UTC epoch), uint8 kind (0 binary, 1 text),
uint32 length, payload -- little-endian, zstd-compressed stream.

SAFETY. Read-only market data: one WebSocket and two public files. No order,
portfolio or account endpoint exists in this module. The token comes from
`collectors._token` (env or the encrypted vault) and is never written. The engine
is untouched (two-plane rule); agents read ClickHouse, never the engine.

    .venv/bin/python research/data/research/quote_recorder.py demo
    .venv/bin/python research/data/research/quote_recorder.py plan
    .venv/bin/python research/data/research/quote_recorder.py record
    .venv/bin/python research/data/research/quote_recorder.py status [--date D]
    .venv/bin/python research/data/research/quote_recorder.py replay --date D
    .venv/bin/python research/data/research/quote_recorder.py correct --key K --from T1 --to T2 --reason R
    .venv/bin/python research/data/research/quote_recorder.py spreads --from D1 --to D2 [--lots 1 5 13]
    .venv/bin/python research/data/research/quote_recorder.py sql "SELECT ..."
    .venv/bin/python research/data/research/quote_recorder.py watch [--key K] [--depth 30]
Add --tsv to plan/status/spreads/sql for script-friendly output.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import pyarrow as pa

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research import upstox_feed_v3_pb2 as pb  # noqa: E402
from data.research.book_math import fill_cost_bps  # noqa: E402,F401  (shared with the desk terminal)
from data.research.collectors import IST  # noqa: E402

DATA_ROOT = Path(os.environ.get("VOID_OPTION_FEED_ROOT", "research/data/lake/option_feed"))
RUNTIME = Path("runtime/quote_recorder")
MASTER_ROOT = Path("research/data/lake/reference/instruments")
FO_ROOT = Path("research/data/lake/reference/fo_bhavcopy")
MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
AUTHORIZE_URL = "https://api.upstox.com/v3/feed/market-data-feed/authorize"
# Upstox's Cloudflare edge refuses urllib's default agent (error 1010); same agent as collectors.py.
USER_AGENT = "Mozilla/5.0 VOID SYSTEMS-Research/1.0"

STALL_SECONDS = 30                     # no frame for this long while connected = reconnect
START, STOP = "09:14:30", "15:40:30"        # NFO trades to 15:40 since 2026-08-03
INDEXES = {"NIFTY": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank"}
INDEX_WIDTH, D30_WIDTH, STOCK_WIDTH, TOP_STOCKS = 5, 3, 2, 30
D30_LIMIT = 50                              # Upstox Plus: 50 keys in full_d30
RECENTER_STRIKES = 2
DEPTH_FOLLOW_SECONDS = 900      # a 30-level window moves at most once per 15 min per chain
MIN_FREE_BYTES = 5 * 1024**3
MAX_RECONNECTS = 20
OPEN_STATUSES = {"NORMAL_OPEN", "PRE_OPEN_START", "PRE_OPEN_END", "CLOSING_START"}
ROTATE_SECONDS = 300
FRAME_HEADER = struct.Struct("<qBI")

CH_DB = os.environ.get("VOID_MD_DB", "void_md")   # tests use a throwaway database
TICK_COLUMNS = ["recv_ts", "exch_ts", "instrument_key", "underlying", "expiry", "strike", "option_type",
                "lot_size", "mode", "ltp", "ltt", "ltq", "close_price", "atp", "volume", "oi",
                "total_buy_qty", "total_sell_qty", "bid_px", "bid_qty", "ask_px", "ask_qty",
                "iv", "delta", "gamma", "theta", "vega", "frame_file", "frame_offset"]
def schema() -> list[str]:
    """DDL for CH_DB, built at call time so tests can point CH_DB at a throwaway database."""
    return [
    f"CREATE DATABASE IF NOT EXISTS {CH_DB}",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.book_ticks (
        recv_ts DateTime64(9, 'Asia/Kolkata'), exch_ts DateTime64(3, 'Asia/Kolkata'),
        instrument_key LowCardinality(String), underlying LowCardinality(String),
        expiry Nullable(Date), strike Nullable(Float64), option_type LowCardinality(String),
        lot_size UInt32, mode LowCardinality(String),
        ltp Float64, ltt DateTime64(3, 'Asia/Kolkata'), ltq UInt64, close_price Float64, atp Float64,
        volume UInt64, oi Float64, total_buy_qty Float64, total_sell_qty Float64,
        bid_px Array(Float64), bid_qty Array(UInt64), ask_px Array(Float64), ask_qty Array(UInt64),
        iv Float64, delta Float64, gamma Float64, theta Float64, vega Float64,
        frame_file LowCardinality(String), frame_offset UInt64
    ) ENGINE = MergeTree PARTITION BY toYYYYMM(exch_ts) ORDER BY (instrument_key, exch_ts, recv_ts)""",
    # Corrections never edit a tick: an `exclude` range hides ticks from book_clean.
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.book_corrections (
        correction_id UUID, instrument_key LowCardinality(String),
        ts_from DateTime64(3, 'Asia/Kolkata'), ts_to DateTime64(3, 'Asia/Kolkata'),
        action Enum8('exclude' = 1), reason String, corrected_by String,
        corrected_at DateTime('Asia/Kolkata') DEFAULT now()
    ) ENGINE = MergeTree ORDER BY (instrument_key, ts_from)""",
    f"""CREATE OR REPLACE VIEW {CH_DB}.book_clean AS
        SELECT t.* FROM {CH_DB}.book_ticks AS t
        LEFT JOIN (SELECT instrument_key, groupArray((ts_from, ts_to)) AS ranges
                   FROM {CH_DB}.book_corrections WHERE action = 'exclude' GROUP BY instrument_key) AS c
        ON t.instrument_key = c.instrument_key
        WHERE NOT arrayExists(r -> t.exch_ts BETWEEN r.1 AND r.2, c.ranges)""",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.subscriptions (
        day Date, instrument_key LowCardinality(String), underlying LowCardinality(String),
        set_name LowCardinality(String), expiry Nullable(Date), strike Nullable(Float64),
        option_type LowCardinality(String), lot_size UInt32, mode LowCardinality(String),
        atm_offset Nullable(Int16), reason LowCardinality(String),
        added_at DateTime64(3, 'Asia/Kolkata'), master_sha256 String, strike_step Nullable(Float64)
    ) ENGINE = ReplacingMergeTree ORDER BY (day, instrument_key)""",
    f"ALTER TABLE {CH_DB}.subscriptions ADD COLUMN IF NOT EXISTS strike_step Nullable(Float64)",
    # Moneyness is LIVE, never the subscription-time label: each option tick is
    # matched to its underlying's last print at or before it (ASOF), so a strike
    # that was ATM at 09:15 reads ITM or OTM once spot moves.
    #   otm_steps   (K - S)/step for a call, (S - K)/step for a put: < 0 ITM, 0 ATM, > 0 OTM
    #   delta_bucket  from Upstox's own delta, comparable across underlyings and expiries
    f"""CREATE OR REPLACE VIEW {CH_DB}.book_moneyness AS
        SELECT {", ".join(f"o.{c} AS {c}" for c in TICK_COLUMNS)}, u.spot AS spot, dateDiff('millisecond', u.spot_ts, o.exch_ts) AS spot_age_ms,
               s.strike_step AS strike_step, s.set_name AS set_name,
               if(o.option_type = 'CE', o.strike - u.spot, u.spot - o.strike) / s.strike_step AS otm_steps,
               toInt32(round(otm_steps)) AS otm_step_bucket,
               log(o.strike / u.spot) AS log_moneyness,
               if(o.option_type = 'CE', u.spot > o.strike, o.strike > u.spot) AS itm,
               abs(o.delta) AS abs_delta,
               multiIf(abs_delta >= 0.85, '1_ITM_0.90', abs_delta >= 0.65, '2_ITM_0.75',
                       abs_delta >= 0.375, '3_ATM_0.50', abs_delta >= 0.175, '4_OTM_0.25',
                       abs_delta >= 0.05, '5_OTM_0.10', '6_WING') AS delta_bucket,
               dateDiff('minute', o.exch_ts, toDateTime(o.expiry, 'Asia/Kolkata') + INTERVAL 930 MINUTE) / 1440.0
                   AS days_to_expiry
        FROM (SELECT * FROM {CH_DB}.book_clean WHERE option_type IN ('CE', 'PE')) AS o
        ASOF LEFT JOIN (SELECT underlying, exch_ts AS spot_ts, ltp AS spot FROM {CH_DB}.book_clean
                        WHERE option_type IN ('INDEX', 'EQ') AND ltp > 0) AS u
          ON o.underlying = u.underlying AND o.exch_ts >= u.spot_ts
        LEFT JOIN (SELECT day, instrument_key, argMax(strike_step, added_at) AS strike_step,
                          argMax(set_name, added_at) AS set_name
                   FROM {CH_DB}.subscriptions GROUP BY day, instrument_key) AS s
          ON s.day = toDate(o.exch_ts) AND s.instrument_key = o.instrument_key""",
    # One row per day x set x call/put x delta bucket, written once after the close
    # (`summarize`), so the terminal can show cross-day distributions with a tiny
    # read instead of scanning weeks of ticks under its 2-second query limit.
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.spread_daily (
        day Date, set_name LowCardinality(String), option_type LowCardinality(String),
        moneyness LowCardinality(String), minutes UInt32,
        half_spread Array(Float64), buy_1_lots Array(Float64), buy_5_lots Array(Float64),
        buy_13_lots Array(Float64), summarized_at DateTime('Asia/Kolkata') DEFAULT now()
    ) ENGINE = ReplacingMergeTree(summarized_at) ORDER BY (day, set_name, option_type, moneyness)""",
    f"""CREATE TABLE IF NOT EXISTS {CH_DB}.recorder_runs (
        day Date, at DateTime64(3, 'Asia/Kolkata'), event LowCardinality(String), detail String
    ) ENGINE = MergeTree ORDER BY (day, at)""",
    ]


# ---------------------------------------------------------------- universe

@dataclass(frozen=True)
class Contract:
    key: str
    underlying: str            # NIFTY, BANKNIFTY, or the stock symbol
    set_name: str              # nifty_weekly, nifty_monthly, banknifty_monthly, stock, underlying
    option_type: str           # CE, PE, FUT, INDEX, EQ
    lot_size: int
    mode: str                  # full_d30 or full
    expiry: str | None = None
    strike: float | None = None
    atm_offset: int | None = None       # steps from the OPENING ATM only; moneyness is live, see book_moneyness
    underlying_key: str | None = None
    strike_step: float | None = None    # the chain's strike interval at this strike


def load_master(day: date, root: Path = MASTER_ROOT) -> tuple[list[dict[str, Any]], str]:
    """The day's instrument master (downloaded once per day), and its sha256."""
    path = root / f"date={day}" / "NSE.json.gz"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(MASTER_URL, headers={"User-Agent": USER_AGENT}),
                                    timeout=60) as response:
            payload = response.read()
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(payload)
        tmp.replace(path)
    payload = path.read_bytes()
    return json.loads(gzip.decompress(payload)), hashlib.sha256(payload).hexdigest()


def previous_bhavcopy(day: date, root: Path = FO_ROOT) -> tuple[date, list[dict[str, str]]]:
    """The last NSE F&O bhavcopy before `day` (UDiFF), fetched into the lake if missing."""
    from data.research.bhavcopy_backfill import fetch
    from data.research.fo_bhavcopy_backfill import raw_path, url_for

    for back in range(1, 11):
        session = day - timedelta(days=back)
        if session.weekday() >= 5:
            continue
        path = raw_path(root, session)
        if not path.exists():
            payload = fetch(url_for(session))
            if payload is None:
                continue                       # not a session
            path.parent.mkdir(parents=True, exist_ok=True)
            path.with_suffix(".zip.tmp").write_bytes(payload)
            path.with_suffix(".zip.tmp").replace(path)
        with zipfile.ZipFile(path) as archive:
            text = archive.read(archive.namelist()[0]).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        if rows and "TradDt" in rows[0]:
            return session, rows
    raise RuntimeError(f"no UDiFF F&O bhavcopy in the 10 days before {day}")


def _expiry(row: dict[str, Any]) -> str:
    return datetime.fromtimestamp(row["expiry"] / 1000, IST).date().isoformat()


def _step(strikes: list[float], strike: float) -> float | None:
    """The strike interval at `strike`: the gap to its nearest neighbour in the chain."""
    i = strikes.index(strike)
    gaps = [abs(strikes[j] - strike) for j in (i - 1, i + 1) if 0 <= j < len(strikes)]
    return min(gaps) if gaps else None


def _strike_window(strikes: list[float], spot: float, width: int) -> list[tuple[float, int]]:
    """Strikes within `width` steps of the strike nearest `spot`, with their offset."""
    atm = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
    return [(strikes[i], i - atm) for i in range(max(0, atm - width), min(len(strikes), atm + width + 1))]


def option_chains(master: list[dict[str, Any]], day: date) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Live option rows by (underlying symbol, expiry), built once per session."""
    today = day.isoformat()
    chains: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in master:
        if r.get("segment") == "NSE_FO" and r.get("instrument_type") in ("CE", "PE") and _expiry(r) >= today:
            chains[(r["underlying_symbol"], _expiry(r))].append(r)
    return chains


def select_contracts(master: list[dict[str, Any]], bhav: list[dict[str, str]], day: date) -> list[Contract]:
    """Every key to subscribe at the open. Deterministic given the two inputs."""
    today = day.isoformat()
    by_chain = option_chains(master, day)
    close = {}
    for r in bhav:
        if r.get("FinInstrmTp") in ("IDO", "STO") and r.get("UndrlygPric"):
            close[r["TckrSymb"]] = float(r["UndrlygPric"])

    chosen: dict[str, Contract] = {}

    def add(rows, symbol, set_name, width, d30_width):
        strikes = sorted({float(r["strike_price"]) for r in rows})
        for strike, offset in _strike_window(strikes, close[symbol], width):
            for r in rows:
                if float(r["strike_price"]) == strike:
                    mode = "full_d30" if abs(offset) <= d30_width else "full"
                    old = chosen.get(r["instrument_key"])
                    if old is None or (old.mode == "full" and mode == "full_d30"):
                        chosen[r["instrument_key"]] = Contract(
                            r["instrument_key"], symbol, set_name, r["instrument_type"], int(r["lot_size"]),
                            mode, _expiry(r), strike, offset, r.get("underlying_key"), _step(strikes, strike))

    for symbol in ("NIFTY", "BANKNIFTY"):
        expiries = sorted(e for (s, e) in by_chain if s == symbol)
        monthly = [e for e in expiries if not by_chain[(symbol, e)][0].get("weekly")]
        if symbol == "NIFTY" and expiries:
            add(by_chain[(symbol, expiries[0])], symbol, "nifty_weekly", INDEX_WIDTH, INDEX_WIDTH)
        if monthly:
            add(by_chain[(symbol, monthly[0])], symbol, f"{symbol.lower()}_monthly", INDEX_WIDTH, D30_WIDTH)

    turnover: dict[str, float] = defaultdict(float)
    for r in bhav:
        if r.get("FinInstrmTp") == "STO":
            turnover[r["TckrSymb"]] += float(r.get("TtlTrfVal") or 0.0)
    stocks = [s for s, _ in sorted(turnover.items(), key=lambda kv: -kv[1]) if s in close][:TOP_STOCKS]
    for symbol in stocks:
        expiries = sorted(e for (s, e) in by_chain if s == symbol)
        if expiries:
            add(by_chain[(symbol, expiries[0])], symbol, "stock", STOCK_WIDTH, -1)

    underlyings = {c.underlying_key: c.underlying for c in chosen.values() if c.underlying_key}
    for key, symbol in underlyings.items():
        chosen.setdefault(key, Contract(key, symbol, "underlying", "INDEX" if key.startswith("NSE_INDEX") else "EQ",
                                        1, "full"))
    futures = sorted((r for r in master if r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"
                      and r.get("underlying_symbol") in INDEXES and _expiry(r) >= today), key=_expiry)
    for symbol in INDEXES:
        near = next((r for r in futures if r["underlying_symbol"] == symbol), None)
        if near:
            chosen[near["instrument_key"]] = Contract(near["instrument_key"], symbol, "underlying", "FUT",
                                                      int(near["lot_size"]), "full", _expiry(near))
    d30 = sum(c.mode == "full_d30" for c in chosen.values())
    if d30 > D30_LIMIT:
        raise ValueError(f"{d30} full_d30 keys exceed Upstox Plus's {D30_LIMIT}")
    return sorted(chosen.values(), key=lambda c: (c.set_name, c.underlying, c.expiry or "", c.strike or 0, c.option_type))


def recenter(contracts: list[Contract], chains: dict[tuple[str, str], list[dict[str, Any]]],
             spot: dict[str, float]) -> list[Contract]:
    """New strikes for any chain whose underlying moved past RECENTER_STRIKES from
    its covered window's centre. Only widens: nothing is ever unsubscribed."""
    held = {c.key for c in contracts}
    groups: dict[tuple[str, str, str], list[Contract]] = defaultdict(list)
    for c in contracts:
        if c.option_type in ("CE", "PE"):
            groups[(c.underlying, c.expiry, c.set_name)].append(c)
    added: list[Contract] = []
    for (symbol, expiry, set_name), members in groups.items():
        price = spot.get(symbol)
        rows = chains.get((symbol, expiry), [])
        if price is None or not rows:
            continue
        strikes = sorted({float(r["strike_price"]) for r in rows})
        covered = sorted({c.strike for c in members})
        centre = covered[len(covered) // 2]
        moved = abs(strikes.index(min(strikes, key=lambda s: abs(s - price))) - strikes.index(centre))
        if moved <= RECENTER_STRIKES:
            continue
        width = STOCK_WIDTH if set_name == "stock" else INDEX_WIDTH
        for strike, offset in _strike_window(strikes, price, width):
            for r in rows:
                if float(r["strike_price"]) == strike and r["instrument_key"] not in held:
                    held.add(r["instrument_key"])
                    added.append(Contract(r["instrument_key"], symbol, set_name, r["instrument_type"],
                                          int(r["lot_size"]), "full", expiry, strike, None, r.get("underlying_key"),
                                          _step(strikes, strike)))
    return added


def depth_follow(strikes: list[float], current: set[float], price: float, width: int
                 ) -> tuple[set[float], set[float]] | None:
    """Move a 30-level window to the live ATM: (strikes to drop to 5 levels, strikes
    to raise to 30), or None while spot is within RECENTER_STRIKES of the window's
    centre. The window keeps its size, so the 50-key Plus budget is never exceeded."""
    if not current or not strikes:
        return None
    atm = strikes.index(min(strikes, key=lambda k: abs(k - price)))
    window = sorted(current)
    centre = strikes.index(min(strikes, key=lambda k: abs(k - window[len(window) // 2])))
    if abs(atm - centre) <= RECENTER_STRIKES:
        return None
    new = set(strikes[max(0, atm - width):atm + width + 1])
    return current - new, new - current


# ---------------------------------------------------------------- frames

class FrameWriter:
    """Every message, as received, into zstd files rotated every ROTATE_SECONDS."""

    def __init__(self, day_dir: Path):
        self.day_dir = day_dir
        self.stream = None
        self.name = ""
        self.offset = 0
        self.opened_at = 0.0

    def write(self, recv_ns: int, kind: int, payload: bytes) -> tuple[str, int]:
        if self.stream is None or time.monotonic() - self.opened_at >= ROTATE_SECONDS:
            self.close()
            stamp = datetime.fromtimestamp(recv_ns / 1e9, IST).strftime("%H%M%S")
            self.name = f"frames_{stamp}.bin.zst"
            self.day_dir.mkdir(parents=True, exist_ok=True)
            self.stream = pa.CompressedOutputStream(str(self.day_dir / self.name), "zstd")
            self.offset, self.opened_at = 0, time.monotonic()
        where = (self.name, self.offset)
        record = FRAME_HEADER.pack(recv_ns, kind, len(payload)) + payload
        self.stream.write(record)
        self.offset += len(record)
        return where

    def close(self) -> None:
        if self.stream is not None:
            self.stream.close()
            self.stream = None


def read_frames(path: Path) -> Iterator[tuple[int, int, int, bytes]]:
    """(offset, recv_ns, kind, payload) for every record in one frame file."""
    with pa.CompressedInputStream(pa.OSFile(str(path)), "zstd") as stream:
        data = stream.read()
    offset = 0
    while offset + FRAME_HEADER.size <= len(data):
        recv_ns, kind, length = FRAME_HEADER.unpack_from(data, offset)
        end = offset + FRAME_HEADER.size + length
        if end > len(data):
            break                                # a torn final record (crash mid-write)
        yield offset, recv_ns, kind, data[offset + FRAME_HEADER.size:end]
        offset = end


# ---------------------------------------------------------------- decode

def _ms(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, IST)


def decode(payload: bytes, recv_ns: int, meta: dict[str, Contract], where: tuple[str, int]
           ) -> tuple[str, int, list[list[Any]], dict[str, str]]:
    """(message type, exchange ms, tick rows in TICK_COLUMNS order, segment status)."""
    message = pb.FeedResponse()
    message.ParseFromString(payload)
    kind = pb.Type.Name(message.type)
    segments = {k: pb.MarketStatus.Name(v) for k, v in message.marketInfo.segmentStatus.items()}
    rows: list[list[Any]] = []
    recv = datetime.fromtimestamp(recv_ns / 1e9, IST)
    exch = _ms(message.currentTs) if message.currentTs else recv
    for key, feed in message.feeds.items():
        c = meta.get(key) or Contract(key, "", "unknown", "", 0, "")
        bid_px, bid_qty, ask_px, ask_qty = [], [], [], []
        atp = volume = oi = iv = tbq = tsq = 0.0
        greeks = pb.OptionGreeks()
        if feed.HasField("fullFeed") and feed.fullFeed.HasField("marketFF"):
            m = feed.fullFeed.marketFF
            ltpc = m.ltpc
            for q in m.marketLevel.bidAskQuote:
                bid_px.append(q.bidP); bid_qty.append(q.bidQ); ask_px.append(q.askP); ask_qty.append(q.askQ)
            greeks, atp, volume, oi, iv, tbq, tsq = m.optionGreeks, m.atp, m.vtt, m.oi, m.iv, m.tbq, m.tsq
        elif feed.HasField("fullFeed"):
            ltpc = feed.fullFeed.indexFF.ltpc
        elif feed.HasField("firstLevelWithGreeks"):
            f = feed.firstLevelWithGreeks
            ltpc, greeks, volume, oi, iv = f.ltpc, f.optionGreeks, f.vtt, f.oi, f.iv
            q = f.firstDepth
            bid_px, bid_qty, ask_px, ask_qty = [q.bidP], [q.bidQ], [q.askP], [q.askQ]
        else:
            ltpc = feed.ltpc
        rows.append([recv, exch, key, c.underlying, date.fromisoformat(c.expiry) if c.expiry else None,
                     c.strike, c.option_type, c.lot_size, pb.RequestMode.Name(feed.requestMode),
                     ltpc.ltp, _ms(ltpc.ltt) if ltpc.ltt else exch, max(ltpc.ltq, 0), ltpc.cp, atp,
                     int(max(volume, 0)), oi, tbq, tsq, bid_px, bid_qty, ask_px, ask_qty,
                     iv, greeks.delta, greeks.gamma, greeks.theta, greeks.vega, where[0], where[1]])
    return kind, message.currentTs, rows, segments


# ---------------------------------------------------------------- clickhouse

def clickhouse():
    import clickhouse_connect
    return clickhouse_connect.get_client(host="127.0.0.1", port=8123, username="default", password="")


def ensure_schema(client) -> None:
    for statement in schema():
        client.command(statement)


def subscription_rows(contracts: list[Contract], day: date, reason: str, sha: str) -> list[list[Any]]:
    now = datetime.now(IST)
    return [[day, c.key, c.underlying, c.set_name, date.fromisoformat(c.expiry) if c.expiry else None, c.strike,
             c.option_type, c.lot_size, c.mode, c.atm_offset, reason, now, sha, c.strike_step] for c in contracts]


SUBSCRIPTION_COLUMNS = ["day", "instrument_key", "underlying", "set_name", "expiry", "strike", "option_type",
                        "lot_size", "mode", "atm_offset", "reason", "added_at", "master_sha256", "strike_step"]


# ---------------------------------------------------------------- record

class Recorder:
    def __init__(self, day: date, contracts: list[Contract], master: list[dict[str, Any]], sha: str):
        self.day, self.contracts, self.sha = day, list(contracts), sha
        self.chains = option_chains(master, day)
        self.meta = {c.key: c for c in contracts}
        self.day_dir = DATA_ROOT / "raw" / f"date={day}"
        self.writer = FrameWriter(self.day_dir)
        self.pending: list[list[Any]] = []
        self.client = None
        self.frames = self.rows = self.reconnects = self.db_errors = 0
        self.last_tick = ""
        self.segments: dict[str, str] = {}
        self.spot: dict[str, float] = {}
        self.last_flush = self.last_status = self.last_recenter = time.monotonic()
        # Each index chain's 30-level window: {(symbol, expiry, set): {"width", "strikes", "moved"}}
        self.d30: dict[tuple[str, str, str], dict[str, Any]] = {}
        for c in contracts:
            if c.mode == "full_d30":
                window = self.d30.setdefault((c.underlying, c.expiry, c.set_name),
                                             {"width": INDEX_WIDTH if c.set_name == "nifty_weekly" else D30_WIDTH,
                                              "strikes": set(), "moved": -DEPTH_FOLLOW_SECONDS})
                window["strikes"].add(c.strike)
        RUNTIME.mkdir(parents=True, exist_ok=True)
        self.log_path = RUNTIME / f"{day}.log"

    def log(self, event: str, detail: str = "") -> None:
        stamp = datetime.now(IST)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp.isoformat(timespec='milliseconds')} {event} {detail}\n")
        self._db(lambda c: c.insert(f"{CH_DB}.recorder_runs", [[self.day, stamp, event, detail]],
                                    column_names=["day", "at", "event", "detail"]))

    def _db(self, action) -> bool:
        """ClickHouse is the serving layer: if it is down, raw frames still record."""
        try:
            if self.client is None:
                self.client = clickhouse()
                ensure_schema(self.client)
            action(self.client)
            return True
        except Exception as error:  # noqa: BLE001 -- any DB failure must not stop recording
            self.db_errors += 1
            self.client = None
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"{datetime.now(IST).isoformat()} db_error {type(error).__name__}: {error}\n")
            return False

    def subscribe_record(self, contracts: list[Contract], reason: str) -> None:
        self.day_dir.mkdir(parents=True, exist_ok=True)
        with (self.day_dir / "subscriptions.jsonl").open("a", encoding="utf-8") as handle:
            for c in contracts:
                handle.write(json.dumps({**asdict(c), "reason": reason, "master_sha256": self.sha}) + "\n")
        rows = subscription_rows(contracts, self.day, reason, self.sha)
        self._db(lambda c: c.insert(f"{CH_DB}.subscriptions", rows, column_names=SUBSCRIPTION_COLUMNS))

    def flush(self) -> None:
        if self.pending:
            batch, self.pending = self.pending, []
            if not self._db(lambda c: c.insert(f"{CH_DB}.book_ticks", batch, column_names=TICK_COLUMNS)):
                self.log("db_backlog_dropped", f"{len(batch)} rows; raw frames hold them, run replay")
        self.last_flush = time.monotonic()

    def status(self, state: str) -> None:
        free = shutil.disk_usage(DATA_ROOT if DATA_ROOT.exists() else Path(".")).free
        payload = {"day": str(self.day), "state": state, "updated": datetime.now(IST).isoformat(),
                   "frames": self.frames, "rows": self.rows, "reconnects": self.reconnects,
                   "db_errors": self.db_errors, "last_tick": self.last_tick, "segments": self.segments,
                   "subscribed": len(self.meta), "free_gb": round(free / 1024**3, 2)}
        tmp = RUNTIME / "status.json.tmp"
        tmp.write_text(json.dumps(payload, indent=1, sort_keys=True))
        tmp.replace(RUNTIME / "status.json")
        self.last_status = time.monotonic()

    def handle(self, recv_ns: int, kind: int, payload: bytes) -> None:
        where = self.writer.write(recv_ns, kind, payload)
        self.frames += 1
        if kind != 0:
            self.log("text_message", payload[:300].decode("utf-8", "replace"))
            return
        _, current, rows, segments = decode(payload, recv_ns, self.meta, where)
        if segments:
            self.segments = segments
        for row in rows:
            c = self.meta.get(row[2])
            if c and c.option_type in ("INDEX", "EQ") and row[9] > 0:
                self.spot[c.underlying] = row[9]
        self.pending.extend(rows)
        self.rows += len(rows)
        if current:
            self.last_tick = _ms(current).isoformat()

    def subscribe(self, ws, contracts: list[Contract]) -> None:
        import websocket
        for mode in ("full_d30", "full"):
            keys = [c.key for c in contracts if c.mode == mode]
            for start in range(0, len(keys), 200):
                request = {"guid": uuid.uuid4().hex, "method": "sub",
                           "data": {"mode": mode, "instrumentKeys": keys[start:start + 200]}}
                ws.send(json.dumps(request).encode(), opcode=websocket.ABNF.OPCODE_BINARY)

    def follow_depth(self, ws, now: float) -> None:
        """Keep the 30-level depth on the live ATM strikes (Head of Trading, 2026-10-05)."""
        import dataclasses
        import websocket
        for (symbol, expiry, set_name), window in self.d30.items():
            rows = self.chains.get((symbol, expiry), [])
            price = self.spot.get(symbol)
            if price is None or not rows or now - window["moved"] < DEPTH_FOLLOW_SECONDS:
                continue
            plan = depth_follow(sorted({float(r["strike_price"]) for r in rows}), window["strikes"], price,
                                window["width"])
            if plan is None:
                continue
            down, up = plan
            keys_down = [r["instrument_key"] for r in rows if float(r["strike_price"]) in down]
            keys_up = [r["instrument_key"] for r in rows if float(r["strike_price"]) in up]
            d30_after = sum(c.mode == "full_d30" for c in self.meta.values()) - len(keys_down) + len(keys_up)
            if d30_after > D30_LIMIT:
                self.log("depth_follow_skipped", f"{set_name} would hold {d30_after} full_d30 keys")
                continue
            new = [r for r in rows if r["instrument_key"] in keys_up and r["instrument_key"] not in self.meta]
            strikes = sorted({float(r["strike_price"]) for r in rows})
            for r in new:
                strike = float(r["strike_price"])
                self.meta[r["instrument_key"]] = Contract(
                    r["instrument_key"], symbol, set_name, r["instrument_type"], int(r["lot_size"]), "full_d30",
                    expiry, strike, None, r.get("underlying_key"), _step(strikes, strike))
            for key in keys_down:
                self.meta[key] = dataclasses.replace(self.meta[key], mode="full")
            for key in keys_up:
                self.meta[key] = dataclasses.replace(self.meta[key], mode="full_d30")
            # Drop first, then raise, so the Plus budget is never exceeded even for a moment.
            for mode, keys in (("full", keys_down), ("full_d30", keys_up)):
                if keys:
                    request = {"guid": uuid.uuid4().hex, "method": "change_mode",
                               "data": {"mode": mode, "instrumentKeys": keys}}
                    ws.send(json.dumps(request).encode(), opcode=websocket.ABNF.OPCODE_BINARY)
            self.contracts = list(self.meta.values())
            self.subscribe_record([self.meta[k] for k in keys_down + keys_up], "depth_follow")
            window["strikes"], window["moved"] = (window["strikes"] - down) | up, now
            self.log("depth_follow", f"{set_name} {expiry}: spot {price}, 30 levels now "
                                     f"{min(window['strikes'])}..{max(window['strikes'])} "
                                     f"(-{len(keys_down)} +{len(keys_up)} keys)")

    def run(self, token: str, stop_at: datetime) -> int:
        import websocket
        self.subscribe_record(self.contracts, "open")
        self.log("start", f"{len(self.contracts)} keys, {sum(c.mode == 'full_d30' for c in self.contracts)} full_d30")
        reason = "stop_time"
        streak = 0      # consecutive failed connections; a connection that delivers frames resets it
        # A run that misses the open is test data: never a counted session, never in spread_daily.
        late = datetime.now(IST) > _at(self.day, "09:15:00")
        if late:
            self.log("late_start", "missed the open; test data only, not a session")
        while datetime.now(IST) < stop_at:
            try:
                url = authorize(token)
                ws = websocket.create_connection(url, timeout=30, enable_multithread=False,
                                                 header=[f"User-Agent: {USER_AGENT}"])
                self.log("connect", f"attempt {self.reconnects}")
                self.subscribe(ws, self.contracts)
                last_frame = time.monotonic()
                while datetime.now(IST) < stop_at:
                    try:
                        opcode, data = ws.recv_data()
                    except websocket.WebSocketTimeoutException:
                        opcode, data = None, b""
                    if opcode in (websocket.ABNF.OPCODE_BINARY, websocket.ABNF.OPCODE_TEXT):
                        self.handle(time.time_ns(), 0 if opcode == websocket.ABNF.OPCODE_BINARY else 1, data)
                        last_frame, streak = time.monotonic(), 0
                    elif opcode == websocket.ABNF.OPCODE_CLOSE:
                        raise ConnectionError("server closed the feed")
                    now = time.monotonic()
                    # 400 keys in session never go quiet for this long: an open socket that delivers
                    # nothing is a stalled feed (lossy line, 2026-10-06: 16 min dead before the server closed).
                    if now - last_frame > STALL_SECONDS:
                        raise ConnectionError(f"no frames for {STALL_SECONDS}s")
                    if now - self.last_flush >= 1.0 or len(self.pending) >= 20000:
                        self.flush()
                    if now - self.last_status >= 5.0:
                        self.status("recording")
                        if shutil.disk_usage(self.day_dir).free < MIN_FREE_BYTES:
                            reason = "disk_below_5GB"
                            raise StopIteration
                        if (datetime.now(IST) >= _at(self.day, "09:30:00") and self.segments
                                and self.segments.get("NSE_FO") not in OPEN_STATUSES):
                            reason = f"market_closed:{self.segments.get('NSE_FO')}"
                            raise StopIteration
                    if now - self.last_recenter >= 60.0:
                        self.last_recenter = now
                        added = recenter(self.contracts, self.chains, self.spot)
                        if added:
                            self.contracts += added
                            self.meta.update({c.key: c for c in added})
                            self.subscribe_record(added, "recenter")
                            self.subscribe(ws, added)
                            self.log("recenter", f"+{len(added)} keys")
                        self.follow_depth(ws, now)
                ws.close()
                break
            except StopIteration:
                break
            except urllib.error.HTTPError as error:
                # 401/403 is a refusal (expired token, edge block), not a blip: retrying cannot help.
                if error.code in (401, 403):
                    reason = f"auth_refused:{error.code}"
                    self.log("auth_refused", f"HTTP {error.code}: {error.read()[:200]!r}")
                    break
                self.reconnects += 1
                streak += 1
                self.log("disconnect", f"HTTPError {error.code}")
                if streak > MAX_RECONNECTS:
                    reason = "too_many_reconnects"
                    break
                time.sleep(min(60, 2 ** min(streak, 6)))
            except Exception as error:  # noqa: BLE001 -- any feed failure is a reconnect
                self.reconnects += 1
                streak += 1
                message = f"{type(error).__name__}: {str(error)[:200]}"
                self.log("disconnect", message)
                if "limit" in message.lower() or streak > MAX_RECONNECTS:
                    reason = "connection_limit" if "limit" in message.lower() else "too_many_reconnects"
                    break
                self.flush()
                time.sleep(min(60, 2 ** min(streak, 6)))
        self.flush()
        self.writer.close()
        if reason == "stop_time" and self.frames == 0:
            reason = "no_frames"
        if reason == "stop_time" and late:
            reason = "late_start"
        if reason == "stop_time":
            self._db(lambda c: self.log("summarized", f"{summarize_day(c, self.day)} spread_daily rows"))
        self.status(f"stopped:{reason}")
        self.log("stop", reason)
        return 0 if reason in ("stop_time", "late_start") else 1


def authorize(token: str) -> str:
    request = urllib.request.Request(AUTHORIZE_URL, headers={"Authorization": f"Bearer {token}",
                                                             "Accept": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)["data"]["authorized_redirect_uri"]


# ---------------------------------------------------------------- commands

def _at(day: date, hhmmss: str) -> datetime:
    return datetime.combine(day, datetime.strptime(hhmmss, "%H:%M:%S").time(), IST)


def _cell(value: Any) -> str:
    """One readable cell: floats to 1 dp, a [p25, p50, p75] quantile list as 'p50 (p25-p75)'."""
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(isinstance(v, float) for v in value):
        lo, mid, hi = value
        return "-" if mid != mid else f"{mid:.1f} ({lo:.1f}-{hi:.1f})"
    if isinstance(value, float):
        return "-" if value != value else f"{value:,.1f}"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return "" if value is None else str(value)


def show(columns: list[str], rows: list[Any], title: str = "", tsv: bool = False) -> None:
    """Rows as a rich table for people, or tab-separated (--tsv) for scripts."""
    if tsv:
        print("\t".join(columns))
        for row in rows:
            print("\t".join(str(v) for v in row))
        return
    from rich.console import Console
    from rich.table import Table
    table = Table(title=title or None, header_style="bold", show_lines=False)
    for column in columns:
        table.add_column(column, justify="left" if column in ("set_name", "option_type", "moneyness", "mode",
                                                               "key", "event", "detail", "underlying") else "right")
    for row in rows:
        table.add_row(*(_cell(v) for v in row))
    Console().print(table)


def cmd_plan(args) -> int:
    day = args.date or datetime.now(IST).date()
    master, sha = load_master(day)
    session, bhav = previous_bhavcopy(day)
    contracts = select_contracts(master, bhav, day)
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for c in contracts:
        counts[(c.set_name, c.mode)] += 1
    title = (f"plan for {day}: master {sha[:12]}, previous session {session}, {len(contracts)} keys, "
             f"{sum(c.mode == 'full_d30' for c in contracts)}/{D30_LIMIT} full_d30")
    show(["set_name", "mode", "keys"], [[k[0], k[1], n] for k, n in sorted(counts.items())], title, args.tsv)
    if args.verbose:
        show(["key", "set_name", "underlying", "type", "expiry", "strike", "step", "atm_offset", "mode"],
             [[c.key, c.set_name, c.underlying, c.option_type, c.expiry, c.strike, c.strike_step, c.atm_offset,
               c.mode] for c in contracts], "contracts", args.tsv)
    return 0


def cmd_record(args) -> int:
    from data.research.collectors import _token
    day = datetime.now(IST).date()
    if day.weekday() >= 5:
        print("not a weekday; nothing to record")
        return 0
    master, sha = load_master(day)
    _, bhav = previous_bhavcopy(day)
    contracts = select_contracts(master, bhav, day)
    start = _at(day, START)
    if datetime.now(IST) < start:
        time.sleep((start - datetime.now(IST)).total_seconds())
    return Recorder(day, contracts, master, sha).run(_token(), _at(day, args.until))


def cmd_status(args) -> int:
    day = args.date or datetime.now(IST).date()
    status_path = RUNTIME / "status.json"
    if status_path.exists():
        heartbeat = json.loads(status_path.read_text())
        show(["field", "value"], [[k, v if not isinstance(v, dict) else json.dumps(v)]
                                  for k, v in sorted(heartbeat.items())], "recorder heartbeat", args.tsv)
    raw = DATA_ROOT / "raw" / f"date={day}"
    files = sorted(raw.glob("frames_*.bin.zst"))
    print(f"raw {raw}: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")
    try:
        client = clickhouse()
        ensure_schema(client)
        result = client.query(f"""SELECT count(), uniqExact(instrument_key), min(exch_ts), max(exch_ts)
                                  FROM {CH_DB}.book_ticks WHERE toDate(exch_ts) = %(d)s""", parameters={"d": day})
        count, keys, first, last = result.result_rows[0]
        print(f"clickhouse: {count} ticks over {keys} keys" + (f", {first} -> {last}" if count else ""))
        gaps = client.query(f"""
            WITH minutes AS (SELECT toStartOfMinute(toDateTime(%(d)s, 'Asia/Kolkata') + INTERVAL 555 MINUTE)
                                    + INTERVAL number MINUTE AS m FROM numbers(386))
            SELECT m FROM minutes LEFT JOIN (SELECT toStartOfMinute(exch_ts) AS m, count() AS n
                FROM {CH_DB}.book_ticks WHERE toDate(exch_ts) = %(d)s GROUP BY m) AS t USING m
            WHERE n = 0 ORDER BY m""", parameters={"d": str(day)}).result_rows
        print(f"minutes 09:15-15:40 with no ticks: {len(gaps)}" + (f" (first {gaps[0][0]})" if gaps else ""))
        events = client.query(f"SELECT at, event, detail FROM {CH_DB}.recorder_runs WHERE day = %(d)s ORDER BY at",
                              parameters={"d": day}).result_rows
        show(["at", "event", "detail"], events[-15:], "last events", args.tsv)
    except Exception as error:  # noqa: BLE001
        print(f"clickhouse unavailable: {type(error).__name__}: {error}")
    return 0


def cmd_replay(args) -> int:
    day = args.date
    raw = DATA_ROOT / "raw" / f"date={day}"
    meta: dict[str, Contract] = {}
    for line in (raw / "subscriptions.jsonl").read_text().splitlines():
        record = json.loads(line)
        meta[record["key"]] = Contract(**{k: record[k] for k in Contract.__dataclass_fields__ if k in record})
    client = clickhouse()
    ensure_schema(client)
    client.command(f"ALTER TABLE {CH_DB}.book_ticks DELETE WHERE toDate(exch_ts) = '{day}' "
                   "SETTINGS mutations_sync = 1")
    total = 0
    for path in sorted(raw.glob("frames_*.bin.zst")):
        batch: list[list[Any]] = []
        for offset, recv_ns, kind, payload in read_frames(path):
            if kind == 0:
                batch.extend(decode(payload, recv_ns, meta, (path.name, offset))[2])
        if batch:
            client.insert(f"{CH_DB}.book_ticks", batch, column_names=TICK_COLUMNS)
        total += len(batch)
        print(f"  {path.name}: {len(batch)} rows")
    print(f"replayed {day}: {total} rows")
    return 0


def cmd_correct(args) -> int:
    client = clickhouse()
    ensure_schema(client)
    cid = uuid.uuid4()
    client.insert(f"{CH_DB}.book_corrections",
                  [[cid, args.key, datetime.fromisoformat(args.ts_from).replace(tzinfo=IST),
                    datetime.fromisoformat(args.ts_to).replace(tzinfo=IST), "exclude", args.reason,
                    args.by]],
                  column_names=["correction_id", "instrument_key", "ts_from", "ts_to", "action", "reason",
                                "corrected_by"])
    print(f"correction {cid}: exclude {args.key} {args.ts_from} -> {args.ts_to}")
    return 0


def spreads_sql(lots: list[int], by: str = "delta", by_hour: bool = False) -> str:
    """Quoted half-spread and the cost of buying N lots, in bps of mid, by LIVE
    moneyness (book_moneyness): `by="delta"` groups on Upstox's delta bucket,
    `by="steps"` on signed strike steps from the live ATM (< 0 ITM, > 0 OTM).
    One book per contract-minute (its last), so busy minutes are not overweighted,
    and calls and puts are never pooled. A tick whose underlying print is older
    than 5 s has no trustworthy moneyness and is left out."""
    bucket = "delta_bucket" if by == "delta" else "greatest(-6, least(6, otm_step_bucket))"
    fills = ", ".join(
        f"quantilesIf(0.25, 0.5, 0.75)(fill{n}, fill{n} IS NOT NULL) AS buy_{n}_lots_bps" for n in lots)
    fill_cols = ", ".join(
        f"""if(arraySum(a_qty) >= {n} * lot, (arraySum(arrayMap((p, c, q) -> p * greatest(0, least(toInt64(q),
             {n} * toInt64(lot) - (toInt64(c) - toInt64(q)))), a_px, arrayCumSum(a_qty), a_qty)) / ({n} * lot) - mid)
             / mid * 1e4, NULL) AS fill{n}""" for n in lots)
    hour = "hour, " if by_hour else ""
    return f"""
    WITH books AS (
        SELECT instrument_key AS k, toHour(exch_ts) AS hour, any(set_name) AS set_name,
               any(option_type) AS option_type, any(lot_size) AS lot,
               argMax(bid_px, exch_ts) AS b_px, argMax(ask_px, exch_ts) AS a_px, argMax(ask_qty, exch_ts) AS a_qty,
               argMax(delta_bucket, exch_ts) AS delta_bucket, argMax(otm_step_bucket, exch_ts) AS otm_step_bucket,
               argMax(spot_age_ms, exch_ts) AS spot_age_ms
        FROM {CH_DB}.book_moneyness
        WHERE toDate(exch_ts) BETWEEN %(d1)s AND %(d2)s
        GROUP BY k, hour, toStartOfMinute(exch_ts))
    SELECT set_name, option_type, {bucket} AS moneyness, {hour}count() AS minutes,
           quantiles(0.25, 0.5, 0.75)(half_spread_bps) AS half_spread_bps, {fills}
    FROM (SELECT *, (a_px[1] + b_px[1]) / 2 AS mid, (a_px[1] - b_px[1]) / 2 / mid * 1e4 AS half_spread_bps,
                 {fill_cols}
          FROM books WHERE length(b_px) > 0 AND b_px[1] > 0 AND a_px[1] > b_px[1]
                           AND spot_age_ms BETWEEN 0 AND 5000) AS x
    GROUP BY set_name, option_type, moneyness{", hour" if by_hour else ""}
    ORDER BY set_name, option_type, moneyness{", hour" if by_hour else ""}"""


def summarize_day(client, day: date) -> int:
    """Write `day`'s spread summary (by delta bucket) into spread_daily. Idempotent:
    ReplacingMergeTree keeps the newest summary per (day, set, type, bucket)."""
    result = client.query(spreads_sql([1, 5, 13], "delta"), parameters={"d1": day, "d2": day})
    rows = [[day, *row] for row in result.result_rows]
    if rows:
        client.insert(f"{CH_DB}.spread_daily", rows,
                      column_names=["day", "set_name", "option_type", "moneyness", "minutes", "half_spread",
                                    "buy_1_lots", "buy_5_lots", "buy_13_lots"])
    return len(rows)


def cmd_summarize(args) -> int:
    client = clickhouse()
    ensure_schema(client)
    # Only complete sessions (stopped on time after a run that caught the open) are summarised.
    days = [r[0] for r in client.query(
        f"SELECT DISTINCT day FROM {CH_DB}.recorder_runs WHERE event = 'stop' AND detail = 'stop_time' ORDER BY 1"
    ).result_rows]
    if args.date:
        if args.date not in days:
            print(f"{args.date}: not a complete session; not summarised")
            return 1
        days = [args.date]
    for day in days:
        print(f"{day}: {summarize_day(client, day)} summary rows")
    return 0


def cmd_spreads(args) -> int:
    client = clickhouse()
    ensure_schema(client)
    for by in (["delta", "steps"] if args.by == "both" else [args.by]):
        result = client.query(spreads_sql(args.lots, by, args.by_hour),
                              parameters={"d1": args.date_from, "d2": args.date_to})
        title = ("half-spread and N-lot buy cost, bps of mid: median (p25-p75), by "
                 + ("Upstox delta bucket" if by == "delta" else "strike steps from the live ATM (<0 ITM, >0 OTM)"))
        show(list(result.column_names), result.result_rows, title, args.tsv)
    return 0


def cmd_sql(args) -> int:
    result = clickhouse().query(args.query, settings={"readonly": 2})   # read-only: corrections use `correct`
    show(list(result.column_names), result.result_rows, tsv=args.tsv)
    return 0


def _watch_frame(client, key: str | None, depth: int):
    """One refresh of `watch`: recorder health, a live book ladder, and ATM spreads now."""
    from rich.console import Group
    from rich.panel import Panel
    from rich.table import Table

    beat = {}
    if (RUNTIME / "status.json").exists():
        beat = json.loads((RUNTIME / "status.json").read_text())
    health = client.query(f"""
        SELECT count(), uniqExactIf(instrument_key, exch_ts > now64() - INTERVAL 60 SECOND),
               countIf(exch_ts > now64() - INTERVAL 10 SECOND) / 10, max(exch_ts)
        FROM {CH_DB}.book_ticks WHERE toDate(exch_ts) = today()""").result_rows[0]
    subscribed = client.query(f"SELECT count() FROM {CH_DB}.subscriptions FINAL WHERE day = today()").result_rows[0][0]
    ticks, live_keys, rate, last = health
    age = (datetime.now(IST) - last).total_seconds() if ticks else None
    head = Table.grid(padding=(0, 3))
    for _ in range(4):
        head.add_column()
    head.add_row(f"state [bold]{beat.get('state', 'no heartbeat')}[/]",
                 f"last tick {'-' if age is None else f'{age:.1f}s ago'}",
                 f"keys live (60s) [bold]{live_keys}[/]/{subscribed}", f"ticks/s {rate:,.0f}")
    head.add_row(f"rows today {ticks:,}", f"reconnects {beat.get('reconnects', '-')}",
                 f"db errors {beat.get('db_errors', '-')}", f"disk free {beat.get('free_gb', '-')} GB")
    health_panel = Panel(head, title="recorder health", border_style="red" if age is None or age > 30 else "green")

    # ATM per index set, chosen from the live spot (never the opening label).
    atm = client.query(f"""
        WITH spot AS (SELECT underlying, argMax(ltp, exch_ts) AS s FROM {CH_DB}.book_ticks
                      WHERE option_type = 'INDEX' AND exch_ts > now64() - INTERVAL 10 MINUTE GROUP BY underlying)
        SELECT sub.set_name, sub.option_type, argMin(sub.instrument_key, abs(sub.strike - spot.s)) AS k,
               argMin(sub.strike, abs(sub.strike - spot.s)) AS strike, any(spot.s)
        FROM {CH_DB}.subscriptions AS sub FINAL JOIN spot ON spot.underlying = sub.underlying
        WHERE sub.day = today() AND sub.set_name IN ('nifty_weekly', 'nifty_monthly', 'banknifty_monthly')
        GROUP BY sub.set_name, sub.option_type ORDER BY sub.set_name, sub.option_type""").result_rows
    keys = [r[2] for r in atm]
    books = {}
    if keys:
        for row in client.query(f"""
                SELECT instrument_key, argMax(bid_px, exch_ts), argMax(bid_qty, exch_ts), argMax(ask_px, exch_ts),
                       argMax(ask_qty, exch_ts), argMax(lot_size, exch_ts), argMax(delta, exch_ts),
                       argMax(iv, exch_ts), argMax(mode, exch_ts), argMax(ltp, exch_ts)
                FROM {CH_DB}.book_ticks WHERE instrument_key IN %(k)s AND exch_ts > now64() - INTERVAL 10 MINUTE
                GROUP BY instrument_key""", parameters={"k": keys}).result_rows:
            books[row[0]] = row[1:]
    spreads = Table(title="ATM now (live spot), bps of mid", header_style="bold")
    for column in ("set", "type", "strike", "spot", "half-spread", "buy 1 lot", "buy 5 lots", "buy 13 lots", "depth"):
        spreads.add_column(column, justify="right" if column not in ("set", "type") else "left")
    for set_name, kind, k, strike, spot in atm:
        book = books.get(k)
        if not book or not book[0] or not book[2] or book[0][0] <= 0 or book[2][0] <= book[0][0]:
            spreads.add_row(set_name, kind, f"{strike:,.0f}", f"{spot:,.1f}", "-", "-", "-", "-", "-")
            continue
        bid_px, _, ask_px, ask_qty, lot = book[0], book[1], book[2], book[3], book[4]
        mid = (ask_px[0] + bid_px[0]) / 2
        cost = [fill_cost_bps(ask_px, ask_qty, n * lot, mid) for n in (1, 5, 13)]
        spreads.add_row(set_name, kind, f"{strike:,.0f}", f"{spot:,.1f}", f"{(ask_px[0] - bid_px[0]) / 2 / mid * 1e4:.1f}",
                        *("thin" if c is None else f"{c:.1f}" for c in cost), str(len(bid_px)))

    focus = key or (atm[0][2] if atm else None)
    ladder_view: Any = Panel("no book yet", title="ladder")
    if focus:
        row = client.query(f"""
            SELECT bid_px, bid_qty, ask_px, ask_qty, ltp, delta, iv, mode, exch_ts, lot_size
            FROM {CH_DB}.book_ticks WHERE instrument_key = %(k)s AND exch_ts > now64() - INTERVAL 30 MINUTE
            ORDER BY exch_ts DESC LIMIT 1""", parameters={"k": focus}).result_rows
        label = client.query(f"""SELECT any(underlying), any(option_type), any(strike), any(expiry)
                                 FROM {CH_DB}.subscriptions WHERE instrument_key = %(k)s""",
                             parameters={"k": focus}).result_rows[0]
        if row:
            bid_px, bid_qty, ask_px, ask_qty, ltp, delta, iv, mode, ts, lot = row[0]
            ladder = Table(min_width=96, title=f"{label[0]} {label[3]} {label[2]:,.0f} {label[1]}  ({focus}, {mode})  "
                                 f"ltp {ltp:,.2f}  delta {delta:+.3f}  iv {iv:.3f}  @ {ts:%H:%M:%S}",
                           header_style="bold")
            for column in ("bid lots", "bid", "ask", "ask lots"):
                ladder.add_column(column, justify="right")
            for i in range(min(depth, max(len(bid_px), len(ask_px)))):
                ladder.add_row(f"{bid_qty[i] / lot:,.1f}" if i < len(bid_qty) and lot else "",
                               f"[green]{bid_px[i]:,.2f}[/]" if i < len(bid_px) else "",
                               f"[red]{ask_px[i]:,.2f}[/]" if i < len(ask_px) else "",
                               f"{ask_qty[i] / lot:,.1f}" if i < len(ask_qty) and lot else "")
            ladder_view = ladder
    return Group(health_panel, spreads, ladder_view)


def cmd_watch(args) -> int:
    """Live terminal view from ClickHouse (never a second WebSocket). Ctrl-C to quit."""
    from rich.live import Live
    client = clickhouse()
    ensure_schema(client)
    with Live(_watch_frame(client, args.key, args.depth), refresh_per_second=2, screen=False) as live:
        try:
            while True:
                time.sleep(args.every)
                live.update(_watch_frame(client, args.key, args.depth))
        except KeyboardInterrupt:
            pass
    return 0


# ---------------------------------------------------------------- self-check

def demo() -> None:
    import tempfile
    day = date(2026, 10, 6)
    expiry_ms = lambda d: int(datetime.combine(date.fromisoformat(d), datetime.max.time(), IST).timestamp() * 1000)  # noqa: E731
    master: list[dict[str, Any]] = [
        {"segment": "NSE_INDEX", "instrument_type": "INDEX", "instrument_key": INDEXES["NIFTY"]}]
    token = iter(range(1, 10_000))
    for symbol, step, expiries, lot, ukey in (
            ("NIFTY", 50.0, (("2026-10-06", True), ("2026-10-27", False)), 65, INDEXES["NIFTY"]),
            ("BANKNIFTY", 100.0, (("2026-10-27", False),), 30, INDEXES["BANKNIFTY"]),
            ("RELIANCE", 10.0, (("2026-10-27", False),), 500, "NSE_EQ|INE002A01018")):
        centre = {"NIFTY": 25000.0, "BANKNIFTY": 56000.0, "RELIANCE": 1400.0}[symbol]
        for e, weekly in expiries:
            for i in range(-12, 13):
                for kind in ("CE", "PE"):
                    master.append({"segment": "NSE_FO", "instrument_type": kind, "underlying_symbol": symbol,
                                   "instrument_key": f"NSE_FO|{next(token)}", "strike_price": centre + i * step,
                                   "expiry": expiry_ms(e), "weekly": weekly, "lot_size": lot,
                                   "underlying_key": ukey})
        master.append({"segment": "NSE_FO", "instrument_type": "FUT", "underlying_symbol": symbol,
                       "instrument_key": f"NSE_FO|F{symbol}", "expiry": expiry_ms("2026-10-27"), "lot_size": lot})
    bhav = [{"FinInstrmTp": "IDO", "TckrSymb": "NIFTY", "UndrlygPric": "25012"},
            {"FinInstrmTp": "IDO", "TckrSymb": "BANKNIFTY", "UndrlygPric": "56040"},
            {"FinInstrmTp": "STO", "TckrSymb": "RELIANCE", "UndrlygPric": "1403", "TtlTrfVal": "9e9"}]
    contracts = select_contracts(master, bhav, day)
    by_set = defaultdict(list)
    for c in contracts:
        by_set[c.set_name].append(c)
    assert len(by_set["nifty_weekly"]) == 22 and all(c.mode == "full_d30" for c in by_set["nifty_weekly"])
    assert len(by_set["nifty_monthly"]) == 22 and sum(c.mode == "full_d30" for c in by_set["nifty_monthly"]) == 14
    assert len(by_set["stock"]) == 10 and all(c.mode == "full" for c in by_set["stock"])
    assert {c.strike for c in by_set["nifty_weekly"]} == {25000.0 + 50 * i for i in range(-5, 6)}
    assert sum(c.mode == "full_d30" for c in contracts) == 22 + 14 + 14 <= D30_LIMIT
    assert any(c.option_type == "FUT" for c in contracts) and any(c.key == INDEXES["NIFTY"] for c in contracts)
    assert recenter(contracts, option_chains(master, day), {"NIFTY": 25090.0}) == [], "moved <= 2 strikes: nothing added"
    added = recenter(contracts, option_chains(master, day), {"NIFTY": 25300.0})
    assert added and all(c.strike > 25250 for c in added) and all(c.mode == "full" for c in added)

    strikes = [25000.0 + 50 * i for i in range(-12, 13)]
    window = {25000.0 + 50 * i for i in range(-3, 4)}
    assert depth_follow(strikes, window, 25090.0, 3) is None, "2 strikes or fewer: the window stays"
    down, up = depth_follow(strikes, window, 25160.0, 3)
    assert down == {24850.0, 24900.0, 24950.0} and up == {25200.0, 25250.0, 25300.0}, (down, up)
    assert len((window - down) | up) == len(window), "the window keeps its size (Plus budget)"
    assert all(c.strike_step == 50.0 for c in by_set["nifty_weekly"])

    meta = {c.key: c for c in contracts}
    key = by_set["nifty_weekly"][0].key
    message = pb.FeedResponse(type=pb.live_feed, currentTs=1_791_200_000_123)
    feed = message.feeds[key]
    feed.requestMode = pb.full_d30
    m = feed.fullFeed.marketFF
    m.ltpc.ltp, m.ltpc.ltt, m.ltpc.ltq, m.ltpc.cp = 101.0, 1_791_200_000_000, 65, 99.0
    for i in range(30):
        q = m.marketLevel.bidAskQuote.add()
        q.bidP, q.bidQ, q.askP, q.askQ = 100.5 - 0.05 * i, 65 * (i + 1), 101.5 + 0.05 * i, 65 * (i + 1)
    m.optionGreeks.delta, m.iv, m.vtt, m.oi = 0.5, 0.13, 1_000_000, 2_500_000
    payload = message.SerializeToString()
    with tempfile.TemporaryDirectory() as tmp:
        writer = FrameWriter(Path(tmp))
        where = writer.write(1_791_200_000_200_000_000, 0, payload)
        writer.write(1_791_200_000_300_000_000, 1, b'{"error":"x"}')
        writer.close()
        frames = list(read_frames(Path(tmp) / where[0]))
        assert [(f[2], f[3]) for f in frames] == [(0, payload), (1, b'{"error":"x"}')] and frames[0][0] == where[1]
    kind, current, rows, _ = decode(payload, 1_791_200_000_200_000_000, meta, where)
    row = dict(zip(TICK_COLUMNS, rows[0]))
    assert kind == "live_feed" and row["mode"] == "full_d30" and len(row["bid_px"]) == 30
    assert row["ask_px"][0] == 101.5 and row["bid_qty"][1] == 130 and row["underlying"] == "NIFTY"
    assert row["lot_size"] == 65 and row["iv"] == 0.13 and row["frame_file"] == where[0]
    mid = (101.5 + 100.5) / 2
    assert abs(fill_cost_bps(row["ask_px"], row["ask_qty"], 65, mid) - (101.5 - mid) / mid * 1e4) < 1e-9
    two = fill_cost_bps(row["ask_px"], row["ask_qty"], 130, mid)
    assert abs(two - ((65 * 101.5 + 65 * 101.55) / 130 - mid) / mid * 1e4) < 1e-9
    assert fill_cost_bps([101.5], [65], 130, mid) is None, "too thin returns None"
    print("quote_recorder demo: selection, recentering, depth follow, frame round trip, decode and fill cost all passed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    day = lambda s: date.fromisoformat(s)  # noqa: E731
    p = sub.add_parser("plan", help="today's contracts and modes; no WebSocket")
    p.add_argument("--date", type=day)
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--tsv", action="store_true", help="tab-separated output for scripts")
    p = sub.add_parser("record", help="stream until --until, writing raw frames and ClickHouse")
    p.add_argument("--until", default=STOP)
    p = sub.add_parser("status", help="heartbeat, raw files, ClickHouse counts, gaps, events")
    p.add_argument("--date", type=day)
    p.add_argument("--tsv", action="store_true")
    p = sub.add_parser("replay", help="rebuild one day in ClickHouse from its raw frames")
    p.add_argument("--date", type=day, required=True)
    p = sub.add_parser("correct", help="exclude a key's ticks over a time range (ticks are never edited)")
    p.add_argument("--key", required=True)
    p.add_argument("--from", dest="ts_from", required=True, help="IST, e.g. 2026-10-06T09:15:00")
    p.add_argument("--to", dest="ts_to", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--by", default=os.environ.get("USER", "unknown"))
    p = sub.add_parser("spreads", help="half-spread and N-lot fill cost, bps of mid")
    p.add_argument("--from", dest="date_from", type=day, required=True)
    p.add_argument("--to", dest="date_to", type=day, required=True)
    p.add_argument("--lots", type=int, nargs="+", default=[1, 5, 13])
    p.add_argument("--by", choices=["both", "delta", "steps"], default="both")
    p.add_argument("--by-hour", action="store_true")
    p.add_argument("--tsv", action="store_true")
    p = sub.add_parser("summarize", help="write a day's spread summary to spread_daily (all days if no --date)")
    p.add_argument("--date", type=day)
    p = sub.add_parser("sql", help="read-only SQL against ClickHouse")
    p.add_argument("query")
    p.add_argument("--tsv", action="store_true")
    p = sub.add_parser("watch", help="live terminal view: recorder health, ATM spreads now, a book ladder")
    p.add_argument("--key", help="instrument key for the ladder (default: NIFTY weekly ATM call, live)")
    p.add_argument("--depth", type=int, default=30, help="ladder levels to show")
    p.add_argument("--every", type=float, default=1.0, help="seconds between refreshes")
    sub.add_parser("demo", help="offline self-check")
    args = parser.parse_args(argv)
    if args.command == "demo":
        demo()
        return 0
    return {"plan": cmd_plan, "record": cmd_record, "status": cmd_status, "replay": cmd_replay,
            "correct": cmd_correct, "spreads": cmd_spreads, "sql": cmd_sql, "watch": cmd_watch,
            "summarize": cmd_summarize}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
