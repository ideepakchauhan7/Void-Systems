"""Command line for the macro-shock pipeline.

    PY=research/macro_shock/.venv/bin/python
    $PY research/macro_shock/cli.py fetch                 # FRED, options PCR, GDELT history
    $PY research/macro_shock/cli.py encode-text           # FinBERT over GDELT headlines (GPU)
    $PY research/macro_shock/cli.py build                 # decision rows, features, labels
    $PY research/macro_shock/cli.py train                 # every model x horizon, walk-forward
    $PY research/macro_shock/cli.py backtest              # backtest, scenarios, event study, HTML report
    $PY research/macro_shock/cli.py backtest --latency 60 --cost-mult 2
    $PY research/macro_shock/cli.py sweep                 # declared threshold sensitivity (counted as trials)
    $PY research/macro_shock/cli.py events                # dump the event database to CSV
    $PY research/macro_shock/cli.py live [--once]         # near-real-time loop (paper / sandbox / live)
"""
from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

# Run as a script, sys.path[0] is this directory, where macro_shock/data would
# shadow the repo's `data` package; point it at research/ instead.
sys.path[0] = str(Path(__file__).resolve().parents[1])

import pandas as pd  # noqa: E402

from macro_shock import load_config  # noqa: E402


def _datasets(cfg: dict, latency: float | None, rebuild: bool = False) -> tuple[dict, dict]:
    from macro_shock.features import build
    lat = cfg["latency_minutes"] if latency is None else latency
    path = cfg["runtime"] / "features" / f"datasets_lat{lat:g}.pkl"
    src = build.load_sources(cfg)
    if path.exists() and not rebuild:
        return src, pickle.loads(path.read_bytes())
    ds = {rt: build.dataset(cfg, src, rt, lat) for rt in ("session", "event")}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps(ds))
    return src, ds


def cmd_fetch(cfg, a):
    from macro_shock.data import flows, macro, market, news, nse_fo, nsdl
    market.global_levels(cfg, refresh=True)
    nse_fo.backfill(cfg)   # 2026+ F&O bhavcopy and participant OI; files on disk are never refetched
    macro.releases(cfg, refresh=True)
    flows.options(cfg)
    nsdl.backfill(cfg)   # resumable; only missing months and the current month are fetched
    news.backfill(cfg, a.start or cfg["gdelt"]["start"], a.end or str(pd.Timestamp.now().date() + pd.Timedelta(days=1)))


def cmd_fetch_options(cfg, a):
    """Real 1-minute candles for expired NIFTY options (Upstox Plus + today's token)."""
    from macro_shock.data import market, option_history
    option_history.backfill(cfg, market.daily(cfg, cfg["market"]["nifty"]), start=a.start,
                            log=lambda m: print(m, flush=True))
    print(option_history.coverage(cfg))


def cmd_validate_options(cfg, a):
    """Pricing model vs real Upstox minute prices (needs fetch-options first)."""
    from macro_shock.data import options
    from macro_shock.features import build
    src = build.load_sources(cfg)
    print(options.validate_minute(cfg, src, options.load_calibration(cfg)).to_string())


def cmd_encode_text(cfg, a):
    from macro_shock.models import text
    s = text.scores(cfg)
    print(f"{len(s):,} headline rows scored")


def cmd_build(cfg, a):
    _, ds = _datasets(cfg, a.latency, rebuild=True)
    for rt, d in ds.items():
        print(rt, d["X"].shape, "features by group:", pd.Series(d["groups"]).value_counts().to_dict())


def cmd_train(cfg, a):
    from macro_shock.models import train
    _, ds = _datasets(cfg, a.latency)
    rows = []
    for rt in ("session", "event"):
        if a.row_type and rt != a.row_type:
            continue
        models = a.models.split(",") if a.models else cfg["model"][f"{rt}_models"]
        horizons = a.horizons.split(",") if a.horizons else cfg["model"][f"{rt}_horizons"]
        for h in horizons:
            for m in models:
                if m in train.SEQUENCE and rt != "session":
                    continue
                rows.append(train.run(cfg, ds[rt], h, m))
    table = pd.DataFrame(rows)
    out = cfg["runtime"] / "models" / "summary.csv"
    table.to_csv(out, index=False)
    print(table[["row_type", "horizon", "model", "n_oos", "n_effective", "skill", "hit_rate", "ic_spearman", "tradable"]]
          .to_string(index=False))


