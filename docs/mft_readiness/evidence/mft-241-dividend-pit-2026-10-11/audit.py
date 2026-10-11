"""Read-only MFT-241 dividend PIT identity audit; writes an evidence JSON ledger."""

import bisect
import collections
import datetime as dt
import hashlib
import json
import re
import warnings
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np
import pyarrow.dataset as ds


ROOT = Path(__file__).resolve().parents[4]
RAW = ROOT / 'research/data/lake/reference/corporate_actions/raw'
ANN = ROOT / 'research/data/lake/normalized/corporate/announcements_raw/date=20261010'
OUT = ROOT / 'research/data/analytics/research/mft241_dividend_pit_audit_20261011.json'
MONEY = re.compile(r'(?<![a-z])(?:rs\.?|re\.?|inr|₹)\s*[-:]?\s*([\d,]+(?:\.\d+)?)', re.I)
DIV_AMOUNT = re.compile(r'dividend.{0,160}?(?:rs\.?|re\.?|inr|₹)\s*[-:]?\s*([\d,]+(?:\.\d+)?).{0,45}?per\s+(?:equity\s+)?share', re.I | re.S)
REVISED = re.compile(r'revis|cancel|withdraw|postpon|resched|change in (?:record|book closure|ex)', re.I)


def amounts(value, announcement=False):
    matches = (DIV_AMOUNT if announcement else MONEY).findall(value)
    try:
        return tuple(sorted({format(Decimal(x.replace(',', '')).normalize(), 'f') for x in matches if Decimal(x.replace(',', '')) > 0}))
    except InvalidOperation:
        return ()


