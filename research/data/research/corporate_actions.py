#!/usr/bin/env python3
"""NSE corporate actions -- the adjustment the bhavcopy archive needs.

The bhavcopy is the only survivorship-free price record this desk has: it holds
every security that traded on a date, including the ones that later died. But its
prices are RAW AS-TRADED. On RELIANCE's 1:1 bonus, ex-date 2024-10-28, it shows a
previous close of 2,655.70 against a close of 1,334.35 -- a naive -49.8% "return"
that is really a doubling of the share count.

Upstox candles are the opposite: back-adjusted, so returns are right and absolute
levels are rewritten with hindsight. The two must never be mixed, which is why
`bhavcopy_backfill` deliberately emits no price panel. This module supplies the
missing half.

WHAT IS ADJUSTABLE AND WHAT IS NOT

Only actions that change the share count without changing what a holder owns:

    Bonus a:b                a new shares for every b held -> price x b/(a+b)
    Face value split X -> Y  shares multiply by X/Y        -> price x Y/X
    Consolidation X -> Y     the same arithmetic, Y > X    -> price x Y/X

Everything else is left alone, deliberately:

    Dividend      A real fall in the value of the share. A price-return series
                  should show it, and adjusting it away would silently convert
                  the panel to total return.
    Rights        Needs the subscription price and take-up to value, and the
                  holder must find new money. Not a pure share-count change.
    Demerger      The holder ends up owning two things. There is no single factor
                  that makes the series continuous.

Names carrying a rights issue or demerger inside a study window are therefore
FLAGGED rather than adjusted -- the same treatment `earnings_signal` gives to
impossible prints, and for the same reason: a series nobody can make continuous
should be excluded, not patched with a guess.

THE FACTOR CONVENTION, WHICH IS EASY TO INVERT BY ACCIDENT

`factor` multiplies prices BEFORE the ex-date to put them on the same footing as
prices after it. A 1:1 bonus gives 0.5: yesterday's 2,655.70 becomes 1,327.85,
which is what today's 1,334.35 should be compared against. Inverted, every split
would double instead of halve and the panel would be worse than unadjusted.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.earnings_calendar import (  # noqa: E402
    USER_AGENT,
    Client,
    quarter_windows,
)

BASE = "https://www.nseindia.com/api/corporates-corporateActions"
REFERER = "https://www.nseindia.com/companies-listing/corporate-filings-actions"
DEFAULT_ROOT = Path("research/data/lake/reference/corporate_actions")
DEFAULT_START = date(2015, 6, 1)

# Actions that change the share count without changing what a holder owns.
ADJUSTABLE = ("bonus", "split")
# Actions that make a series discontinuous in a way no single factor repairs.
UNADJUSTABLE = ("rights", "demerger", "arrangement")


@dataclass(frozen=True)
class CorporateAction:
    isin: str
    symbol: str
    ex_date: date
    kind: str
    factor: float | None
    subject: str

    @property
    def adjustable(self) -> bool:
        return self.kind in ADJUSTABLE and self.factor is not None and self.factor > 0.0


# NSE has used two subject formats over this span and the older one is easy to
# miss. Both of these are real and both must parse:
#
#     "Bonus 1:1"
#     "Annual General Meeting / Dividend - Rs 3/- Per Share / Bonus - 1:2"
#     "Face Value Split (Sub-Division) - From Rs 5/- Per Share To Re 1/- Per Share"
#     "Face Value Split From Rs 10 To Re 1"
#
# The separator before a bonus ratio is optional, and so is the "Per Share"
# suffix. Requiring either left 22 share-count actions unparsed on the first
# backfill -- and an unparsed split is a -80% return left sitting in the panel.
#
# The 2011-15 feed (MFT-172) is terser still, and every one of these is real:
#
#     "Bonus Issue 1 : 1"                                    GRUH 2014
#     "Bonus Shares In The Ratio Of 1:1"                     MANAPPURAM 2011
#     "Face Value Split Rs 10 To Rs 2"                       M&MFIN 2013
#     "Face Value Split Rs.10/- To Re.1/- Per Share"         SBIN 2014
#     "Face Valus Split (Sub-Division) - From Rs 10/- Per To Rs 2/- Per Share"
#
# So words may sit between "bonus" and its ratio (but no digits: the FIRST
# number after "bonus" must be the ratio), "from" may be absent directly after
# "split", and "Per" may stand alone before "To".
_BONUS = re.compile(r"bonus\D{0,40}?(\d+)\s*:\s*(\d+)", re.I)
# "Re" for one rupee, "Rs" otherwise, and paise appear in both formats.
_FACE = r"r[se]\.?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*(?:per\s+(?:share\s+)?)?to\s+r[se]\.?\s*([0-9]+(?:\.[0-9]+)?)"
_SPLIT = re.compile(r"from\s+" + _FACE, re.I)
# Without "from", only straight after the word "split": a bare "Rs X To Rs Y"
# elsewhere is a capital reduction ("Capital Reduction Rs 10 To Rs 3.30 /
# Consolidation Rs 3.30 To Rs.10", MONNETISPA 2018), which is not a share-count
# change and must stay unparsed.
_SPLIT_TERSE = re.compile(r"split\s*[-:]?\s*" + _FACE, re.I)


# A "bonus" can be an issue of something that is NOT an equity share -- NSE's
# feed carries "Bonus - 1 Debenture For 1 Equity Share Held" and "Bonus Ncrps
# 4:1" (non-convertible redeemable preference shares). The holder receives a
# different instrument and the EQUITY share count does not change, so no price
# adjustment applies. Adjusting one of these would halve a price that never
# moved.
#
# The ratio regexes happen not to match these strings today, so they are already
# refused -- but by accident rather than by intent, and a later "improvement" to
# the pattern would silently start corrupting them. Named here so the refusal is
# deliberate and tested.
_NON_EQUITY = ("debenture", "ncrps", "ncd", "preference share", "warrant")


def is_non_equity_issue(subject: str) -> bool:
    """True when a bonus issues something other than equity shares."""
    text = (subject or "").lower()
    return any(token in text for token in _NON_EQUITY)


def classify(subject: str) -> str:
    """What kind of action this is, from NSE's free-text subject line."""
    text = (subject or "").lower()
    if "demerger" in text:
        return "demerger"
    if "rights" in text:
        return "rights"
    if "bonus" in text:
        return "bonus"
    if "split" in text or "sub-division" in text or "consolidation" in text:
        return "split"
    if "dividend" in text:
        return "dividend"
    # MFT-212: a scheme of arrangement moves value between companies like a
    # demerger, so it is its own kind, never "other". It is checked last because
    # pit_panel (hash-pinned by the a2mom holdout) reads every label above:
    # "Scheme Of Arrangement - Bonus Ncrps 1:10" (RADIOCITY 2023-01-13) stays a
    # bonus, which the panel leaves unadjusted. "Fv Splt Frm" rows stay "other"
    # for the same reason; consumers use pit_panel.abbreviated_splits.
    if "scheme of arrangement" in text:
        return "arrangement"
    return "other"


