"""Builds a query-friendly warehouse from the research lake, for browsing and charts.

The lake itself is written for the backfills and `load_bars`: one directory per
instrument, one sub-directory per FETCH date, one file per month, jsonl or parquet
depending on which interpreter wrote it. 45,000+ small files is the right shape for
resumable backfills and the wrong one for asking "what does the minute lake hold".

This module reads that lake and writes a separate, disposable copy beside it:

    research/data/lake/warehouse/
        daily_bars.parquet                        one row per (instrument, session)
        minute_bars/month=YYYY-MM/data.parquet    sorted by instrument, ts
        futures_1m.parquet                        rolled continuous NIFTY/BANKNIFTY
        options_1m.parquet, options_daily.parquet
        lake.duckdb                               views over the above + reference tables

**The lake is never modified.** Studies keep reading it through `load_bars`; the
warehouse is for humans and DuckDB. Delete it and rebuild whenever you like.

Two rules make the warehouse agree with `load_bars` rather than approximate it:

- **Timestamps are IST wall-clock, parsed from the string.** Every source row is
  stamped `...+05:30` (the options lake is naive IST). DuckDB's JSON reader would
  silently convert that to UTC, putting the 09:15 bar at 03:45; the string is
  parsed instead, and any other offset raises rather than being guessed at.
- **Duplicates resolve the way `load_bars` resolves them.** It concatenates files in
  sorted-path order and keeps the first row per timestamp, and it collapses a daily
  bar to its session date (the decade chunks disagree between 00:00 and 09:15
  stamps). Same here: first by (ts, file path) per key.

Levels in the rolled futures and MCX/NCD `continuous` series are SYNTHETIC (rebuilt
from returns, base 100) -- returns are exact, prices are not.

    .venv/bin/python -m data.research.lake_warehouse            # build, skip finished months
    .venv/bin/python -m data.research.lake_warehouse --force    # rebuild everything
    .venv/bin/python -m data.research.lake_warehouse --demo     # self-check, no lake needed
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import duckdb

REPO = Path(__file__).resolve().parents[3]
LAKE = REPO / "research/data/lake"
INSTRUMENT_MASTER = REPO / "research/data/reference_data/instruments.json"

# ponytail: fixed caps so a build never competes with a running paper session;
# raise them when the box is otherwise idle.
THREADS = 4
MEMORY_LIMIT = "3GB"

BAR_COLUMNS = (
    "{instrument_key: 'VARCHAR', ts: 'VARCHAR', open: 'DOUBLE', high: 'DOUBLE',"
    " low: 'DOUBLE', close: 'DOUBLE', volume: 'DOUBLE', oi: 'DOUBLE'}"
)
FUTURES_COLUMNS = BAR_COLUMNS[:-1] + ", oi_change: 'DOUBLE', roll: 'BOOLEAN'}"
OPTION_COLUMNS = (
    "{expiry: 'DATE', entry_date: 'DATE', spot_at_entry: 'DOUBLE', instrument_key: 'VARCHAR',"
    " trading_symbol: 'VARCHAR', strike: 'DOUBLE', option_type: 'VARCHAR', lot_size: 'BIGINT',"
    " ts: 'VARCHAR', open: 'DOUBLE', high: 'DOUBLE', low: 'DOUBLE', close: 'DOUBLE', volume: 'DOUBLE'}"
)

# IST wall-clock from the source string. Anything not +05:30 (or naive) is an error,
# not a conversion: a silently shifted session is worse than a failed build.
IST_TS = (
    "CASE WHEN length(ts) <= 19 OR substr(ts, 20) = '+05:30'"
    " THEN CAST(replace(left(ts, 19), 'T', ' ') AS TIMESTAMP)"
    " ELSE error('non-IST timestamp in lake: ' || ts) END"
)


def _q(path: Path | str) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _connect(out: Path, database: str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database)
    tmp = out / ".duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET threads={THREADS}; SET memory_limit='{MEMORY_LIMIT}';"
                f" SET temp_directory={_q(tmp)}; SET preserve_insertion_order=false;")
    return con


def _copy(con, select: str, target: Path) -> int:
    """Writes `select` to `target` atomically: a half-written file is never visible."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    con.execute(f"COPY ({select}) TO {_q(partial)} (FORMAT parquet, COMPRESSION zstd)")
    os.replace(partial, target)
    return con.execute(f"SELECT count(*) FROM read_parquet({_q(target)})").fetchone()[0]


