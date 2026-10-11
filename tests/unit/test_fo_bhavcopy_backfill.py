import csv
import io
import zipfile
from datetime import date

from data.research.fo_bhavcopy_backfill import CUTOVER, build_panel, parse_index_futures, parse_legacy_date, raw_path, url_for
from data.research import fo_option_bhavcopy as options
from data.research.fo_option_bhavcopy import build_scope, parse_options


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


def test_option_parser_keeps_zero_volume_and_labels_legacy_atm_proxy():
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    rows = [dict(zip(header, values)) for values in [
        ["FUTIDX", "NIFTY", "31-Jan-2019", "0", "XX", "100", "100", "100", "100", "100", "1", "1", "1", "02-Jan-2019"],
        ["OPTIDX", "NIFTY", "31-Jan-2019", "100", "CE", "0", "0", "0", "5", "6", "0", "0", "1", "02-Jan-2019"],
        ["OPTSTK", "ABC", "31-Jan-2019", "50", "PE", "1", "2", "1", "2", "2", "3", "1", "4", "02-Jan-2019"],
    ]]
    records = parse_options(zipped(header, rows), date(2019, 1, 2))
    assert len(records) == 2
    assert records[0]["reported_volume"] == 0
    assert records[0]["underlying_reference_source"] == "nearest_future_close_proxy"
    assert records[0]["underlying_reference_price"] == 100
    assert records[1]["instrument"] == "stock"


def test_option_parser_preserves_historical_ca_code():
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    row = dict(zip(header, ["OPTSTK", "ABC", "31-Jan-2008", "50", "CA",
                            "1", "2", "1", "2", "2", "3", "1", "4", "02-Jan-2008"]))
    assert parse_options(zipped(header, [row]), date(2008, 1, 2))[0]["option_type"] == "CA"


def test_option_parser_accepts_2008_optiontype_header():
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTIONTYPE",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    row = dict(zip(header, ["OPTIDX", "NIFTY", "28-Feb-2008", "5000", "CE",
                            "1", "2", "1", "2", "2", "0", "0", "4", "05-Feb-2008"]))
    assert parse_options(zipped(header, [row]), date(2008, 2, 5))[0]["option_type"] == "CE"


def test_option_parser_rejects_missing_option_type_header():
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "TIMESTAMP"]
    row = dict(zip(header, ["OPTIDX", "NIFTY", "28-Feb-2008", "5000", "05-Feb-2008"]))
    try:
        parse_options(zipped(header, [row]), date(2008, 2, 5))
    except ValueError as error:
        assert "Missing option type column" in str(error)
    else:
        raise AssertionError("Missing option type header was accepted")


def test_legacy_two_digit_year_in_trade_and_expiry():
    assert parse_legacy_date("14-May-12") == date(2012, 5, 14)
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    row = dict(zip(header, ["OPTIDX", "NIFTY", "31-May-12", "5000", "CE",
                            "1", "2", "1", "2", "2", "0", "0", "4", "14-May-12"]))
    assert parse_options(zipped(header, [row]), date(2012, 5, 14))[0]["expiry"] == "2012-05-31"


def test_option_scope_marks_pre_calendar_archive_unverified(tmp_path):
    day = date(2008, 1, 2)
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    row = dict(zip(header, ["OPTIDX", "NIFTY", "31-Jan-2008", "100", "CE",
                            "1", "2", "1", "2", "2", "0", "0", "4", "02-Jan-2008"]))
    path = raw_path(tmp_path, day)
    path.parent.mkdir(parents=True)
    path.write_bytes(zipped(header, [row]))
    result = build_scope(day, day, tmp_path, tmp_path / "out", tmp_path / "scope.json")
    assert result["status"] == "CALENDAR_UNVERIFIED"
    assert result["sessions_outside_cash_calendar"] == 1
    assert result["years"]["2008"]["option_rows"] == 1
    assert result["years"]["2008"]["unique_contracts_by_underlying"]["NIFTY"] == 1


def test_option_acquire_quarantines_expired_contracts(tmp_path, monkeypatch):
    header = ["INSTRUMENT", "SYMBOL", "EXPIRY_DT", "STRIKE_PR", "OPTION_TYP",
              "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE_PR", "CONTRACTS",
              "VAL_INLAKH", "OPEN_INT", "TIMESTAMP"]
    def payload(day):
        row = dict(zip(header, ["OPTIDX", "NIFTY", "27-Nov-2008", "100", "CE",
                                "1", "2", "1", "2", "2", "0", "0", "4", day]))
        return zipped(header, [row])

    valid_day, bad_day = date(2008, 11, 27), date(2008, 11, 28)
    raw = raw_path(tmp_path, valid_day)
    raw.parent.mkdir(parents=True)
    raw.write_bytes(payload("27-Nov-2008"))
    monkeypatch.setattr(options, "fetch", lambda url: payload("28-Nov-2008"))
    result = options.acquire_missing(valid_day, bad_day, tmp_path, rps=1000)
    assert bad_day.isoformat() in result["quarantined_sessions"]
    assert options.quarantine_path(tmp_path, bad_day).exists()
    assert not raw_path(tmp_path, bad_day).exists()
    scope = build_scope(valid_day, bad_day, tmp_path, tmp_path / "out", tmp_path / "scope.json")
    assert scope["status"] == "PARTIAL_SOURCE"
    assert scope["quarantined_sessions"] == [bad_day.isoformat()]


def test_option_parser_normalizes_udiff_contract_and_rejects_wrong_day():
    header = ["FinInstrmTp", "TckrSymb", "XpryDt", "StrkPric", "OptnTp", "TradDt",
              "OpnPric", "HghPric", "LwPric", "ClsPric", "SttlmPric",
              "TtlTradgVol", "TtlTrfVal", "OpnIntrst", "NewBrdLotQty", "UndrlygPric"]
    row = dict(zip(header, ["IDO", "NIFTY", "2025-07-31", "25000.00", "CE", "2025-07-03",
                            "10", "11", "9", "10", "10", "2", "2000", "3", "75", "25005"]))
    records = parse_options(zipped(header, [row]), date(2025, 7, 3))
    assert records[0]["strike"] == 25000
    assert records[0]["board_lot_qty"] == "75"
    assert records[0]["underlying_reference_source"] == "reported_underlying_price"
    try:
        parse_options(zipped(header, [row]), date(2025, 7, 4))
    except ValueError:
        pass
    else:
        raise AssertionError("Wrong trade date was accepted")