def adjustment_factor(subject: str) -> float | None:
    """Multiplier for prices BEFORE the ex-date, or None when not adjustable.

    Returns None rather than 1.0 for dividends and unparseable subjects, so a
    caller can tell "no adjustment needed" from "could not be determined" -- the
    second is a reason to distrust the series, the first is not.
    """
    kind = classify(subject)
    if is_non_equity_issue(subject):
        # A bonus of debentures or preference shares leaves the equity share
        # count untouched, so there is nothing to adjust.
        return None
    if kind == "bonus":
        match = _BONUS.search(subject)
        if not match:
            return None
        new, held = int(match.group(1)), int(match.group(2))
        if new < 0 or held <= 0:
            return None
        # `new` shares arrive for every `held` already owned, so a holding of
        # `held` becomes `held + new` and each share is worth proportionately
        # less.
        factor = held / (held + new)
        # One subject can carry both: "Bonus 1:1/Face Value Split (Sub-Division) - From
        # Rs 10/- Per Share To Rs 2/- Per Share" (BAJFINANCE 2016-09-08). Both change the
        # share count, so both factors apply. Taking the bonus alone left a -79.6% day
        # in the panel (MFT-173). NSE lists no separate row for either half of these.
        split = _SPLIT.search(subject) or _SPLIT_TERSE.search(subject)
        if split:
            old_face, new_face = float(split.group(1)), float(split.group(2))
            if old_face <= 0.0 or new_face <= 0.0:
                return None
            factor *= new_face / old_face
        return factor
    if kind == "split":
        match = _SPLIT.search(subject) or _SPLIT_TERSE.search(subject)
        if not match:
            return None
        old_face, new_face = float(match.group(1)), float(match.group(2))
        if old_face <= 0.0 or new_face <= 0.0:
            return None
        # Face value 10 -> 2 means five shares where there was one, so yesterday's
        # price is worth a fifth of itself in today's units. Consolidation is the
        # same arithmetic with the inequality reversed and needs no special case.
        return new_face / old_face
    return None


