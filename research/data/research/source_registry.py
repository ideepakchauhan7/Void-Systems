from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DataRequirement:
    dataset: str
    category: str
    description: str
    source: str
    frequency: str
    required_depth_years: float
    lake_dataset: str
    collection_mode: str
    source_url: str = ""
    derived_from: tuple[str, ...] = ()
    notes: str = ""


REQUIRED_DATASETS: tuple[DataRequirement, ...] = (
    # Institutional flow
    DataRequirement("fii_equity_buy_sell", "institutional_flow", "FII equity buy/sell", "NSE FII/DII", "daily", 5, "alternative/fii_dii", "public_api", "https://www.nseindia.com/api/fiidiiTradeReact"),
    DataRequirement("dii_equity_buy_sell", "institutional_flow", "DII equity buy/sell", "NSE FII/DII", "daily", 5, "alternative/fii_dii", "public_api", "https://www.nseindia.com/api/fiidiiTradeReact"),
    DataRequirement("fii_derivatives_buy_sell", "institutional_flow", "FII derivatives buy/sell", "NSE", "daily", 5, "institutional/fii_derivatives", "public_api_or_csv", "https://nsearchives.nseindia.com/content/nsccl/", notes="Backfill uses NSE participant OI/volume archive files."),
    DataRequirement("fii_index_futures_net", "institutional_flow", "FII index futures net", "NSE", "daily", 5, "institutional/fii_derivatives", "derived", derived_from=("fii_derivatives_buy_sell",)),
    DataRequirement("fii_options_net", "institutional_flow", "FII options net", "NSE", "daily", 3, "institutional/fii_derivatives", "derived", derived_from=("fii_derivatives_buy_sell",)),
    DataRequirement("fii_long_short_ratio", "institutional_flow", "FII long/short ratio", "local", "daily", 3, "derived/institutional_flow", "derived", derived_from=("fii_derivatives_buy_sell",)),
    DataRequirement("mutual_fund_flows", "institutional_flow", "Mutual fund flows", "AMFI", "monthly", 5, "institutional/amfi_flows", "public_csv_or_manual", "https://www.amfiindia.com/research-information/amfi-monthly"),
    DataRequirement("promoter_pledging", "institutional_flow", "Promoter pledging data", "NSE corporate", "quarterly", 5, "corporate/promoter_pledging", "public_api_or_filings", "https://www.nseindia.com/companies-listing/corporate-filings-pledged-data"),
    DataRequirement("bulk_deals", "institutional_flow", "Bulk deals", "NSE bulk deals", "daily", 5, "institutional/bulk_deals", "public_api_or_csv", "https://www.nseindia.com/market-data/bulk-deal"),
    DataRequirement("block_deals", "institutional_flow", "Block deals", "NSE block deals", "daily", 5, "institutional/block_deals", "public_api_or_csv", "https://www.nseindia.com/market-data/block-deal"),
    DataRequirement("insider_trading", "institutional_flow", "Insider trading", "SEBI filings", "event", 3, "sentiment/sebi_filings", "rss_or_filings", "https://www.sebi.gov.in/sebirss.xml"),

    # Corporate events
    DataRequirement("earnings_dates", "corporate_events", "Earnings dates", "NSE corporate", "event", 5, "corporate/earnings_dates", "public_api_or_filings", "https://www.nseindia.com/api/corporate-board-meetings"),
    DataRequirement("earnings_results", "corporate_events", "Earnings results", "NSE corporate", "quarterly", 5, "corporate/earnings_results", "public_api_or_filings", "https://www.nseindia.com/api/corporates-financial-results"),
    DataRequirement("earnings_surprises", "corporate_events", "Earnings surprises", "local", "quarterly", 5, "derived/earnings_surprises", "derived", derived_from=("earnings_results",)),
    DataRequirement("revenue_pat_growth", "corporate_events", "Revenue/PAT growth", "NSE corporate", "quarterly", 5, "derived/revenue_pat_growth", "derived", derived_from=("earnings_results",)),
    DataRequirement("dividend_announcements", "corporate_events", "Dividend announcements", "NSE corporate", "event", 5, "corporate/actions", "public_api_or_filings", "https://www.nseindia.com/api/corporates-corporateActions"),
    DataRequirement("dividend_ex_dates", "corporate_events", "Dividend ex-dates", "NSE corporate", "event", 5, "corporate/actions", "public_api_or_filings", "https://www.nseindia.com/api/corporates-corporateActions"),
    DataRequirement("bonus_split_events", "corporate_events", "Bonus/split events", "NSE corporate", "event", 5, "corporate/actions", "public_api_or_filings", "https://www.nseindia.com/api/corporates-corporateActions"),
    DataRequirement("rights_issue_dates", "corporate_events", "Rights issue dates", "NSE corporate", "event", 5, "corporate/actions", "public_api_or_filings", "https://www.nseindia.com/api/corporates-corporateActions"),
    DataRequirement("board_meeting_dates", "corporate_events", "Board meeting dates", "NSE corporate", "event", 5, "corporate/board_meetings", "public_api_or_filings", "https://www.nseindia.com/api/corporate-board-meetings"),
    DataRequirement("merger_acquisition_news", "corporate_events", "Merger/acquisition news", "NSE/BSE filings", "event", 5, "corporate/ma_news", "public_api_or_filings"),
    DataRequirement("promoter_buying_selling", "corporate_events", "Promoter buying/selling", "NSE corporate", "monthly", 3, "corporate/promoter_trades", "public_api_or_filings"),
    DataRequirement("agm_egm_dates", "corporate_events", "AGM/EGM dates", "NSE corporate", "event", 3, "corporate/agm_egm", "public_api_or_filings"),

    # Macro and economic
    DataRequirement("rbi_repo_rate", "macro_economic", "RBI repo rate", "RBI", "event", 10, "macro/rbi_repo_rate", "homepage_snapshot", "https://www.rbi.org.in/"),
    DataRequirement("rbi_policy_decisions", "macro_economic", "RBI policy decisions", "RBI", "event", 10, "macro/rbi_policy", "rss_or_filings", "https://www.rbi.org.in/pressreleases_rss.xml"),
    DataRequirement("rbi_mpc_minutes", "macro_economic", "RBI MPC minutes", "RBI", "event", 5, "macro/rbi_mpc_minutes", "derived", "https://www.rbi.org.in/pressreleases_rss.xml", derived_from=("rbi_policy_decisions",)),
    DataRequirement("cpi_inflation", "macro_economic", "CPI inflation", "MOSPI/RBI", "monthly", 10, "macro/cpi", "release_index", "https://www.mospi.gov.in/archive/press-release"),
    DataRequirement("wpi_inflation", "macro_economic", "WPI inflation", "MOSPI", "monthly", 10, "macro/wpi", "release_index", "https://eaindustry.nic.in/wpi_press_release_archive.asp"),
    DataRequirement("iip_output", "macro_economic", "IIP industrial output", "MOSPI", "monthly", 10, "macro/iip", "release_index", "https://www.mospi.gov.in/archive/press-release"),
    DataRequirement("gdp_growth", "macro_economic", "GDP growth rate", "MOSPI", "quarterly", 10, "macro/gdp", "release_index", "https://www.mospi.gov.in/press-release/1000"),
    DataRequirement("pmi_manufacturing", "macro_economic", "PMI manufacturing", "S&P Global", "monthly", 5, "macro/pmi", "licensed_or_news"),
    DataRequirement("pmi_services", "macro_economic", "PMI services", "S&P Global", "monthly", 5, "macro/pmi", "licensed_or_news"),
    DataRequirement("gst_collections", "macro_economic", "GST collections", "Finance Ministry", "monthly", 5, "macro/gst", "public_csv_or_manual"),
    DataRequirement("trade_deficit", "macro_economic", "India trade deficit", "PIB/Commerce", "monthly", 5, "macro/trade_deficit", "release_index", "https://www.pib.gov.in/AllRelease.aspx?MenuId=23&PMO=1&lang=1&reg=1"),
    DataRequirement("inr_usd", "macro_economic", "INR/USD exchange rate", "RBI/Upstox", "daily", 10, "macro/inr_usd", "homepage_snapshot", "https://www.rbi.org.in/"),
    DataRequirement("gsec_10y_yield", "macro_economic", "10-year G-Sec yield", "RBI", "daily", 10, "macro/gsec_yields", "homepage_snapshot", "https://www.rbi.org.in/"),
    DataRequirement(
        "india_credit_spreads",
        "macro_economic",
        "India credit spread proxy",
        "RBI-derived",
        "weekly",
        5,
        "macro/credit_spreads",
        "derived",
        derived_from=("gsec_10y_yield", "rbi_repo_rate"),
        notes="Stores a nearest-10Y G-Sec minus policy repo rate proxy until a public or licensed corporate credit curve adapter is added.",
    ),
    DataRequirement("brent_crude", "macro_economic", "Crude oil price Brent", "EIA", "daily", 10, "macro/brent_crude", "public_html", "https://www.eia.gov/dnav/pet/hist/rbrteD.htm"),
    DataRequirement("gold_price", "macro_economic", "Gold price", "IBJA", "daily", 10, "macro/gold", "homepage_snapshot", "https://www.ibjarates.com/"),
    DataRequirement("us_fed_rate_decision", "macro_economic", "US Fed rate decision", "Federal Reserve", "event", 10, "macro/us_fed", "rss", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    DataRequirement("us_nonfarm_payrolls", "macro_economic", "US Non-Farm Payrolls", "BLS", "monthly", 5, "macro/us_nfp", "rss_or_public_api", "https://www.bls.gov/feed/empsit.rss"),
    DataRequirement("us_cpi", "macro_economic", "US CPI", "BLS", "monthly", 5, "macro/us_cpi", "rss_or_public_api", "https://www.bls.gov/feed/cpi.rss"),

    # Sentiment and news
    DataRequirement("nse_corporate_filings", "sentiment_news", "NSE corporate filings", "NSE API", "real_time", 3, "corporate/announcements_raw", "public_api", "https://www.nseindia.com/api/corporate-announcements"),
    DataRequirement("bse_corporate_filings", "sentiment_news", "BSE corporate filings", "BSE public corporates surface", "real_time", 3, "sentiment/bse_filings", "public_html_snapshot", "https://m.bseindia.com/Corporates.aspx"),
    DataRequirement("sebi_orders_circulars", "sentiment_news", "SEBI orders/circulars", "SEBI RSS", "event", 5, "sentiment/sebi_filings", "rss_or_filings", "https://www.sebi.gov.in/sebirss.xml"),
    DataRequirement("news_headlines", "sentiment_news", "News headlines", "RSS/news", "real_time", 0.25, "alternative/news_rss", "rss"),
    DataRequirement("analyst_upgrades_downgrades", "sentiment_news", "Analyst upgrades/downgrades", "financial news", "daily", 3, "sentiment/analyst_actions", "news_nlp"),
    DataRequirement("management_guidance", "sentiment_news", "Management guidance", "earnings call text", "quarterly", 3, "sentiment/management_guidance", "filings_or_transcripts"),
    DataRequirement("social_sentiment", "sentiment_news", "Social sentiment score", "Twitter/Reddit", "real_time", 0.083, "sentiment/social", "restricted_api"),
    DataRequirement("search_trends", "sentiment_news", "Search trends", "Google Trends", "weekly", 3, "sentiment/search_trends", "public_or_unofficial_api"),
    DataRequirement("economic_survey", "sentiment_news", "Economic survey India", "Finance Ministry", "annual", 10, "macro/economic_survey", "public_pdf"),
    DataRequirement("union_budget_impact", "sentiment_news", "Union budget impact", "Finance Ministry", "annual", 10, "macro/union_budget", "public_pdf_and_derived"),
)


def registry_as_dict() -> list[dict[str, Any]]:
    return [
        {
            **asdict(item),
            "derived_from": list(item.derived_from),
        }
        for item in REQUIRED_DATASETS
    ]


def write_registry(path: str | Path = "research/data/analytics/research/data_requirements_registry.json") -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    payload = {
        "dataset_count": len(REQUIRED_DATASETS),
        "datasets": registry_as_dict(),
    }
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p
