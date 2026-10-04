"""Metrics, scenario analysis, stress tests, the event study and the HTML report.

The deflated Sharpe (Bailey & Lopez de Prado 2014) asks: given how many
configurations were tried (runtime/macro_shock/trials.jsonl), how likely is it
that this one's true Sharpe is above zero? A raw Sharpe picked from many
backtests is guaranteed to look good.
"""
from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, skew

from macro_shock.backtest import engine

EULER = 0.5772156649015329
SESSIONS_PER_YEAR = 252


def deflated_sharpe(daily: pd.Series, trial_sharpes: list[float]) -> dict:
    x = daily.to_numpy(float)
    n = len(x)
    if n < 20 or x.std() == 0:
        return {"deflated_probability": np.nan, "n_trials": len(trial_sharpes)}
    sr = x.mean() / x.std(ddof=1)
    trials = [t for t in trial_sharpes if np.isfinite(t)]
    N = max(len(trials), 1)
    var = np.var(trials, ddof=1) if len(trials) > 1 else 0.0
    sr0 = np.sqrt(var) * ((1 - EULER) * norm.ppf(1 - 1 / N) + EULER * norm.ppf(1 - 1 / (N * np.e))) if N > 1 else 0.0
    g3, g4 = skew(x), kurtosis(x, fisher=False)
    denom = np.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-9))
    return {"sharpe_per_day": sr, "benchmark_sharpe_per_day": sr0, "n_trials": N,
            "deflated_probability": float(norm.cdf((sr - sr0) * np.sqrt(n - 1) / denom))}


def metrics(res: dict, cfg: dict, trial_sharpes: list[float] | None = None) -> dict:
    """Returns are on EQUITY (capital + P&L so far), so they compound as sizing does."""
    t, pnl = res["trades"], res["daily_pnl"]
    capital = cfg["capital_inr"]
    if t.empty:
        return {"trades": 0}
    equity = capital + pnl.cumsum()
    r = pnl / equity.shift(1).fillna(capital)
    dd = equity / equity.cummax() - 1
    down = r[r < 0]
    tail = r.sort_values().head(max(1, int(0.05 * len(r))))
    years = max(len(r) / SESSIONS_PER_YEAR, 1e-9)
    out = {
        "trades": int(len(t)), "futures_trades": int((t["instrument"] == "future").sum()),
        "option_trades": int(t["instrument"].isin(["CE", "PE"]).sum()),
        "hit_rate": float((t["net_inr"] > 0).mean()),
        "avg_net_inr": float(t["net_inr"].mean()), "avg_return_on_risk": float(t["return_on_risk"].mean()),
        "avg_index_move_pct": float(t["index_move_pct"].mean()),
        "final_equity_inr": float(equity.iloc[-1]), "total_net_inr": float(t["net_inr"].sum()),
        "total_cost_inr": float(t["cost_inr"].sum()),
        "cagr_pct": float(((equity.iloc[-1] / capital) ** (1 / years) - 1) * 100) if equity.iloc[-1] > 0 else -100.0,
        "sharpe": float(r.mean() / r.std() * np.sqrt(SESSIONS_PER_YEAR)) if r.std() > 0 else np.nan,
        "sortino": float(r.mean() / down.std() * np.sqrt(SESSIONS_PER_YEAR)) if len(down) > 1 else np.nan,
        "max_drawdown_pct": float(dd.min() * 100),
        "cvar5_daily_pct": float(tail.mean() * 100), "skew_daily": float(skew(r)) if len(r) > 2 else np.nan,
        "worst_trade_inr": float(t["net_inr"].min()), "best_trade_inr": float(t["net_inr"].max()),
        "exit_reasons": t["exit_reason"].value_counts().to_dict(),
        "trades_by_year": pd.to_datetime(t["entry_ts"]).dt.year.value_counts().sort_index().to_dict(),
        # every time the drawdown crossed the halt limit (live would have stopped at the first one)
        "halts": [(str(pd.Timestamp(ts).date()), dd) for ts, dd in res.get("halts", [])],
    }
    out.update(deflated_sharpe(r[r != 0] if (r != 0).sum() > 20 else r, trial_sharpes or []))
    return out


