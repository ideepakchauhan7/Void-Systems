from __future__ import annotations

import io
import zipfile
from datetime import date

import numpy as np
import pandas as pd

from data.research.bhavcopy_backfill import (
    DEFAULT_SERIES,
    UDIFF_FROM,
    build_notional_panel,
    derive_holiday_calendar,
    holiday_path,
    legacy_url,
    parse,
    raw_path,
    save_holiday_calendar,
    save_panel,
    stored_days,
    udiff_url,
    url_for,
    weekdays,
)

LEGACY_HEADER = ("SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,"
                 "TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,")
UDIFF_HEADER = ("TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,"
                "XpryDt,FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,"
                "LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,"
                "ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,"
                "Rmks,Rsvd01,Rsvd02,Rsvd03,Rsvd04,")


def zipped(lines: list[str], name: str = "bhav.csv") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, "\n".join(lines))
    return buffer.getvalue()


def legacy_file(rows: list[str]) -> bytes:
    return zipped([LEGACY_HEADER] + rows)


def udiff_file(rows: list[str]) -> bytes:
    return zipped([UDIFF_HEADER] + rows)


LEGACY_ROW = ("RELIANCE,EQ,1000,1010,990,1005,1004,998,50000,50250000,"
              "01-APR-2016,370,INE002A01018,")
UDIFF_ROW = ("2024-01-02,2024-01-02,CM,NSE,STK,2885,INE002A01018,RELIANCE,EQ,,,,,"
             "RELIANCE INDUSTRIES,1000.00,1010.00,990.00,1005.00,1004.00,998.00,,,,,"
             "50000,50250000.00,370,F1,1,,,,,,")


# --------------------------------------------------------------------------
# both formats yield the same facts
# --------------------------------------------------------------------------


def test_the_legacy_format_parses() -> None:
    rows = parse(legacy_file([LEGACY_ROW]), date(2016, 4, 1))
    assert len(rows) == 1
    assert rows[0]["isin"] == "INE002A01018"
    assert rows[0]["symbol"] == "RELIANCE"
    assert rows[0]["close"] == 1005.0
    assert rows[0]["turnover"] == 50_250_000.0


def test_the_udiff_format_parses() -> None:
    rows = parse(udiff_file([UDIFF_ROW]), date(2024, 1, 2))
    assert len(rows) == 1
    assert rows[0]["isin"] == "INE002A01018"
    assert rows[0]["close"] == 1005.0
    assert rows[0]["turnover"] == 50_250_000.0


def test_the_two_formats_agree_on_the_same_day() -> None:
    """NSE changed the file layout mid-2024. If the two disagreed, every study
    spanning the cutover would carry a discontinuity nothing announced."""
    old = parse(legacy_file([LEGACY_ROW]), date(2024, 6, 3))[0]
    new = parse(udiff_file([UDIFF_ROW]), date(2024, 6, 3))[0]
    for field in ("isin", "symbol", "open", "high", "low", "close", "volume", "turnover"):
        assert old[field] == new[field], field


# --------------------------------------------------------------------------
# what gets kept
# --------------------------------------------------------------------------


def test_only_the_requested_series_is_kept() -> None:
    """BE is trade-to-trade: a real company under surveillance restrictions that
    forbid intraday netting, so a strategy cannot trade it the way it trades EQ."""
    be = LEGACY_ROW.replace(",EQ,", ",BE,")
    assert parse(legacy_file([LEGACY_ROW, be]), date(2016, 4, 1)) != []
    assert len(parse(legacy_file([LEGACY_ROW, be]), date(2016, 4, 1))) == 1
    assert len(parse(legacy_file([LEGACY_ROW, be]), date(2016, 4, 1), ("EQ", "BE"))) == 2


def test_non_stock_instruments_are_excluded_from_udiff() -> None:
    """Sovereign gold bonds trade in the same file and are not equities."""
    bond = UDIFF_ROW.replace(",STK,", ",GB,")
    assert parse(udiff_file([bond]), date(2024, 1, 2)) == []


