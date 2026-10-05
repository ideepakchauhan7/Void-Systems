#!/usr/bin/env python3
"""MFT-223: provision the Metabase "Option order book" dashboard over ClickHouse void_md.

Idempotent: re-running updates the database connection, the cards' SQL and the
dashboard layout in place (matched by name), never duplicates them.

* Metabase connects to ClickHouse as the read-only `metabase` user
  (infrastructure/ops/clickhouse/users.yaml, readonly=2), so no dashboard query can
  write or drop anything.
* Authentication is a Metabase API key you create (Admin settings -> Authentication
  -> API keys, group Administrators) and save, alone, in runtime/metabase/api_key
  (chmod 600; runtime/ is gitignored). This script reads it and never prints it.

    .venv/bin/python infrastructure/ops/scripts/metabase_option_book.py --check   # SQL only, no Metabase
    .venv/bin/python infrastructure/ops/scripts/metabase_option_book.py           # provision
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

METABASE = os.environ.get("METABASE_URL", "http://127.0.0.1:3000")
KEY_FILE = Path("runtime/metabase/api_key")
COLLECTION = "Option order book (MFT-223)"
DATABASE = "Option book (ClickHouse void_md)"
DB = "void_md"

# One book per contract-minute (its last), from the live-moneyness view, so busy
# minutes are not overweighted. Every card filters on {{days}}; the spread cards
# also on {{set_name}}.
BOOKS = """
    SELECT instrument_key AS k, toStartOfMinute(exch_ts) AS minute, any(set_name) AS set_name,
           any(option_type) AS option_type, any(lot_size) AS lot,
           argMax(bid_px, exch_ts) AS b_px, argMax(ask_px, exch_ts) AS a_px, argMax(ask_qty, exch_ts) AS a_qty,
           argMax(delta_bucket, exch_ts) AS delta_bucket, argMax(mode, exch_ts) AS mode,
           argMax(spot_age_ms, exch_ts) AS spot_age_ms
    FROM {db}.book_moneyness
    WHERE exch_ts >= now64() - INTERVAL {{days}} DAY
    GROUP BY k, minute"""
VALID = "length(b_px) > 0 AND b_px[1] > 0 AND a_px[1] > b_px[1] AND spot_age_ms BETWEEN 0 AND 5000"
HALF = "(a_px[1] - b_px[1]) / (a_px[1] + b_px[1]) * 1e4"     # half-spread, bps of mid


def fill(n: str) -> str:
    """Cost of buying n lots through the ask levels, bps of mid (NULL if too thin)."""
    return (f"if(arraySum(a_qty) >= {n} * lot, (arraySum(arrayMap((p, c, q) -> p * greatest(0, least(toInt64(q), "
            f"{n} * toInt64(lot) - (toInt64(c) - toInt64(q)))), a_px, arrayCumSum(a_qty), a_qty)) / ({n} * lot) "
            f"- (a_px[1] + b_px[1]) / 2) / ((a_px[1] + b_px[1]) / 2) * 1e4, NULL)")


CARDS = [
    {
        "name": "Spread by moneyness (live delta bucket)",
        "description": "Median half-spread, bps of premium, by Upstox delta bucket; calls and puts never pooled. "
                       "Every option study so far assumed 102.7.",
        "display": "bar",
        "settings": {"graph.dimensions": ["delta_bucket", "option_type"], "graph.metrics": ["median_half_spread_bps"],
                     "graph.y_axis.title_text": "half-spread, bps of premium"},
        "sql": f"""WITH books AS ({BOOKS})
SELECT delta_bucket, option_type, round(quantile(0.5)({HALF}), 2) AS median_half_spread_bps,
       round(quantile(0.25)({HALF}), 2) AS p25, round(quantile(0.75)({HALF}), 2) AS p75, count() AS minutes
FROM books WHERE {VALID} AND set_name = {{{{set_name}}}}
GROUP BY delta_bucket, option_type ORDER BY delta_bucket, option_type""",
        "tags": ["days", "set_name"],
        "size": (12, 7),
    },
    {
        "name": "ATM spread through the day",
        "description": "Median ATM (delta 0.375-0.65) half-spread per 5 minutes of the session, by set.",
        "display": "line",
        "settings": {"graph.dimensions": ["time_of_day", "set_name"], "graph.metrics": ["median_half_spread_bps"],
                     "graph.y_axis.title_text": "half-spread, bps of premium"},
        "sql": f"""WITH books AS ({BOOKS})
SELECT formatDateTime(toStartOfFiveMinutes(minute), '%H:%i') AS time_of_day, set_name,
       round(quantile(0.5)({HALF}), 2) AS median_half_spread_bps, count() AS minutes
