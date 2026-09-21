import csv
import io
import zipfile
from datetime import date

from data.research.fo_bhavcopy_backfill import CUTOVER, build_panel, parse_index_futures, raw_path, url_for


def zipped(header, rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=header)
    writer.writeheader(); writer.writerows(rows)
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("fo.csv", stream.getvalue())
    return payload.getvalue()


def legacy(day=date(2019, 1, 2)):
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "OPEN", "HIGH", "LOW", "CLOSE",
              "SETTLE_PR", "CONTRACTS", "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    rows = []
    for symbol in ("NIFTY", "BANKNIFTY"):
        for expiry, close in (("31-Jan-2019", "100"), ("28-Feb-2019", "101"), ("28-Mar-2019", "102")):
            rows.append(dict(zip(header, ["FUTIDX", symbol, expiry, "99", "103", "98", close,
                                                close, "10", "2", "20", day.strftime("%d-%b-%Y").upper()])))
    return zipped(header, rows)


def test_cutover_and_legacy_normalization():
    assert "historical/DERIVATIVES" in url_for(CUTOVER.replace(day=5))
    assert "BhavCopy_NSE_FO" in url_for(CUTOVER)
    rows = parse_index_futures(legacy(), date(2019, 1, 2))
    assert len(rows) == 6
    assert [row["expiry_rank"] for row in rows if row["symbol"] == "NIFTY"] == [1, 2, 3]
    assert rows[0]["turnover_rupees"] == 200_000


def test_panel_refuses_missing_sessions_and_writes_complete_manifest(tmp_path):
    days = [date(2019, 1, 2), date(2019, 1, 3)]
    target = raw_path(tmp_path, days[0]); target.parent.mkdir(parents=True); target.write_bytes(legacy(days[0]))
    try:
        build_panel(days, tmp_path, tmp_path / "panel.csv", tmp_path / "manifest.json")
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("Missing required session was accepted")
    target = raw_path(tmp_path, days[1]); target.write_bytes(legacy(days[1]))
    manifest = build_panel(days, tmp_path, tmp_path / "panel.csv", tmp_path / "manifest.json")
    assert manifest["status"] == "SOURCE_COMPLETE" and manifest["contract_rows"] == 12
    assert manifest["promotion_allowed"] is False