def _files(root: Path, pattern: str) -> list[str]:
    return sorted(str(p) for p in root.glob(pattern))


def build_daily(con, lake: Path, out: Path) -> int:
    files = _files(lake / "normalized/market_data/intraday_days_1", "*/*/*.jsonl")
    if not files:
        return 0
    return _copy(con, f"""
        WITH src AS (
            SELECT instrument_key, {IST_TS} AS ts_ist, open, high, low, close, volume, oi, filename
            FROM read_json({files!r}, format='newline_delimited', columns={BAR_COLUMNS}, filename=true)
        )
        SELECT instrument_key, split_part(instrument_key, '|', 1) AS segment,
               CAST(ts_ist AS DATE) AS session_date, open, high, low, close, volume, oi
        FROM src
        QUALIFY row_number() OVER (PARTITION BY instrument_key, CAST(ts_ist AS DATE)
                                   ORDER BY ts_ist, filename) = 1
        ORDER BY instrument_key, session_date
    """, out / "daily_bars.parquet")


def minute_months(lake: Path) -> list[str]:
    root = lake / "normalized/market_data/intraday_minutes_1"
    return sorted({p.name[:7] for p in root.glob("*/*/*.parquet")})


def check_minute_files_hold_their_month(con, lake: Path) -> None:
    """The per-month build globs files by NAME, so a row filed under the wrong month
    would be dropped silently. One column scan proves that cannot happen."""
    root = lake / "normalized/market_data/intraday_minutes_1"
    bad = con.execute(f"""
        SELECT count(*) FROM read_parquet({_q(root / '*/*/*.parquet')}, filename=true, union_by_name=true)
        WHERE left(ts, 7) <> left(regexp_extract(filename, '([^/]+)$', 1), 7)
    """).fetchone()[0]
    if bad:
        raise RuntimeError(f"{bad} minute bars sit in a file named for a different month")


def build_minute_month(con, lake: Path, out: Path, month: str) -> int:
    root = lake / "normalized/market_data/intraday_minutes_1"
    # GROUP BY + arg_min over a small integer file rank. Two things kept a month of
    # 875 names over a 3GB cap: a row_number() window (does not spill well) and the
    # ~100-byte file path carried on all ~6M rows into the hash table. The rank is the
    # path's position in sorted order, so "first file wins" is unchanged. arg_min over
    # a STRUCT keeps one whole source row per key -- separate arg_min calls could
    # stitch a bar together from two different duplicate rows.
    files = sorted(str(p) for p in root.glob(f"*/*/{month}*.parquet"))
    ranks = ", ".join(f"({_q(f)}, {i})" for i, f in enumerate(files))
    return _copy(con, f"""
        WITH ranks(filename, file_rank) AS (VALUES {ranks}),
        src AS (
            SELECT instrument_key, {IST_TS} AS ts_ist, file_rank,
                   {{'open': open, 'high': high, 'low': low, 'close': close,
                     'volume': CAST(volume AS DOUBLE), 'oi': CAST(oi AS DOUBLE)}} AS bar
            FROM read_parquet({files!r}, filename=true, union_by_name=true)
            JOIN ranks USING (filename)
        ), first AS (
            SELECT instrument_key, ts_ist, arg_min(bar, file_rank) AS b
            FROM src GROUP BY instrument_key, ts_ist
        )
        SELECT instrument_key, ts_ist AS ts, CAST(ts_ist AS DATE) AS session_date,
               b.open, b.high, b.low, b.close, b.volume, b.oi
        FROM first
        ORDER BY instrument_key, ts
    """, out / f"minute_bars/month={month}/data.parquet")


def build_futures(con, lake: Path, out: Path) -> int:
    files = _files(lake / "normalized/futures", "**/*.jsonl")
    if not files:
        return 0
    return _copy(con, f"""
        SELECT instrument_key, {IST_TS} AS ts, CAST({IST_TS} AS DATE) AS session_date,
               open, high, low, close, volume, oi, oi_change, roll
        FROM read_json({files!r}, format='newline_delimited', columns={FUTURES_COLUMNS})
        ORDER BY instrument_key, ts
    """, out / "futures_1m.parquet")