def to_actions(rows: Iterable[dict[str, Any]]) -> list[CorporateAction]:
    out: list[CorporateAction] = []
    for row in rows:
        isin = str(row.get("isin") or "").strip()
        subject = str(row.get("subject") or "").strip()
        raw_date = str(row.get("exDate") or "").strip()
        if not isin or not raw_date:
            continue
        try:
            ex_date = datetime.strptime(raw_date, "%d-%b-%Y").date()
        except ValueError:
            continue
        out.append(CorporateAction(
            isin=isin,
            symbol=str(row.get("symbol") or "").strip(),
            ex_date=ex_date,
            kind=classify(subject),
            factor=adjustment_factor(subject),
            subject=subject,
        ))
    return sorted(out, key=lambda a: (a.ex_date, a.isin))


def fetch(client: Client, first: date, last: date) -> list[dict[str, Any]]:
    url = (f"{BASE}?index=equities&from_date={first:%d-%m-%Y}&to_date={last:%d-%m-%Y}")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*",
        "Referer": REFERER})
    with client._opener.open(request, timeout=35) as response:
        payload = json.loads(response.read())
    return payload if isinstance(payload, list) else list(payload.get("data") or [])


def _window_path(root: Path, first: date, last: date) -> Path:
    return root / "raw" / f"actions_{first:%Y%m%d}_{last:%Y%m%d}.jsonl"


def backfill(
    windows: Iterable[tuple[date, date]],
    *,
    root: Path = DEFAULT_ROOT,
    client: Client | None = None,
    refetch: bool = False,
) -> list[Path]:
    """Fetch each window once, cached so a rerun resumes and needs no network."""
    written: list[Path] = []
    for first, last in windows:
        path = _window_path(root, first, last)
        if path.exists() and not refetch:
            written.append(path)
            continue
        if client is None:
            client = Client()
        rows = fetch(client, first, last)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".jsonl.tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, default=str) + "\n")
        tmp.replace(path)
        written.append(path)
        print(f"  {first} -> {last}: {len(rows)} actions")
    return written


def _read_rows(root: Path) -> Iterator[dict[str, Any]]:
    for path in sorted((root / "raw").glob("actions_*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    yield json.loads(line)


def load_actions(root: Path = DEFAULT_ROOT) -> list[CorporateAction]:
    """Every cached action, deduplicated on (isin, ex-date, subject).

    Windows are requested by filing date and NSE repeats an action across
    adjacent windows, so the same split can arrive twice. Applying it twice would
    halve a price that should only have been halved once.
    """
    seen: dict[tuple[str, date, str], CorporateAction] = {}
    for action in to_actions(_read_rows(root)):
        seen.setdefault((action.isin, action.ex_date, action.subject), action)
    return sorted(seen.values(), key=lambda a: (a.ex_date, a.isin))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--refetch", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    windows = quarter_windows(args.start, args.end)
    cached = sum(_window_path(args.root, a, b).exists() for a, b in windows)
    print(f"{len(windows)} quarterly windows, {args.start} -> {args.end}, {cached} cached")
    if args.dry_run:
        return 0

    backfill(windows, root=args.root, refetch=args.refetch)
    actions = load_actions(args.root)
    if not actions:
        print("no corporate actions parsed", file=sys.stderr)
        return 1

    kinds: dict[str, int] = {}
    for action in actions:
        kinds[action.kind] = kinds.get(action.kind, 0) + 1
    adjustable = [a for a in actions if a.adjustable]
    unresolved = [a for a in actions
                  if a.kind in ADJUSTABLE and not a.adjustable]

    print(f"\n{len(actions):,} distinct actions, "
          f"{actions[0].ex_date} -> {actions[-1].ex_date}")
    for kind, count in sorted(kinds.items(), key=lambda kv: -kv[1]):
        print(f"  {kind:<12}{count:>7,}")
    print(f"\n{len(adjustable):,} carry a usable price factor; "
          f"{len(unresolved):,} are share-count actions whose subject could not be parsed")
    for action in unresolved[:10]:
        print(f"  UNPARSED  {action.symbol:<12}{action.ex_date}  {action.subject[:70]}")
    blocked = [a for a in actions if a.kind in UNADJUSTABLE]
    print(f"\n{len(blocked):,} rights/demerger actions -- these are FLAGGED, never adjusted: "
          "no single factor makes such a series continuous")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