def test_a_row_without_an_isin_is_dropped() -> None:
    """ISIN is the only stable join key; a row without one cannot be attached to
    anything."""
    blank = LEGACY_ROW.replace(",INE002A01018,", ",,")
    assert parse(legacy_file([blank]), date(2016, 4, 1)) == []


def test_unparseable_numbers_become_nan_rather_than_zero() -> None:
    """A zero close is a price; a missing one is not. Coercing to zero is how a
    -100% return gets invented."""
    broken = LEGACY_ROW.replace(",1000,", ",-,")
    rows = parse(legacy_file([broken]), date(2016, 4, 1))
    assert len(rows) == 1 and np.isnan(rows[0]["open"])


def test_an_empty_file_yields_no_rows() -> None:
    assert parse(zipped([LEGACY_HEADER]), date(2016, 4, 1)) == []


# --------------------------------------------------------------------------
# the URL and calendar rules
# --------------------------------------------------------------------------


def test_the_format_cutover_sits_inside_the_overlap() -> None:
    """Legacy answers through ~2024-07 and UDiFF from 2024-01, so switching at the
    start of UDiFF coverage lands where either would work rather than at an edge
    where neither might."""
    assert url_for(date(2023, 12, 29)) == legacy_url(date(2023, 12, 29))
    assert url_for(UDIFF_FROM) == udiff_url(UDIFF_FROM)


def test_the_legacy_url_uses_nses_month_abbreviation() -> None:
    assert "2016/APR/cm01APR2016bhav.csv.zip" in legacy_url(date(2016, 4, 1))


def test_the_udiff_url_uses_a_plain_date_stamp() -> None:
    assert "BhavCopy_NSE_CM_0_0_0_20240102_F_0000.csv.zip" in udiff_url(date(2024, 1, 2))


def test_weekends_are_never_requested() -> None:
    days = list(weekdays(date(2024, 1, 1), date(2024, 1, 14)))
    assert all(d.weekday() < 5 for d in days)
    assert len(days) == 10


def test_cached_and_holiday_paths_are_distinct() -> None:
    """A holiday marker must not be mistaken for a fetched session, or a rerun
    would re-request every closed day forever."""
    root = "/tmp/x"
    assert raw_path(__import__("pathlib").Path(root), date(2024, 1, 2)) != \
        holiday_path(__import__("pathlib").Path(root), date(2024, 1, 2))


# --------------------------------------------------------------------------
# the panel
# --------------------------------------------------------------------------