def build_options(con, lake: Path, out: Path) -> dict[str, int]:
    counts = {}
    for name, pattern, ts_col, ts_expr in (
        ("options_1m", "1minute/expiry=*.jsonl", "ts", IST_TS),
        ("options_daily", "expiry=*.jsonl", "session_date", "CAST(ts AS DATE)"),
    ):
        files = _files(lake / "normalized/options", pattern)
        if not files:
            continue
        counts[name] = _copy(con, f"""
            SELECT expiry, entry_date, spot_at_entry, instrument_key, trading_symbol, strike,
                   option_type, lot_size, {ts_expr} AS {ts_col}, open, high, low, close, volume
            FROM read_json({files!r}, format='newline_delimited', columns={OPTION_COLUMNS})
            ORDER BY expiry, instrument_key, {ts_col}
        """, out / f"{name}.parquet")
    return counts


def write_catalog(out: Path, lake: Path, master: Path) -> None:
    """lake.duckdb: views over the warehouse parquet plus small reference tables.

    Written to a temp name and swapped in, so a DuckDB UI holding the old file open
    never sees a half-built catalog."""
    target = out / "lake.duckdb"
    partial = out / "lake.duckdb.partial"
    partial.unlink(missing_ok=True)
    con = _connect(out, str(partial))

    if master.exists():
        con.execute(f"""CREATE TABLE instruments AS
            SELECT DISTINCT ON (instrument_key) instrument_key, symbol, segment, type, isin,
                   lot_size, tick_size, expiry, strike
            FROM (SELECT unnest(instruments, recursive := true)
                  FROM read_json_auto({_q(master)}, maximum_object_size=200000000))""")
    else:
        con.execute("CREATE TABLE instruments (instrument_key VARCHAR, symbol VARCHAR, segment VARCHAR,"
                    " type VARCHAR, isin VARCHAR, lot_size DOUBLE, tick_size DOUBLE, expiry VARCHAR,"
                    " strike DOUBLE)")

    views = {
        "daily_bars": "daily_bars.parquet",
        "minute_bars": "minute_bars/*/*.parquet",
        "futures_1m": "futures_1m.parquet",
        "options_1m": "options_1m.parquet",
        "options_daily": "options_daily.parquet",
    }
    for view, rel in views.items():
        if not list(out.glob(rel)):
            continue
        hive = ", hive_partitioning=true" if "*" in rel else ""
        # Options carry their own trading_symbol; everything else gets one from the master.
        join = "" if view.startswith("options") else " LEFT JOIN instruments i USING (instrument_key)"
        cols = "b.*" if view.startswith("options") else "b.*, i.symbol"
        con.execute(f"CREATE VIEW {view} AS SELECT {cols} FROM read_parquet({_q(out / rel)}{hive}) b{join}")

    ref = lake / "reference"
    for table, path in (
        ("earnings_events", ref / "earnings/earnings_events.jsonl"),
        ("insider_events", ref / "insider/insider_events.jsonl"),
        ("pit_entities", ref / "pit_panel/entities.jsonl"),
    ):
        if path.exists():
            con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_json_auto({_q(path)})")

    # One row per instrument per dataset: the "what is in the lake" answer.
    parts = []
    if (out / "daily_bars.parquet").exists():
        parts.append("SELECT 'daily' AS dataset, instrument_key, min(session_date) AS first_date,"
                     " max(session_date) AS last_date, count(*) AS bars, count(*) AS sessions"
                     " FROM daily_bars GROUP BY instrument_key")
    if list(out.glob("minute_bars/*/*.parquet")):
        parts.append("SELECT 'minute', instrument_key, min(session_date), max(session_date), count(*),"
                     " count(DISTINCT session_date) FROM minute_bars GROUP BY instrument_key")
    if parts:
        con.execute(f"""CREATE TABLE coverage AS
            SELECT c.*, i.symbol FROM ({' UNION ALL '.join(parts)}) c
            LEFT JOIN instruments i USING (instrument_key) ORDER BY dataset, instrument_key""")
    con.close()
    os.replace(partial, target)