FROM books WHERE {VALID} AND delta_bucket = '3_ATM_0.50'
GROUP BY time_of_day, set_name ORDER BY time_of_day, set_name""",
        "tags": ["days"],
        "size": (12, 7),
    },
    {
        "name": "Fill cost vs order size (ATM, 30-level book)",
        "description": "Median cost of buying N lots by walking the ask side, bps of mid, ATM keys in full_d30.",
        "display": "line",
        "settings": {"graph.dimensions": ["lots", "set_name"], "graph.metrics": ["median_cost_bps"],
                     "graph.x_axis.scale": "ordinal", "graph.y_axis.title_text": "cost vs mid, bps of premium"},
        "sql": f"""WITH books AS ({BOOKS})
SELECT lots, set_name, round(quantile(0.5)(cost), 2) AS median_cost_bps, count() AS minutes
FROM (SELECT set_name, arrayJoin([1, 2, 3, 5, 8, 13, 20, 30]) AS lots, a_px, a_qty, b_px, lot,
             {fill('lots')} AS cost
      FROM books WHERE {VALID} AND delta_bucket = '3_ATM_0.50' AND mode = 'full_d30')
WHERE cost IS NOT NULL GROUP BY lots, set_name ORDER BY lots, set_name""",
        "tags": ["days"],
        "size": (12, 7),
    },
    {
        "name": "Recorder health: ticks and live keys per minute",
        "description": "Rows written and distinct keys ticking per minute. A dip to zero inside 09:15-15:40 is a gap.",
        "display": "line",
        "settings": {"graph.dimensions": ["minute"], "graph.metrics": ["ticks", "keys_live"],
                     "graph.series_order_dimension": None},
        "sql": f"""SELECT toStartOfMinute(exch_ts) AS minute, count() AS ticks, uniqExact(instrument_key) AS keys_live
FROM {DB}.book_ticks WHERE exch_ts >= now64() - INTERVAL {{{{days}}}} DAY
GROUP BY minute ORDER BY minute""",
        "tags": ["days"],
        "size": (12, 6),
    },
    {
        "name": "ATM books now (latest top of book)",
        "description": "For each index set, the strike nearest live spot: latest bid/ask, spread and depth. "
                       "Set the dashboard to auto-refresh (1 minute) during the session.",
        "display": "table",
        "settings": {},
        "sql": f"""WITH spot AS (SELECT underlying, argMax(ltp, exch_ts) AS s FROM {DB}.book_ticks
              WHERE option_type = 'INDEX' AND exch_ts > now64() - INTERVAL 1 DAY GROUP BY underlying),
     atm AS (SELECT sub.set_name, sub.option_type, argMin(sub.instrument_key, abs(sub.strike - spot.s)) AS k,
                    argMin(sub.strike, abs(sub.strike - spot.s)) AS strike, any(spot.s) AS spot
             FROM {DB}.subscriptions AS sub FINAL JOIN spot ON spot.underlying = sub.underlying
             WHERE sub.day = (SELECT max(day) FROM {DB}.subscriptions)
               AND sub.set_name IN ('nifty_weekly', 'nifty_monthly', 'banknifty_monthly')
             GROUP BY sub.set_name, sub.option_type)
SELECT atm.set_name, atm.option_type, atm.strike, round(atm.spot, 2) AS spot, b.at, b.bid, b.ask,
       round((b.ask - b.bid) / (b.ask + b.bid) * 1e4, 2) AS half_spread_bps, b.levels, b.mode
FROM atm JOIN (SELECT instrument_key, max(exch_ts) AS at, argMax(bid_px[1], exch_ts) AS bid,
                      argMax(ask_px[1], exch_ts) AS ask, argMax(length(bid_px), exch_ts) AS levels,
                      argMax(mode, exch_ts) AS mode
               FROM {DB}.book_ticks WHERE exch_ts > now64() - INTERVAL 1 DAY GROUP BY instrument_key) AS b
  ON b.instrument_key = atm.k
ORDER BY atm.set_name, atm.option_type""",
        "tags": [],
        "size": (12, 6),
    },
    {
        "name": "Recorder events",
        "description": "start, connect, disconnect, recenter, depth_follow, stop, auth_refused, db errors.",
        "display": "table",
        "settings": {},
        "sql": f"""SELECT at, event, detail FROM {DB}.recorder_runs
WHERE at >= now64() - INTERVAL {{{{days}}}} DAY ORDER BY at DESC LIMIT 200""",
        "tags": ["days"],
        "size": (12, 6),
    },
]
for card in CARDS:
    card["sql"] = card["sql"].replace("{db}", DB)

TAG_DEFS = {
    "days": {"type": "number", "display-name": "Days", "default": "5", "required": True},
    "set_name": {"type": "text", "display-name": "Contract set", "default": "nifty_weekly", "required": True},
}


def substituted(sql: str, db: str = DB) -> str:
    """The card's SQL with its Metabase variables filled in by their defaults, for --check."""
    return (sql.replace("{{days}}", TAG_DEFS["days"]["default"])
               .replace("{{set_name}}", f"'{TAG_DEFS['set_name']['default']}'")
               .replace(f"{DB}.", f"{db}."))


