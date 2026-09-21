"""Small official-source probes; no backtest, credentials, or production writes."""
import argparse
import csv
import hashlib
import io
from collections import Counter
from datetime import date, datetime
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from agents.shared.utils import write_json

OUT = Path(__file__).resolve().parent
SOURCES = {
    "index_review_20200218.pdf": "https://www.niftyindices.com/Press_Release/ind_prs18022020.pdf",
    "index_review_20250221.pdf": "https://www.niftyindices.com/Press_Release/ind_prs21022025.pdf",
    "index_review_changes_20200513.pdf": "https://www.niftyindices.com/Press_Release/ind_prs13052020.pdf",
    "fo_20190102.zip": "https://nsearchives.nseindia.com/content/historical/DERIVATIVES/2019/JAN/fo02JAN2019bhav.csv.zip",
    "fo_20250221.zip": "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20250221_F_0000.csv.zip",
}


def coverage_sources():
    """Bounded acquisition audit, not a complete exchange calendar."""
    calendar_root = Path("research/data/lake/reference/bhavcopy/raw")
    dates = set()
    for year in range(2019, 2026):
        files = sorted((calendar_root / str(year)).glob(f"bhav_{year}01*.zip"))[:3]
        if len(files) != 3:
            raise ValueError(f"Need three local January CM archive dates for {year}")
        dates.update(datetime.strptime(p.stem[5:], "%Y%m%d").date() for p in files)
    dates.update(date(2024, 7, d) for d in range(1, 13) if date(2024, 7, d).weekday() < 5)
    sources = {}
    months = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
    for day in sorted(dates):
        if day >= date(2024, 7, 8):
            url = f"https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
        else:
            month = months[day.month - 1]
            url = f"https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{day.year}/{month}/fo{day.day:02d}{month}{day.year}bhav.csv.zip"
        sources[f"fo_{day:%Y%m%d}.zip"] = url
    return sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", action="store_true", help="Audit 31 dates across seven years and the July 2024 format change")
    args = parser.parse_args()
    sources = coverage_sources() if args.coverage else SOURCES
    manifest = OUT / ("coverage_probes.json" if args.coverage else "source_probes.json")
    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    results = []
    for name, url in sources.items():
        path = OUT / "raw" / name
        result = {"url": url, "file": str(path), "retrieved_date": "2026-09-18"}
        try:
            if path.exists():
                payload = path.read_bytes()
            else:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
                with urllib.request.urlopen(req, timeout=30) as response:
                    payload = response.read()
                if not (payload.startswith(b"%PDF") if name.endswith(".pdf") else zipfile.is_zipfile(io.BytesIO(payload))):
                    raise ValueError("Response does not match the expected PDF or ZIP format")
                path.write_bytes(payload)
            if name.endswith(".pdf"):
                assert payload.startswith(b"%PDF"), "Cached PDF has invalid magic bytes"
            result.update(status="DOWNLOADED", bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
            if name.endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                    rows = list(csv.DictReader(io.StringIO(archive.read(archive.namelist()[0]).decode("utf-8-sig"))))
                samples = [r for r in rows if
                    (r.get("INSTRUMENT") == "FUTIDX" and r.get("SYMBOL") in ("NIFTY", "BANKNIFTY")) or
                    (r.get("FinInstrmTp") == "IDF" and r.get("TckrSymb") in ("NIFTY", "BANKNIFTY"))]
                result.update(row_count=len(rows), columns=list(rows[0]) if rows else [], index_futures_rows=samples,
                              internal_dates=sorted({r.get("TradDt", r.get("TIMESTAMP", "")) for r in rows}))
                assert samples, "No index futures identified; schema needs review"
                expected_date = datetime.strptime(name[3:11], "%Y%m%d").date()
                date_format = "%Y-%m-%d" if "TradDt" in rows[0] else "%d-%b-%Y"
                assert {datetime.strptime(d, date_format).date() for d in result["internal_dates"]} == {expected_date}
                contracts = [(r.get("SYMBOL", r.get("TckrSymb")), r.get("EXPIRY_DT", r.get("XpryDt"))) for r in samples]
                assert len(contracts) == len(set(contracts)), "Duplicate symbol/expiry rows"
                assert Counter(symbol for symbol, expiry in contracts) == {"NIFTY": 3, "BANKNIFTY": 3}
                assert all(float(r.get("CLOSE", r.get("ClsPric"))) > 0 for r in samples)
                result["sample_validation"] = "PASS: internal date, unique contracts, three expiries per index, positive closes"
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            result.update(status="UNRESOLVED_HTTP_404", error="Missing archive is not evidence of a holiday")
        except urllib.error.URLError as exc:
            # Let network/sandbox failures reach the caller; no silent fallback or bypass.
            raise RuntimeError(f"Source fetch failed: {url}: {exc}") from exc
        results.append(result)
        print(name, result["status"], result.get("bytes", 0), flush=True)
        write_json(manifest, {"promotion_allowed": False, "scope": "bounded_source_audit",
                             "requested_count": len(sources), "processed_count": len(results),
                             "complete_dataset": False, "sources": results})


if __name__ == "__main__":
    main()