def by(res: dict, key: str) -> pd.DataFrame:
    t = res["trades"]
    if t.empty:
        return pd.DataFrame()
    g = t.groupby(key)
    return pd.DataFrame({"trades": g.size(), "hit_rate": g["net_inr"].apply(lambda x: (x > 0).mean()),
                         "avg_net_inr": g["net_inr"].mean(), "total_net_inr": g["net_inr"].sum(),
                         "avg_return_on_risk": g["return_on_risk"].mean(),
                         "worst_inr": g["net_inr"].min(), "best_inr": g["net_inr"].max()}).round(2)


def trial_sharpes(cfg: dict) -> list[float]:
    path = cfg["runtime"] / "trials.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [r["sharpe_per_day"] for r in rows if r.get("kind") == "backtest" and r.get("sharpe_per_day") is not None]


def record_trial(cfg: dict, name: str, m: dict) -> None:
    with open(cfg["runtime"] / "trials.jsonl", "a") as f:
        f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "kind": "backtest", "name": name,
                            **{k: v for k, v in m.items() if not isinstance(v, dict)}}, default=str) + "\n")


def scenarios(cfg: dict, src: dict, decisions: pd.DataFrame) -> pd.DataFrame:
    """The standard scenario grid: by theme, by style, and stress (costs x2,
    half fills, dropping 2020, dropping the largest-VIX regime)."""
    themes = sorted(t for t in decisions["trigger_theme"].unique() if t != "none")
    grid = {"base": engine.Params()}
    grid.update({f"theme={t}": engine.Params(themes=(t,)) for t in themes})
    grid.update({f"style={s}": engine.Params(styles=(s,)) for s in decisions["style"].unique()})
    grid.update({"stress: costs x2": engine.Params(cost_mult=2.0),
                 "stress: costs x3": engine.Params(cost_mult=3.0),
                 "stress: half fills": engine.Params(fill_ratio=0.5),
                 "stress: without 2020": engine.Params(exclude=(("2020-01-01", "2020-12-31"),)),
                 "stress: without 2022": engine.Params(exclude=(("2022-01-01", "2022-12-31"),))})
    rows = {}
    for name, p in grid.items():
        m = metrics(engine.run(cfg, src, decisions, p), cfg)
        rows[name] = {k: m.get(k) for k in ("trades", "hit_rate", "avg_net_inr", "final_equity_inr", "cagr_pct",
                                            "sharpe", "max_drawdown_pct")}
    return pd.DataFrame(rows).T


def event_study(events: dict, sessions: dict, horizons=("m15", "h1", "d1", "d3", "d5", "d21")) -> pd.DataFrame:
    """Mean NIFTY reaction after events, by theme and severity, against a matched
    control: pre-open session rows in the same India-VIX tercile with no event
    feature active. `excess` = event mean - control mean (bps), `t` its Welch
    t-statistic; `abs_ratio` = mean |move| after events / control's (1 = no
    extra volatility)."""
    edges = sessions["X"]["vix"].quantile([1 / 3, 2 / 3]).to_numpy()
    def tercile(v):
        return np.digitize(v, edges)
    evt_cols = [c for c in sessions["X"] if c.startswith("evt_") and not c.endswith("_signed")]
    quiet = (sessions["X"][evt_cols].fillna(0).sum(axis=1) == 0)
    ctrl = sessions["Y"][quiet].assign(t=tercile(sessions["X"]["vix"][quiet]))
    ev = events["rows"][["trigger_theme", "trigger_severity"]].join(events["Y"]).assign(t=tercile(events["X"]["vix"]))
    out = []
    for (theme, sev), g in ev.groupby(["trigger_theme", "trigger_severity"]):
        if len(g) < 8:
            continue
        rec = {"theme": theme, "severity": sev, "n": len(g)}
        for h in horizons:
            r = g[f"ret_{h}"].dropna() * 1e4
            if len(r) < 8:
                continue
            c = ctrl[ctrl["t"].isin(g.loc[r.index, "t"].unique())][f"ret_{h}"].dropna() * 1e4
            ca = ctrl.loc[c.index, f"abs_{h}"].mean() * 1e4
            se = np.sqrt(r.var() / len(r) + c.var() / max(len(c), 1))
            rec[f"{h}_excess_bps"] = round(r.mean() - c.mean(), 1)
            rec[f"{h}_t"] = round((r.mean() - c.mean()) / se, 2) if se > 0 else np.nan
            rec[f"{h}_abs_ratio"] = round(g.loc[r.index, f"abs_{h}"].mean() * 1e4 / ca, 2) if ca else np.nan
        out.append(rec)
    return pd.DataFrame(out).sort_values(["theme", "severity"]) if out else pd.DataFrame()


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    return base64.b64encode(buf.getvalue()).decode()