def write_day(root, day: date, rows: list[str], udiff: bool = False) -> None:
    path = raw_path(root, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(udiff_file(rows) if udiff else legacy_file(rows))


def test_the_panel_is_named_to_match_the_candle_lake(tmp_path) -> None:
    """Columns must be interchangeable with liquid_universe's own panel, or the
    survivorship-free universe cannot be swapped in."""
    write_day(tmp_path, date(2016, 4, 1), [LEGACY_ROW])
    panel = build_notional_panel(tmp_path)
    assert list(panel.columns) == ["NSE_EQ_INE002A01018"]


def test_the_panel_holds_turnover_not_price_times_volume(tmp_path) -> None:
    """NSE's reported turnover is the true value exchanged and, unlike a price,
    needs no corporate-action adjustment -- rupees are rupees whatever the share
    count. Recomputing it from close x volume would reintroduce the problem."""
    write_day(tmp_path, date(2016, 4, 1), [LEGACY_ROW])
    panel = build_notional_panel(tmp_path)
    assert panel.iloc[0, 0] == 50_250_000.0        # not 1005 * 50000 = 50,250,000
    assert panel.iloc[0, 0] != 1005.0 * 50_000.0 - 1


def test_a_name_that_did_not_trade_is_nan_not_zero(tmp_path) -> None:
    """The distinction between "did not trade" and "traded nothing" is exactly
    what the traded-fraction filter reads."""
    other = LEGACY_ROW.replace("RELIANCE", "INFY").replace("INE002A01018", "INE009A01021")
    write_day(tmp_path, date(2016, 4, 1), [LEGACY_ROW])
    write_day(tmp_path, date(2016, 4, 4), [LEGACY_ROW, other])
    panel = build_notional_panel(tmp_path)
    assert np.isnan(panel.loc[pd.Timestamp("2016-04-01"), "NSE_EQ_INE009A01021"])


def test_a_delisted_name_simply_stops_appearing(tmp_path) -> None:
    """The whole point. A company present early and absent later is what the
    candle lake, built from today's instrument master, can never show."""
    dead = LEGACY_ROW.replace("RELIANCE", "GONE").replace("INE002A01018", "INE999Z01011")
    write_day(tmp_path, date(2016, 4, 1), [LEGACY_ROW, dead])
    write_day(tmp_path, date(2016, 4, 4), [LEGACY_ROW])
    panel = build_notional_panel(tmp_path)
    column = panel["NSE_EQ_INE999Z01011"]
    assert column.notna().sum() == 1
    assert np.isnan(column.loc[pd.Timestamp("2016-04-04")])


def test_zero_turnover_rows_do_not_enter_the_panel(tmp_path) -> None:
    idle = LEGACY_ROW.replace(",50000,50250000,", ",0,0,")
    write_day(tmp_path, date(2016, 4, 1), [idle])
    assert build_notional_panel(tmp_path).empty


def test_days_come_back_in_order(tmp_path) -> None:
    for day in (date(2016, 4, 4), date(2016, 4, 1), date(2016, 4, 5)):
        write_day(tmp_path, day, [LEGACY_ROW])
    assert stored_days(tmp_path) == [date(2016, 4, 1), date(2016, 4, 4), date(2016, 4, 5)]


def test_the_panel_round_trips_through_the_shared_npz_layout(tmp_path) -> None:
    """It must load with liquid_universe.load_panel, or it is not a drop-in."""
    from data.research.liquid_universe import load_panel

    write_day(tmp_path, date(2016, 4, 1), [LEGACY_ROW])
    panel = build_notional_panel(tmp_path)
    path = save_panel(panel, tmp_path / "panel.npz")
    restored = load_panel(path)
    assert list(restored.columns) == list(panel.columns)
    assert restored.index[0] == panel.index[0]
    assert restored.iloc[0, 0] == panel.iloc[0, 0]


def test_an_empty_archive_yields_an_empty_panel(tmp_path) -> None:
    assert build_notional_panel(tmp_path).empty


def test_derive_holiday_calendar_identifies_missing_weekdays_and_markers(tmp_path) -> None:
    # Trading days: Mon 2024-01-22, Wed 2024-01-24, Thu 2024-01-25, Mon 2024-01-29
    write_day(tmp_path, date(2024, 1, 22), [UDIFF_ROW], udiff=True)
    write_day(tmp_path, date(2024, 1, 24), [UDIFF_ROW], udiff=True)
    write_day(tmp_path, date(2024, 1, 25), [UDIFF_ROW], udiff=True)
    write_day(tmp_path, date(2024, 1, 29), [UDIFF_ROW], udiff=True)

    # Marker on Tue 2024-01-23, nothing for Fri 2024-01-26 (Republic Day)
    marker = holiday_path(tmp_path, date(2024, 1, 23))
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")

    calendar = derive_holiday_calendar(tmp_path)
    assert calendar["total_trading_days"] == 4
    assert calendar["total_holidays"] == 2
    assert calendar["holidays"] == ["2024-01-23", "2024-01-26"]


def test_holiday_calendar_save_and_round_trip(tmp_path) -> None:
    import json
    dummy = {
        "source": "nse_bhavcopy_archive",
        "start_date": "2024-01-01",
        "end_date": "2024-01-31",
        "total_trading_days": 20,
        "total_holidays": 2,
        "holidays": ["2024-01-22", "2024-01-26"],
    }
    out_path = tmp_path / "nse_holidays.json"
    save_holiday_calendar(dummy, out_path)
    assert out_path.exists()
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded == dummy


def test_empty_archive_returns_empty_holiday_calendar(tmp_path) -> None:
    calendar = derive_holiday_calendar(tmp_path)
    assert calendar["total_holidays"] == 0
    assert calendar["holidays"] == []


def test_announced_holidays_extend_the_calendar_past_the_archive(tmp_path) -> None:
    # 2026-09-28: the derived file ended 2026-09-04, so the engine's session manager read
    # 2026-10-02 (Gandhi Jayanti) as a trading day. The archive cannot know a future holiday.
    import json

    from data.research.bhavcopy_backfill import ANNOUNCED_HOLIDAYS, DEFAULT_CALENDAR_OUT, merge_announced_holidays

    derived = {"end_date": "2026-09-04", "total_holidays": 1, "holidays": ["2026-08-15"]}
    announced = tmp_path / "announced.json"
    announced.write_text(json.dumps({"announced_through": "2026-12-31", "source": "nse",
                                     "holidays": ["2026-08-14", "2026-10-02", "2026-12-25"]}))
    merged = merge_announced_holidays(derived, announced)
    # a past announced date never overrides what the archive measured
    assert merged["holidays"] == ["2026-08-15", "2026-10-02", "2026-12-25"]
    assert merged["end_date"] == "2026-09-04" and merged["announced_through"] == "2026-12-31"
    assert merge_announced_holidays(derived, tmp_path / "missing.json") == derived

    real = json.loads(ANNOUNCED_HOLIDAYS.read_text())  # the tracked list: weekdays, sorted, current
    assert real["holidays"] == sorted(real["holidays"]) and "2026-10-02" in real["holidays"]
    assert all(date.fromisoformat(h).weekday() < 5 for h in real["holidays"])
    engine_file = json.loads(DEFAULT_CALENDAR_OUT.read_text())
    assert "2026-10-02" in engine_file["holidays"]  # the file the engine reads has it


def test_each_row_names_its_series_and_the_panel_prefers_eq_on_a_double_print(tmp_path) -> None:
    """MFT-199: a held name moved to BE keeps a price. The panel can load every
    series a delivery book can hold; on a day a name prints in two, EQ wins, and
    the default still loads EQ only, so the panel built to date is unchanged."""
    from data.research.bhavcopy_backfill import TRADABLE_SERIES
    from data.research.pit_panel import load_frame

    be_only = LEGACY_ROW.replace("RELIANCE,EQ,", "SURVEIL,BE,").replace("INE002A01018", "INE999Z01011")
    be_dup = LEGACY_ROW.replace(",EQ,", ",BE,").replace(",1005,", ",1.5,")
    day = date(2016, 4, 1)
    assert [r["series"] for r in parse(legacy_file([LEGACY_ROW, be_only]), day, TRADABLE_SERIES)] == ["EQ", "BE"]

    write_day(tmp_path, day, [be_dup, LEGACY_ROW, be_only])
    eq_only = load_frame(tmp_path)
    assert list(eq_only["isin"]) == ["INE002A01018"]
    every = load_frame(tmp_path, TRADABLE_SERIES).set_index("isin")
    assert sorted(every.index) == ["INE002A01018", "INE999Z01011"]
    assert every.loc["INE002A01018", "series"] == "EQ" and every.loc["INE002A01018", "close"] == 1005.0


def test_a_404_marks_a_holiday_only_when_announced_or_long_past(tmp_path, monkeypatch) -> None:
    """MFT-235: an unpublished session must stay fetchable, never become a holiday."""
    import json as _json
    from datetime import date

    from data.research import bhavcopy_backfill as bb

    announced = tmp_path / "announced.json"
    # 2026-10-01 announced here (not in NSE's real list) proves the patched file is read.
    announced.write_text(_json.dumps({"holidays": ["2026-10-01"], "announced_through": "2026-12-31"}))
    monkeypatch.setattr(bb, "ANNOUNCED_HOLIDAYS", announced)
    monkeypatch.setattr(bb, "fetch", lambda url, **_: None)
    days = [date(2026, 9, 29), date(2026, 10, 1), date(2026, 10, 2)]
    bb.backfill(days, root=tmp_path, rps=0, today=date(2026, 10, 1))
    assert [d for d in days if bb.holiday_path(tmp_path, d).exists()] == [date(2026, 10, 1)]
    assert bb.confirmed_closed(date(2015, 9, 17), date(2026, 10, 6), announced)  # pre-horizon, long past
    assert not bb.confirmed_closed(date(2026, 9, 29), date(2027, 1, 30), announced)  # inside, unannounced
