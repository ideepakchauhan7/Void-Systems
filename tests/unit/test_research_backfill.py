from __future__ import annotations

from datetime import date
from pathlib import Path

from data.research.backfill import (
    BackfillResult,
    BackfillState,
    build_sentiment_feature_snapshot,
    derive_fii_derivative_summaries,
    extract_pib_trade_release_index,
    extract_release_index,
    iter_windows,
    parse_bse_mobile_display,
    parse_bse_mobile_filings,
    parse_csv_records,
    parse_eia_brent_daily,
    parse_ibja_gold_rates,
    parse_rbi_gsec_yields,
    parse_rbi_repo_rate,
    parse_rbi_usd_inr,
    parse_rss_items,
)


SAMPLE_PARTICIPANT_CSV = """Participant wise Open Interest
Client Type,Future Index Long,Future Index Short,Option Index Call Long,Option Index Call Short,Option Index Put Long,Option Index Put Short
FII,100,40,70,25,20,10
PRO,10,15,9,4,6,3
"""


def test_parse_fii_derivatives_and_derive_ratios() -> None:
    rows = parse_csv_records(
        SAMPLE_PARTICIPANT_CSV,
        trade_day=date(2026, 5, 12),
        report_kind="participant_oi",
        source_url="https://example.invalid/report.csv",
    )
    assert len(rows) == 2
    summary = derive_fii_derivative_summaries(rows, "2026-05-12")
    assert len(summary) == 1
    assert summary[0]["fii_index_futures_net"] == 60.0
    assert summary[0]["fii_options_net"] == 55.0
    assert summary[0]["fii_long_short_ratio"] == 2.53333333


def test_backfill_windows_and_state_resume(tmp_path: Path) -> None:
    windows = list(iter_windows(date(2026, 1, 1), date(2026, 2, 5), days=31))
    assert windows == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 5)),
    ]
    state = BackfillState(tmp_path / "backfill.sqlite")
    result = BackfillResult("dataset/x", "2026-01-01", "2026-01-31", "OK", 10, "path")
    state.record(result)
    assert state.completed("dataset/x", date(2026, 1, 1), date(2026, 1, 31))


def test_fii_summary_handles_empty_short_side() -> None:
    summary = derive_fii_derivative_summaries(
        [
            {
                "client_type": "FII",
                "report_kind": "participant_oi",
                "future_index_long": 10,
                "future_index_short": 0,
                "option_index_call_long": 5,
                "option_index_call_short": 0,
            }
        ],
        "2026-05-12",
    )
    assert summary[0]["fii_long_short_ratio"] is None


def test_parse_rbi_snapshot_fields() -> None:
    text = """
    <div>Policy Repo Rate : 5.50%</div>
    <div>INR / 1 USD : 84.1250</div>
    <div>7.18% GS 2033 : 6.91%</div>
    <div>7.26% GS 2032 : 6.88%</div>
    """
    assert parse_rbi_repo_rate(text) == 5.5
    assert parse_rbi_usd_inr(text) == 84.125
    assert parse_rbi_gsec_yields(text) == [
        ("7.18% GS 2033", 6.91),
        ("7.26% GS 2032", 6.88),
    ]


def test_parse_macro_rss_and_release_discovery() -> None:
    rss = """
    <rss>
      <channel>
        <item>
          <title>Minutes of the Monetary Policy Committee</title>
          <description>Policy discussion summary</description>
          <link>https://example.invalid/rbi/minutes</link>
          <pubDate>Tue, 12 May 2026 10:00:00 GMT</pubDate>
        </item>
      </channel>
    </rss>
    """
    rows = parse_rss_items(
        rss,
        dataset="macro/rbi_policy",
        source_url="https://example.invalid/rss",
        start=date(2026, 5, 1),
        end=date(2026, 5, 12),
    )
    assert len(rows) == 1
    assert rows[0]["title"] == "Minutes of the Monetary Policy Committee"
    assert rows[0]["window_start"] == "2026-05-01"

    atom = """
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>CPI for all items rises 0.6% in April</title>
        <link rel="alternate" href="https://example.invalid/cpi"/>
        <content>Headline inflation release</content>
        <published>2026-05-12T08:30:00Z</published>
      </entry>
    </feed>
    """
    atom_rows = parse_rss_items(
        atom,
        dataset="macro/us_cpi",
        source_url="https://example.invalid/atom",
        start=date(2026, 5, 1),
        end=date(2026, 5, 12),
    )
    assert len(atom_rows) == 1
    assert atom_rows[0]["link"] == "https://example.invalid/cpi"
    assert atom_rows[0]["summary"] == "Headline inflation release"

    releases = extract_release_index(
        "macro/cpi",
        "https://example.invalid/releases",
        "<html><body>Consumer Price Index for April 2026 released</body></html>",
        start=date(2026, 5, 1),
        end=date(2026, 5, 12),
    )
    assert releases[0]["dataset"] == "macro/cpi"
    assert "Consumer Price Index" in releases[0]["release_hint"]