def report(path, cfg: dict, res: dict, m: dict, scen: pd.DataFrame | None = None,
           model_table: pd.DataFrame | None = None, importance: pd.DataFrame | None = None,
           study: pd.DataFrame | None = None, pricing: pd.DataFrame | None = None) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    imgs = []
    t = res["trades"]
    if not t.empty:
        fig, ax = plt.subplots(figsize=(10, 3.6))
        res["equity"].plot(ax=ax, color="#1D9E75", label="equity (all styles)")
        for style, g in t.groupby("style"):
            s = cfg["capital_inr"] + g.groupby(pd.to_datetime(g["exit_ts"]).dt.tz_localize(None).dt.normalize())["net_inr"].sum().cumsum()
            s.plot(ax=ax, lw=1, alpha=0.8, label=style)
        ax.set_title("Equity (INR)")
        ax.legend(fontsize=8)
        imgs.append(_png(fig))
        plt.close(fig)
        fig, ax = plt.subplots(figsize=(10, 2.6))
        eq = res["equity"]
        ((eq / eq.cummax() - 1) * 100).plot(ax=ax, color="#D85A30")
        ax.set_title("Drawdown (% of equity peak)")
        imgs.append(_png(fig))
        plt.close(fig)

    def table(df):
        return "" if df is None or len(df) == 0 else df.to_html(float_format=lambda v: f"{v:,.3f}", border=0)

    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Macro-shock backtest</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#222}}
table{{border-collapse:collapse;font-size:13px;margin:8px 0 24px}}td,th{{padding:4px 10px;border-bottom:1px solid #ddd;text-align:right}}
h2{{font-weight:500;margin-top:32px}}</style></head><body>
<h1>Macro-shock NIFTY F&amp;O backtest</h1><p>Generated {datetime.now().isoformat(timespec='minutes')}. Out-of-sample
predictions only. Signals from the NIFTY 50 index; trades in NIFTY futures or bought NIFTY options. Starting capital
INR {cfg['capital_inr']:,}, sizes compound with equity; lot {cfg['instrument']['lot_size']}. Costs from india_costs
(futures on notional, options on premium) plus {cfg['instrument']['slippage_bps']} bps futures slippage and
{cfg['fno']['option_slippage_pct']}% option half-spread a side. Option prices are Black-Scholes with IV calibrated to
India VIX on 2019-2025 bhavcopy prices; see the pricing-validation table for its error.</p>
<h2>Summary</h2>{table(pd.Series({k: v for k, v in m.items() if not isinstance(v, dict)}).to_frame('value'))}
{''.join(f'<img src="data:image/png;base64,{i}" width="100%">' for i in imgs)}
<h2>By style</h2>{table(by(res, 'style'))}<h2>By horizon</h2>{table(by(res, 'horizon'))}
<h2>By instrument</h2>{table(by(res, 'instrument'))}
<h2>By option pricing source (real Upstox bars vs model)</h2>{table(by(res, 'pricing'))}
<h2>By theme (triggering event)</h2>{table(by(res, 'theme'))}
<h2>Option pricing model vs real NIFTY option closes (2019-2025)</h2>{table(pricing)}
<h2>Scenarios and stress</h2>{table(scen)}
<h2>Models (walk-forward, out-of-sample)</h2>{table(model_table)}
<h2>What drives each horizon (log-loss increase when a feature group is shuffled)</h2>{table(importance)}
<h2>Event study: mean signed NIFTY reaction by theme and severity</h2>{table(study)}
</body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html)