def cmd_backtest(cfg, a):
    from macro_shock.backtest import analysis, engine
    from macro_shock.models import train
    src, ds = _datasets(cfg, a.latency)
    model = a.model or cfg["model"]["signal_model"]
    oos = {}
    for style, s in cfg["styles"].items():
        for h in [s["primary"], *s.get("confirm", [])]:
            try:
                oos[(s["rows"], h)] = train.load_oos(cfg, s["rows"], h, model)
            except FileNotFoundError:
                pass
    decisions = engine.decisions_frame(cfg, ds, oos)
    params = engine.Params(cost_mult=a.cost_mult, fill_ratio=a.fill_ratio, real_options=not a.model_options,
                           enforce_halt=a.enforce_halt,
                           themes=tuple(a.themes.split(",")) if a.themes else None,
                           styles=tuple(a.styles.split(",")) if a.styles else None)
    res = engine.run(cfg, src, decisions, params)
    name = (f"{model} lat={a.latency or cfg['latency_minutes']} cost={a.cost_mult} fill={a.fill_ratio} "
            f"themes={a.themes} styles={a.styles} overlays={'+'.join(cfg['overlays']) or 'none'} "
            f"options={'model' if a.model_options else 'real+model'} halt={'on' if a.enforce_halt else 'recorded'}")
    m = analysis.metrics(res, cfg, analysis.trial_sharpes(cfg))
    analysis.record_trial(cfg, name, m)
    scen = analysis.scenarios(cfg, src, decisions) if not a.quick else None
    summary = cfg["runtime"] / "models" / "summary.csv"
    models = pd.read_csv(summary) if summary.exists() else None
    imp = {}
    for d in sorted((cfg["runtime"] / "models").glob(f"*/*/{model}/group_importance.csv")):
        imp[f"{d.parts[-4]}/{d.parts[-3]}"] = pd.read_csv(d, index_col=0)["logloss_increase"]
    study = analysis.event_study(ds["event"], ds["session"])
    tag = "_".join(Path(o).stem for o in cfg["overlays"]) or "base"
    out = cfg["runtime"] / "backtests" / f"report_{tag}_{pd.Timestamp.now():%Y%m%d_%H%M%S}.html"
    val = cfg["runtime"] / "cache" / "option_pricing_validation.csv"
    if not val.exists():
        from macro_shock.data import options
        options.validate(cfg, src["option_chain"], src["vix"]["close"], options.load_calibration(cfg))
    pricing = pd.read_csv(val)
    analysis.report(out, cfg, res, m, scen, models, pd.DataFrame(imp).T.round(4) if imp else None, study, pricing)
    res["trades"].to_csv(out.with_suffix(".trades.csv"), index=False)
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()})
    print(analysis.by(res, "style").to_string())
    if "pricing" in res["trades"]:
        print(analysis.by(res, "pricing").to_string())
    if scen is not None:
        print(scen.to_string())
    print(f"report: {out}")


def cmd_sweep(cfg, a):
    """Declared sensitivity sweep: every style's min_prob_edge x each multiplier.
    Each run is recorded as a backtest trial, so the deflated Sharpe of every
    result (and of any later backtest) pays for having looked."""
    import copy
    from macro_shock.backtest import analysis, engine
    from macro_shock.models import train
    src, ds = _datasets(cfg, a.latency)
    model = cfg["model"]["signal_model"]
    rows = {}
    for mult in [float(x) for x in a.multipliers.split(",")]:
        c = copy.deepcopy(cfg)
        for s in c["styles"].values():
            s["min_prob_edge"] = round(s["min_prob_edge"] * mult, 4)
        oos = {}
        for s in c["styles"].values():
            for h in [s["primary"], *s.get("confirm", [])]:
                try:
                    oos[(s["rows"], h)] = train.load_oos(c, s["rows"], h, model)
                except FileNotFoundError:
                    pass
        res = engine.run(c, src, engine.decisions_frame(c, ds, oos))
        m = analysis.metrics(res, c, analysis.trial_sharpes(cfg))
        analysis.record_trial(cfg, f"sweep min_prob_edge x{mult}", m)
        rows[f"x{mult}"] = {k: m.get(k) for k in ("trades", "hit_rate", "final_equity_inr", "cagr_pct", "sharpe",
                                                  "max_drawdown_pct")}
    trials = analysis.trial_sharpes(cfg)
    table = pd.DataFrame(rows).T
    table["n_trials_so_far"] = len(trials)
    out = cfg["runtime"] / "backtests" / f"sweep_{pd.Timestamp.now():%Y%m%d_%H%M%S}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out)
    print(table.to_string())
    print(f"written: {out}  (sensitivity only: pick nothing from it without re-running the deflated test)")


def cmd_events(cfg, a):
    from macro_shock.features import build
    src = build.load_sources(cfg)
    out = cfg["runtime"] / "events.csv"
    src["events"].to_csv(out, index=False)
    print(src["events"].groupby(["source", "theme"]).size().to_string())
    print(f"written: {out}")


def cmd_live(cfg, a):
    from macro_shock.live import run
    if a.mode:
        cfg["live"]["mode"] = a.mode
    run.loop(cfg, once=a.once)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config")
    p.add_argument("--overlay", action="append", default=[],
                   help="config overlay (name in config/improvements/ or a path); repeatable")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--start")
    f.add_argument("--end")
    sub.add_parser("encode-text")
    sub.add_parser("validate-options")
    fo = sub.add_parser("fetch-options")
    fo.add_argument("--start", default="2024-10-01")
    for name in ("build", "train", "backtest"):
        s = sub.add_parser(name)
        s.add_argument("--latency", type=float)
    t = sub.choices["train"]
    t.add_argument("--models")
    t.add_argument("--horizons")
    t.add_argument("--row-type", choices=("session", "event"))
    b = sub.choices["backtest"]
    b.add_argument("--model")
    b.add_argument("--cost-mult", type=float, default=1.0)
    b.add_argument("--fill-ratio", type=float)
    b.add_argument("--themes")
    b.add_argument("--styles")
    b.add_argument("--quick", action="store_true", help="skip the scenario grid")
    b.add_argument("--model-options", action="store_true", help="price every option with the model, ignoring real bars")
    b.add_argument("--enforce-halt", action="store_true", help="stop trading for good at the drawdown halt, as live does")
    sw = sub.add_parser("sweep")
    sw.add_argument("--latency", type=float)
    sw.add_argument("--multipliers", default="0.5,0.75,1.0,1.25,1.5")
    sub.add_parser("events")
    lv = sub.add_parser("live")
    lv.add_argument("--once", action="store_true")
    lv.add_argument("--mode", choices=("paper", "sandbox", "live"))
    a = p.parse_args(argv)
    cfg = load_config(a.config, a.overlay)
    {"fetch": cmd_fetch, "fetch-options": cmd_fetch_options, "validate-options": cmd_validate_options, "encode-text": cmd_encode_text, "build": cmd_build, "train": cmd_train,
     "backtest": cmd_backtest, "sweep": cmd_sweep, "events": cmd_events, "live": cmd_live}[a.cmd](cfg, a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