def test_parse_pib_trade_release_index() -> None:
    html = """
    <li><a title='India’s Total Exports grow at 6.01%; Trade Balance Improves by 70.83%'
      href='/PressReleseDetail.aspx?PRID=2252272' target="_self">India’s Total Exports grow</a>
      <span class='publishdatesmall'>Posted on: 15 Apr 2026</span></li>
    """
    rows = extract_pib_trade_release_index(
        html,
        source_url="https://example.invalid/pib",
        start=date(2026, 4, 1),
        end=date(2026, 4, 30),
    )
    assert len(rows) == 1
    assert rows[0]["release_url"].endswith("PRID=2252272")
    assert rows[0]["posted_on"] == "15 Apr 2026"


def test_parse_eia_brent_daily_preserves_blank_cells() -> None:
    html = """
    <tr>
      <td class='B6'>&nbsp;&nbsp;2026 Mar-30 to Apr- 3</td>
      <td class='B3'>121.88</td>
      <td class='B3'>126.69</td>
      <td class='B3'>119.56</td>
      <td class='B3'>127.61</td>
      <td class='B3'></td>
    </tr>
    """
    rows = parse_eia_brent_daily(
        html,
        source_url="https://example.invalid/eia",
        start=date(2026, 3, 30),
        end=date(2026, 4, 3),
    )
    assert [row["observation_date"] for row in rows] == [
        "2026-03-30",
        "2026-03-31",
        "2026-04-01",
        "2026-04-02",
    ]
    assert rows[-1]["usd_per_barrel"] == 127.61


def test_parse_ibja_gold_rates() -> None:
    html = """
    <span id="lblGold999_AM">151954</span>
    <span id="lblGold999_PM">151632</span>
    <span id="lblGold916_AM">139190</span>
    <span id="lblGold916_PM">138895</span>
    <a href="../UploadedFiles/30DaysPdf/sample.pdf">archive</a>
    """
    rows = parse_ibja_gold_rates(
        html,
        source_url="https://example.invalid/ibja",
        asof=date(2026, 5, 13),
    )
    assert len(rows) == 2
    gold_999 = next(row for row in rows if row["purity"] == "999")
    assert gold_999["am_rate_per_10g_inr"] == 151954.0
    assert gold_999["pm_rate_per_10g_inr"] == 151632.0
    assert gold_999["archive_30d_url"].endswith("UploadedFiles/30DaysPdf/sample.pdf")


def test_parse_bse_mobile_filings() -> None:
    html = """
    <a href='MAnnDet.aspx?newsid=abc&flag=C&type=A&scrip_CD=543270'
       class='announcelink'>MTAR Technologies Ltd -Announcement under Regulation 30 (LODR)-Investor Presentation , May 13 2026 , 12:40AM</a>
    """
    rows = parse_bse_mobile_filings(
        html,
        source_url="https://m.bseindia.com/Corporates.aspx",
        asof=date(2026, 5, 13),
    )
    assert len(rows) == 1
    assert rows[0]["company"] == "MTAR Technologies Ltd"
    assert "Investor Presentation" in rows[0]["subject"]
    assert rows[0]["detail_url"].startswith("https://m.bseindia.com/")
    assert parse_bse_mobile_display("ABC Ltd -Board Meeting Outcome , May 13 2026 , 09:10AM")[0] == "ABC Ltd"


def test_build_sentiment_feature_snapshot() -> None:
    snapshot = build_sentiment_feature_snapshot(
        {
            "nse_filings": [{"symbol": "ABC", "subject": "Board Meeting Result and Dividend"}],
            "bse_filings": [{"company": "XYZ Ltd", "subject": "Announcement under Regulation 30 (LODR)-Acquisition"}],
            "sebi_rss": [{"title": "SEBI circular on listed entities"}],
            "market_news": [{"title": "Investor presentation released"}],
        },
        asof=date(2026, 5, 13),
    )
    assert snapshot["source_counts"]["nse_filings"] == 1
    assert snapshot["theme_counts"]["capital_action"] == 1
    assert snapshot["theme_counts"]["deal_activity"] == 1
    assert snapshot["theme_counts"]["regulatory"] >= 1
    assert snapshot["top_entities"][0]["entity"] == "ABC"