def _build_into(lake: Path, out: Path, *, force: bool, log) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    con = _connect(out)
    counts: dict[str, int] = {}

    log("daily bars ...")
    counts["daily_bars"] = build_daily(con, lake, out)

    months = minute_months(lake)
    if months:
        check_minute_files_hold_their_month(con, lake)
    minute_rows = 0
    for i, month in enumerate(months):
        target = out / f"minute_bars/month={month}/data.parquet"
        # The newest month may still be growing, so it is always rebuilt.
        if target.exists() and not force and month != months[-1]:
            minute_rows += con.execute(f"SELECT count(*) FROM read_parquet({_q(target)})").fetchone()[0]
            continue
        t = time.time()
        month_con = _connect(out)  # fresh per month: nothing one month allocated outlives it
        try:
            n = build_minute_month(month_con, lake, out, month)
        finally:
            month_con.close()
        minute_rows += n
        log(f"minute {month}: {n:,} bars ({time.time() - t:.0f}s, {i + 1}/{len(months)})")
    counts["minute_bars"] = minute_rows

    log("futures / options ...")
    counts["futures_1m"] = build_futures(con, lake, out)
    counts.update(build_options(con, lake, out))
    con.close()

    shutil.rmtree(out / ".duckdb_tmp", ignore_errors=True)
    return counts