def check(db: str) -> int:
    """Run every card's SQL directly against ClickHouse as the read-only user."""
    import clickhouse_connect
    client = clickhouse_connect.get_client(host="127.0.0.1", port=8123, username="metabase", password="")
    failures = 0
    for card in CARDS:
        try:
            result = client.query(substituted(card["sql"], db))
            print(f"ok    {card['name']}: {len(result.result_rows)} rows {list(result.column_names)}")
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"FAIL  {card['name']}: {str(error)[:300]}")
    return 1 if failures else 0


class Metabase:
    def __init__(self, key: str):
        self.key = key

    def call(self, method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(f"{METABASE}/api{path}", method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={"x-api-key": self.key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode()
                return json.loads(text) if text else None
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {path}: HTTP {error.code} {error.read()[:300]!r}") from None


def tags_for(card: dict) -> dict:
    return {name: {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"mft223/{card['name']}/{name}")), "name": name,
                   **TAG_DEFS[name]} for name in card["tags"]}


def provision() -> int:
    if not KEY_FILE.exists():
        print(f"no API key: create one in Metabase (Admin settings -> Authentication -> API keys, "
              f"group Administrators) and save it alone in {KEY_FILE} (chmod 600).", file=sys.stderr)
        return 2
    mb = Metabase(KEY_FILE.read_text().strip())
    details = {"host": "127.0.0.1", "port": 8123, "user": "metabase", "password": "",
               "enable-multiple-db": False, "dbname": DB, "ssl": False}
    databases = mb.call("GET", "/database")
    databases = databases.get("data", databases) if isinstance(databases, dict) else databases
    database = next((d for d in databases if d["name"] == DATABASE), None)
    if database is None:
        database = mb.call("POST", "/database", {"engine": "clickhouse", "name": DATABASE, "details": details})
        print(f"database created: {DATABASE} (id {database['id']})")
    else:
        mb.call("PUT", f"/database/{database['id']}", {"engine": "clickhouse", "details": details})
        print(f"database updated: {DATABASE} (id {database['id']})")

    collections = mb.call("GET", "/collection")
    collection = next((c for c in collections if c.get("name") == COLLECTION and not c.get("archived")), None)
    if collection is None:
        try:
            collection = mb.call("POST", "/collection", {"name": COLLECTION, "color": "#509EE3"})
        except RuntimeError as error:
            # Seen 2026-10-05 on Metabase 0.63.18.1: its app DB's PERMISSIONS id sequence lags the
            # table, so every new collection fails with a primary-key clash. Never edit Metabase's
            # app DB from here; fall back to the root collection ("Our analytics").
            print(f"collection not created ({str(error)[:120]}...); using 'Our analytics'")
            collection = {"id": "root"}
    items = mb.call("GET", f"/collection/{collection['id']}/items")
    items = items.get("data", items) if isinstance(items, dict) else items
    existing = {i["name"]: i for i in items}

    placed, row = [], 0
    for index, card in enumerate(CARDS):
        body = {"name": card["name"], "description": card["description"], "display": card["display"],
                "visualization_settings": card["settings"],
                "collection_id": None if collection["id"] == "root" else collection["id"],
                "dataset_query": {"type": "native", "database": database["id"],
                                  "native": {"query": card["sql"], "template-tags": tags_for(card)}}}
        found = existing.get(card["name"])
        saved = (mb.call("PUT", f"/card/{found['id']}", body) if found and found.get("model") == "card"
                 else mb.call("POST", "/card", body))
        width, height = card["size"]
        col = 0 if index % 2 == 0 else 12
        placed.append({"id": -(index + 1), "card_id": saved["id"], "row": row, "col": col,
                       "size_x": width, "size_y": height, "parameter_mappings": [], "visualization_settings": {}})
        if col == 12:
            row += height
        print(f"card {'updated' if found else 'created'}: {card['name']} (id {saved['id']})")

    dashboard = existing.get("Option order book")
    if not dashboard or dashboard.get("model") != "dashboard":
        dashboard = mb.call("POST", "/dashboard", {"name": "Option order book",
                                                   "collection_id": None if collection["id"] == "root"
                                                   else collection["id"],
                                                   "description": "MFT-223 recorder: spreads by live moneyness, "
                                                                  "through the day, fill cost vs size, health."})
    mb.call("PUT", f"/dashboard/{dashboard['id']}", {"dashcards": placed})
    print(f"dashboard: {METABASE}/dashboard/{dashboard['id']}#refresh=60")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="run every card's SQL against ClickHouse only")
    parser.add_argument("--db", default=DB, help="database for --check (e.g. a throwaway test database)")
    args = parser.parse_args()
    return check(args.db) if args.check else provision()


if __name__ == "__main__":
    raise SystemExit(main())