def timestamp(value):
    for fmt in ('%d-%b-%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
        try:
            return dt.datetime.strptime(value, fmt)
        except (ValueError, TypeError):
            pass
    return None


def digest(paths):
    hash_ = hashlib.sha256()
    for path in paths:
        hash_.update(path.name.encode())
        hash_.update(path.read_bytes())
    return hash_.hexdigest()


files = sorted(p for p in RAW.glob('actions_*.jsonl') if re.fullmatch(r'actions_20\d{2}(0101_20\d{2}0331|0401_20\d{2}0630|0701_20\d{2}0930|1001_20\d{2}1231)\.jsonl', p.name))
events = {}
for path in files:
    for line in path.open():
        row = json.loads(line)
        subject = str(row.get('subject') or '')
        if 'dividend' not in subject.lower():
            continue
        try:
            exdate = dt.datetime.strptime(row['exDate'], '%d-%b-%Y').date()
        except (KeyError, TypeError, ValueError):
            continue
        if not 2016 <= exdate.year <= 2025:
            continue
        key = (row.get('symbol'), row.get('isin'), exdate)
        if key not in events:
            events[key] = {'symbol': key[0], 'isin': key[1], 'exdate': exdate,
                           'subject': subject, 'amounts': amounts(subject),
                           'types': {t for t in ('interim', 'final', 'special') if t in subject.lower()},
                           'revised': bool(re.search(r'revis|cancel|withdraw', subject, re.I))}
        elif subject != events[key]['subject']:
            events[key]['revised'] = True

ann_files = sorted(ANN.glob('*.parquet'))
assert files and ann_files
dataset = ds.dataset([str(p) for p in ann_files], format='parquet')
columns = ['symbol', 'sm_isin', 'sort_date', 'exchdisstime', 'desc', 'attchmntText', 'seq_id']
announcements = collections.defaultdict(list)
updates = collections.defaultdict(list)
coverage = collections.defaultdict(collections.Counter)
for batch in dataset.scanner(columns=columns, batch_size=16384).to_batches():
    for row in batch.to_pylist():
        kind = str(row.get('desc') or '').lower()
        if kind not in ('dividend', 'dividend updates', 'cancellation of dividend'):
            continue
        disseminated = timestamp(row.get('exchdisstime'))
        sorted_at = timestamp(row.get('sort_date'))
        if kind == 'dividend' and sorted_at and 2016 <= sorted_at.year <= 2025:
            count = coverage[str(sorted_at.year)]
            count['dividend_filings'] += 1
            count['exchange_dissemination_present'] += disseminated is not None
        if disseminated is None or sorted_at is None:
            continue
        when = max(disseminated, sorted_at)
        if not 2015 <= when.year <= 2025:
            continue
        key = (row.get('symbol'), row.get('sm_isin'))
        record = {'when': when, 'amounts': amounts(str(row.get('attchmntText') or ''), True),
                  'kind': kind, 'seq_id': row.get('seq_id'), 'text': str(row.get('attchmntText') or '').lower()}
        (announcements if kind == 'dividend' else updates)[key].append(record)
for lookup in (announcements, updates):
    for rows in lookup.values():
        rows.sort(key=lambda x: x['when'])

panel = np.load(ROOT / 'research/data/lake/reference/pit_panel/turnover.npz', allow_pickle=False)
values = panel['values']
dates = list(panel['index'])
columns_by_identity = {name: i for i, name in enumerate(panel['columns'])}
liquid_cache = {}


def liquid(exdate, col):
    date = exdate.isoformat()
    if date not in liquid_cache:
        index = bisect.bisect_left(dates, date)
        if index < 60:
            liquid_cache[date] = set()
        else:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', RuntimeWarning)
                means = np.nanmean(values[index - 60:index], axis=0)
            means = np.where(np.isfinite(means), means, -1)
            assert np.count_nonzero(means > 0) >= 500
            liquid_cache[date] = set(np.argpartition(means, -500)[-500:])
    return col in liquid_cache[date]


exdates = collections.defaultdict(list)
by_amount = collections.defaultdict(list)
for event in events.values():
    key = (event['symbol'], event['isin'])
    exdates[key].append(event['exdate'])
    for amount in event['amounts']:
        by_amount[(*key, amount)].append(event['exdate'])
for lookup in (exdates, by_amount):
    for entries in lookup.values():
        entries.sort()

stages = collections.defaultdict(collections.Counter)
rejections = collections.Counter()
accepted = []
for event in events.values():
    exdate = event['exdate']
    year = str(exdate.year)
    stages[year]['exdate_events'] += 1
    if not event['amounts'] or event['revised']:
        rejections['unparsed_or_revised_exdate'] += 1
        continue
    stages[year]['amount_parsed'] += 1
    symbol, isin = event['symbol'], event['isin']
    col = columns_by_identity.get(f'{symbol}:{isin}')
    if col is None or not liquid(exdate, col):
        rejections['not_liquid_proxy_or_identity_missing'] += 1
        continue
    stages[year]['liquid_proxy'] += 1
    key = (symbol, isin)
    dates_for_name = exdates[key]
    position = bisect.bisect_left(dates_for_name, exdate)
    previous = dates_for_name[position - 1] if position else None
    start = max(exdate - dt.timedelta(days=120), previous + dt.timedelta(days=1) if previous else exdate - dt.timedelta(days=120))
    window = dt.datetime.combine(start, dt.time.min)
    ex_start = dt.datetime.combine(exdate, dt.time.min)
    candidates = [a for a in announcements.get(key, []) if window <= a['when'] < ex_start and a['amounts']]
    groups = collections.defaultdict(list)
    for row in candidates:
        groups[row['when'].date()].append(row)
    matches = []
    for day, group in groups.items():
        payout = tuple(sorted({value for row in group for value in row['amounts']}))
        if payout == event['amounts'] and all(t in ' '.join(row['text'] for row in group) for t in event['types']):
            matches.append((day, min(row['when'] for row in group), max(row['when'] for row in group), group))
    if len(matches) != 1:
        rejections['no_unique_exact_amount_group'] += 1
        continue
    day, first, complete, group = matches[0]
    stages[year]['unique_amount_group'] += 1
    if any(window <= a['when'] < first and a['when'].date() != day for a in announcements.get(key, [])):
        rejections['earlier_dividend_filing'] += 1
        continue
    if any(other != exdate and abs((other - exdate).days) <= 120 for amount in event['amounts'] for other in by_amount[(*key, amount)]):
        rejections['same_amount_neighbor_exdate'] += 1
        continue
    if any(first <= a['when'] < ex_start for a in updates.get(key, [])):
        rejections['dividend_update_or_cancellation'] += 1
        continue
    if any(first < a['when'] < ex_start and a['when'].date() != day for a in announcements.get(key, [])):
        rejections['later_dividend_filing'] += 1
        continue
    stages[year]['revision_clean'] += 1
    ix = bisect.bisect_right(dates, complete.date().isoformat())
    if ix == len(dates) or dates[ix] >= exdate.isoformat():
        rejections['no_pre_exdate_trade_session'] += 1
        continue
    stages[year]['pre_exdate_session'] += 1
    accepted.append({'symbol': symbol, 'isin': isin, 'exdate': exdate.isoformat(),
                     'amounts_rupees_per_share': list(event['amounts']),
                     'first_exchange_dissemination_ist': first.isoformat(sep=' '),
                     'full_payout_known_ist': complete.isoformat(sep=' '),
                     'first_post_announcement_session': dates[ix],
                     'announcement_seq_ids': sorted(set(str(a['seq_id']) for a in group if a['seq_id']))})


def scan_other_categories(accepted, earlier):
    by_identity = collections.defaultdict(list)
    for event in accepted:
        by_identity[(event['symbol'], event['isin'])].append(event)
    rejected = set()
    for batch in dataset.scanner(columns=columns, batch_size=16384).to_batches():
        for row in batch.to_pylist():
            key = (row.get('symbol'), row.get('sm_isin'))
            if key not in by_identity:
                continue
            text = str(row.get('attchmntText') or '')
            desc = str(row.get('desc') or '')
            if earlier and ('dividend' not in text.lower() or not amounts(text, True)):
                continue
            if not earlier and not REVISED.search(desc + ' ' + text):
                continue
            disseminated, sorted_at = timestamp(row.get('exchdisstime')), timestamp(row.get('sort_date'))
            if disseminated is None or sorted_at is None:
                continue
            when = max(disseminated, sorted_at)
            for event in by_identity[key]:
                ex = dt.date.fromisoformat(event['exdate'])
                first = dt.datetime.fromisoformat(event['first_exchange_dissemination_ist'])
                if earlier:
                    name_dates = exdates[key]
                    position = bisect.bisect_left(name_dates, ex)
                    previous = name_dates[position - 1] if position else None
                    start = max(ex - dt.timedelta(days=120), previous + dt.timedelta(days=1) if previous else ex - dt.timedelta(days=120))
                    hit = dt.datetime.combine(start, dt.time.min) <= when < first and bool(set(amounts(text, True)) & set(event['amounts_rupees_per_share']))
                else:
                    hit = first < when < dt.datetime.combine(ex, dt.time.min) and ('dividend' in text.lower() or 'record date' in desc.lower() or 'book closure' in desc.lower())
                if hit:
                    rejected.add((event['symbol'], event['isin'], event['exdate']))
    return [a for a in accepted if (a['symbol'], a['isin'], a['exdate']) not in rejected], len(rejected)


accepted, rejections['earlier_other_category_dividend_filing'] = scan_other_categories(accepted, True)
accepted, rejections['other_category_revision_like_filing'] = scan_other_categories(accepted, False)
for event in accepted:
    stages[event['exdate'][:4]]['first_public_unambiguous'] += 1
years = {}
for year in map(str, range(2016, 2026)):
    subset = [a for a in accepted if a['exdate'][:4] == year]
    years[year] = {k: stages[year][k] for k in ('exdate_events', 'amount_parsed', 'liquid_proxy', 'unique_amount_group', 'revision_clean', 'pre_exdate_session', 'first_public_unambiguous')}
    years[year]['distinct_announcement_dates'] = len({a['first_exchange_dissemination_ist'][:10] for a in subset})
    years[year]['distinct_exdates'] = len({a['exdate'] for a in subset})
assert len(accepted) == sum(v['first_public_unambiguous'] for v in years.values())
assert all(a['first_post_announcement_session'] < a['exdate'] and a['announcement_seq_ids'] for a in accepted)
report = {'as_of': '2026-10-11', 'status': 'CONSERVATIVE_PIT_MATCH_CEILING_NOT_VALIDATED_SIGNAL',
          'scope': 'NSE dividend ex-dates 2016-2025; no prices, returns, P&L or orders read',
          'source_files': {'corporate_action_quarters': len(files), 'corporate_action_sha256_combined': digest(files),
                           'announcement_parquets': len(ann_files), 'announcement_sha256_combined': digest(ann_files),
                           'turnover_panel': 'research/data/lake/reference/pit_panel/turnover.npz'},
          'method': {'identity': 'exact symbol and ISIN', 'window_days': 120,
                     'amount': 'exact explicit rupee-per-share amount set and stated interim/final/special type',
                     'time': 'later of exchange dissemination and sort_date; first next PIT session after complete terms, strictly before ex-date',
                     'liquidity': 'top 500 by prior 60-session mean rupee turnover',
                     'limitations': ['backfilled timestamp is not proof of contemporaneous retrieval', 'same amount does not prove same payout', 'dates are not independent trades', 'top-500 proxy does not prove fill size or SSF eligibility', 'no gross-edge estimate']},
          'announcement_coverage_by_year': {y: dict(c) for y, c in sorted(coverage.items())},
          'years': years, 'rejections': dict(rejections),
          'accepted_events': sorted(accepted, key=lambda a: (a['exdate'], a['symbol']))}
OUT.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
print(len(accepted), len({a['first_exchange_dissemination_ist'][:10] for a in accepted}))