def build(lake: Path = LAKE, out: Path | None = None, *, force: bool = False,
          master: Path = INSTRUMENT_MASTER, log=print) -> dict:
    """Build beside the current warehouse; restore it if any step fails."""
    out = (out or lake / "warehouse").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}.stage-", dir=out.parent))
    backup = stage.with_name(stage.name + ".previous")
    started = time.time()
    try:
        if out.exists():
            shutil.copytree(out, stage, dirs_exist_ok=True, copy_function=os.link)
        counts = _build_into(lake, stage, force=force, log=log)
        if out.exists():
            os.replace(out, backup)
        try:
            os.replace(stage, out)
            # Views contain absolute parquet paths, so build the catalog only
            # after the directory has its final name. Roll back on any failure.
            log("catalog ...")
            write_catalog(out, lake, master)
            manifest = {"built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "seconds": round(time.time() - started), "lake": str(lake), "rows": counts}
            manifest_tmp = out / "_build.json.partial"
            manifest_tmp.write_text(json.dumps(manifest, indent=2) + "\n")
            os.replace(manifest_tmp, out / "_build.json")
        except Exception:
            if out.exists():
                os.replace(out, stage)
            if backup.exists():
                os.replace(backup, out)
            raise
        if backup.exists():
            try:
                shutil.rmtree(backup)
            except OSError as exc:
                log(f"warehouse backup cleanup failed: {exc}")
        return manifest
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def demo() -> None:
    """Self-check on a synthetic lake: every rule the module docstring states."""
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        lake = Path(tmp) / "lake"
        days = lake / "normalized/market_data/intraday_days_1/NSE_EQ_X"
        mins = lake / "normalized/market_data/intraday_minutes_1/NSE_EQ_X"

        def row(ts, c):
            return {"instrument_key": "NSE_EQ|X", "unit": "u", "interval": 1, "ts": ts,
                    "open": c, "high": c, "low": c, "close": c, "volume": 10, "oi": 0}

        (days / "date=1").mkdir(parents=True)
        (days / "date=2").mkdir(parents=True)
        # Same session stamped 09:15 by one decade chunk and 00:00 by the other.
        (days / "date=1/2015-09.jsonl").write_text(json.dumps(row("2020-01-02T09:15:00+05:30", 1.0)) + "\n")
        (days / "date=2/2025-09.jsonl").write_text(
            json.dumps(row("2020-01-02T00:00:00+05:30", 2.0)) + "\n"
            + json.dumps(row("2020-01-03T00:00:00+05:30", 3.0)) + "\n")
        con = duckdb.connect()
        for fetch, close in (("date=1", 10.0), ("date=2", 20.0)):
            (mins / fetch).mkdir(parents=True)
            rows = [row("2020-01-02T09:15:00+05:30", close)]
            if fetch == "date=2":
                rows.append(row("2020-01-02T09:16:00+05:30", 30.0))
            src = Path(tmp) / f"{fetch}.jsonl"
            src.write_text("".join(json.dumps(r) + "\n" for r in rows))
            con.execute(f"COPY (SELECT * FROM read_json({_q(src)}, columns={BAR_COLUMNS})) "
                        f"TO {_q(mins / fetch / '2020-01.parquet')} (FORMAT parquet)")

        out = Path(tmp) / "wh"
        quiet = {"master": Path(tmp) / "absent.json", "log": lambda *_: None}
        manifest = build(lake, out, **quiet)
        assert manifest["rows"] == {"daily_bars": 2, "minute_bars": 2, "futures_1m": 0}, manifest

        db = duckdb.connect(str(out / "lake.duckdb"), read_only=True)
        daily = db.execute("SELECT session_date::VARCHAR, close FROM daily_bars ORDER BY 1").fetchall()
        # 00:00 sorts before 09:15, so load_bars keeps the midnight stamp's bar.
        assert daily == [("2020-01-02", 2.0), ("2020-01-03", 3.0)], daily
        minute = db.execute("SELECT ts::VARCHAR, close FROM minute_bars ORDER BY ts").fetchall()
        # IST wall-clock, not UTC (03:45), and the earlier fetch folder wins the duplicate.
        assert minute == [("2020-01-02 09:15:00", 10.0), ("2020-01-02 09:16:00", 30.0)], minute
        assert db.execute("SELECT bars, sessions FROM coverage WHERE dataset='minute'").fetchone() == (2, 1)
        db.close()

        # A later-stage failure must leave the entire previous warehouse intact.
        before = {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
        src = Path(tmp) / "invalid-minute.jsonl"
        src.write_text(json.dumps(row("2020-01-02T09:16:00+00:00", 1.0)) + "\n")
        replacement = mins / "date=2/2020-01.replacement.parquet"
        con.execute(f"COPY (SELECT * FROM read_json({_q(src)}, columns={BAR_COLUMNS})) "
                    f"TO {_q(replacement)} (FORMAT parquet)")
        os.replace(replacement, mins / "date=2/2020-01.parquet")
        try:
            build(lake, out, force=True, **quiet)
        except duckdb.Error as exc:
            assert "non-IST timestamp" in str(exc), exc
        else:
            raise AssertionError("a UTC-stamped bar was accepted")
        assert before == {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
        assert not list(out.parent.glob(".wh.stage-*"))

        src.write_text(json.dumps(row("2020-01-02T09:16:00+05:30", 30.0)) + "\n")
        con.execute(f"COPY (SELECT * FROM read_json({_q(src)}, columns={BAR_COLUMNS})) "
                    f"TO {_q(replacement)} (FORMAT parquet)")
        os.replace(replacement, mins / "date=2/2020-01.parquet")
        with patch(__name__ + ".write_catalog", side_effect=RuntimeError("catalog failed")):
            try:
                build(lake, out, force=True, **quiet)
            except RuntimeError as exc:
                assert str(exc) == "catalog failed"
            else:
                raise AssertionError("catalog failure was ignored")
        assert before == {p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()}
    print("demo: ok")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--lake", type=Path, default=LAKE)
    p.add_argument("--out", type=Path, default=None, help="default: <lake>/warehouse")
    p.add_argument("--force", action="store_true", help="rebuild finished minute months too")
    p.add_argument("--demo", action="store_true", help="run the self-check and exit")
    p.add_argument("--ui", action="store_true",
                   help="open lake.duckdb READ-ONLY in the DuckDB browser UI (http://localhost:4213)")
    args = p.parse_args(argv)
    if args.demo:
        demo()
        return 0
    if args.ui:
        catalog = (args.out or args.lake / "warehouse") / "lake.duckdb"
        # The UI keeps its own notebook state in a writable database it attaches, so
        # the main connection must be writable; the lake itself is attached READ_ONLY.
        con = duckdb.connect()
        con.execute(f"ATTACH {_q(catalog)} AS lake (READ_ONLY); USE lake;")
        con.execute("INSTALL ui; LOAD ui; CALL start_ui_server()")
        print(f"DuckDB UI on http://localhost:4213 over {catalog} (read-only). Ctrl-C to stop.")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    print(json.dumps(build(args.lake, args.out, force=args.force), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
