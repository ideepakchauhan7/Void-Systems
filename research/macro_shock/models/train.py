"""Walk-forward training, out-of-sample evaluation and the final fit.

For every (row type, horizon, model):

1. Time is split into `n_folds` test blocks after the first `min_train_fraction`
   of the history. A test block only ever sees a model trained on rows whose
   label window ENDED before the block starts, less a one-day embargo (labels
   overlap for multi-day horizons, so without purging the fold boundary leaks).
2. Inside the training window, the last `val_fraction` (purged the same way) is
   the early-stopping slice; the test block is never used for any choice.
3. Out-of-sample probabilities become an expected return and its spread: the
   mean and variance of the vol-scaled return within each bucket (training rows
   only), mixed by the probabilities and scaled back by the row's horizon vol.
4. Importance is the log-loss increase when a feature GROUP is shuffled within
   the test block, averaged over blocks. It answers "what matters at 1 day vs 1
   month" without per-feature noise.
5. A final model is fitted on everything for live use.

Every run is appended to runtime/macro_shock/trials.jsonl: the count of things
tried is what the backtest's deflated Sharpe corrects for.
"""
from __future__ import annotations

import hashlib
import json
import pickle
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from macro_shock.features.labels import effective_obs, sigma_scale
from macro_shock.models import tabular
from macro_shock.models.sequence import SeqModel
from macro_shock.models.tabular import K

SEQUENCE = ("lstm", "transformer")
EMBARGO = pd.Timedelta(days=1)


def make(name: str, cfg: dict):
    if name in SEQUENCE:
        return SeqModel(arch=name, **cfg["model"].get("sequence", {}))
    return tabular.make(name, cfg["model"].get("params"))


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y.astype(int)], 1e-12, None))))


def fold_edges(t0: pd.Series, cfg: dict) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    lo, hi = t0.min(), t0.max()
    first = lo + (hi - lo) * cfg["model"]["min_train_fraction"]
    edges = pd.date_range(first, hi, periods=cfg["model"]["n_folds"] + 1)
    return list(zip(edges[:-1], edges[1:]))


def bucket_stats(z: pd.Series, y: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    g = pd.DataFrame({"z": z, "y": y.astype(int)}).groupby("y")["z"]
    mu = g.mean().reindex(range(K)).fillna(0.0).to_numpy()
    var = g.var().reindex(range(K)).fillna(1.0).to_numpy()
    return mu, var


def _fit(name: str, cfg: dict, X: pd.DataFrame, y: pd.Series, t0: pd.Series, t1: pd.Series, train: pd.Series):
    """Fit on `train`, early-stopping on its purged last slice."""
    tt = t0[train]
    cut = tt.min() + (tt.max() - tt.min()) * (1 - cfg["model"]["val_fraction"])
    fit_rows = train & (t1 < cut - EMBARGO)
    val_rows = train & (t0 >= cut)
    m = make(name, cfg)
    if name in SEQUENCE:  # sequences need contiguous rows: fit on the whole window's rows, labels masked
        m.fit(X[fit_rows], y[fit_rows], X[val_rows], y[val_rows])
    else:
        m.fit(X[fit_rows], y[fit_rows], X[val_rows] if val_rows.sum() > 20 else None,
              y[val_rows] if val_rows.sum() > 20 else None)
    return m


def _predict(m, X: pd.DataFrame, rows: pd.Series, lookback_ctx: pd.DataFrame | None = None) -> np.ndarray:
    if isinstance(m, SeqModel):
        return m.predict_proba(X[rows], context=lookback_ctx)
    return m.predict_proba(X[rows])


def run(cfg: dict, ds: dict, horizon: str, name: str, log=print) -> dict:
    X, Y, rows, groups = ds["X"], ds["Y"], ds["rows"], ds["groups"]
    spec = cfg["horizons"][horizon]
    y, z, ret = Y[f"y_{horizon}"], Y[f"z_{horizon}"], Y[f"ret_{horizon}"]
    t0 = pd.to_datetime(rows["entry_ts"])
    t1 = pd.to_datetime(Y[f"t1_{horizon}"], utc=True).dt.tz_convert(t0.dt.tz)
    sigma_h = X["nifty_rv60"] * sigma_scale(spec)
    valid = y.notna() & sigma_h.notna()
    oos = []
    imp = []
    for a, b in fold_edges(t0[valid], cfg):
        test = valid & (t0 >= a) & (t0 < b)
        train = valid & (t1 < a - EMBARGO)
        if test.sum() < 10 or train.sum() < 200:
            continue
        m = _fit(name, cfg, X, y, t0, t1, train)
        start = int(np.flatnonzero(test.to_numpy())[0])
        ctx = X.iloc[max(0, start - 60):start]
        p = _predict(m, X, test, ctx)
        mu, var = bucket_stats(z[train], y[train])
        ez = p @ mu
        sz = np.sqrt(np.clip(p @ (var + mu ** 2) - ez ** 2, 1e-12, None))
        frame = pd.DataFrame(p, columns=[f"p{k}" for k in range(K)], index=X.index[test])
        frame["exp_ret"] = ez * sigma_h[test]
        frame["ret_sd"] = sz * sigma_h[test]
        oos.append(frame.assign(fold=str(a.date())))
        base = log_loss(p, y[test].to_numpy())
        rng = np.random.default_rng(0)
        drops = {}
        for g in sorted(set(groups.values())):
            cols = [c for c, gg in groups.items() if gg == g]
            Xp = X.copy()
            perm = rng.permutation(np.flatnonzero(test.to_numpy()))
            Xp.loc[test, cols] = X.iloc[perm][cols].to_numpy()
            drops[g] = log_loss(_predict(m, Xp, test, ctx), y[test].to_numpy()) - base
        imp.append(drops)
    if not oos:
        return {"horizon": horizon, "model": name, "status": "too little data"}
    oos = pd.concat(oos)
    yy, rr = y[oos.index].astype(int).to_numpy(), ret[oos.index]
    P = oos[[f"p{k}" for k in range(K)]].to_numpy()
    train_freq = np.bincount(y[valid].astype(int), minlength=K) / valid.sum()
    ll_model, ll_clim = log_loss(P, yy), log_loss(np.tile(train_freq, (len(yy), 1)), yy)
    ic = float(pd.Series(oos["exp_ret"]).corr(rr, method="spearman"))
    n_eff = effective_obs(t0[oos.index], t1[oos.index])
    metrics = {
        "horizon": horizon, "model": name, "row_type": rows["row_type"].iloc[0], "n_oos": int(len(oos)),
        "n_effective": n_eff, "log_loss": ll_model, "log_loss_climatology": ll_clim,
        "skill": 1 - ll_model / ll_clim, "accuracy": float((P.argmax(1) == yy).mean()),
        "hit_rate": float((np.sign(oos["exp_ret"]) == np.sign(rr)).mean()),
        "ic_spearman": ic, "ic_t_effective": ic * np.sqrt(max(n_eff - 2, 1)) / np.sqrt(max(1 - ic ** 2, 1e-9)),
        "tradable": n_eff >= cfg["model"]["min_effective_obs"],
        "oos_start": str(oos.index.min()), "folds": int(oos["fold"].nunique()),
    }
    importance = pd.DataFrame(imp).mean().sort_values(ascending=False)
    final = _fit(name, cfg, X, y, t0, t1, valid)
    mu, var = bucket_stats(z[valid], y[valid])
    out = cfg["runtime"] / "models" / metrics["row_type"] / horizon / name
    out.mkdir(parents=True, exist_ok=True)
    oos.join(rows[["ts", "entry_ts"]]).to_parquet(out / "oos.parquet")
    importance.rename("logloss_increase").to_csv(out / "group_importance.csv")
    try:
        final.importance().sort_values(ascending=False).head(40).rename("importance").to_csv(out / "feature_importance.csv")
    except (AttributeError, ValueError):
        pass
    with open(out / "final.pkl", "wb") as f:
        pickle.dump({"model": final, "features": list(X.columns), "bucket_mu": mu, "bucket_var": var,
                     "horizon": horizon, "spec": spec, "metrics": metrics}, f)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    trial = {"at": datetime.now(timezone.utc).isoformat(), "kind": "model", **metrics,
             "features_hash": hashlib.sha1(",".join(X.columns).encode()).hexdigest()[:12]}
    with open(cfg["runtime"] / "trials.jsonl", "a") as f:
        f.write(json.dumps(trial, default=str) + "\n")
    log(f"{metrics['row_type']:7s} {horizon:5s} {name:11s} n={metrics['n_oos']:5d} eff={n_eff:4d} "
        f"skill={metrics['skill']:+.3f} hit={metrics['hit_rate']:.3f} IC={ic:+.3f} top={list(importance.index[:3])}")
    return metrics


def load_final(cfg: dict, row_type: str, horizon: str, name: str) -> dict:
    with open(cfg["runtime"] / "models" / row_type / horizon / name / "final.pkl", "rb") as f:
        return pickle.load(f)


def load_oos(cfg: dict, row_type: str, horizon: str, name: str) -> pd.DataFrame:
    return pd.read_parquet(cfg["runtime"] / "models" / row_type / horizon / name / "oos.parquet")


def predict(bundle: dict, X: pd.DataFrame, context: pd.DataFrame | None = None) -> pd.DataFrame:
    """Live inference with a final model: probabilities, expected return, spread."""
    Xf = X.reindex(columns=bundle["features"])
    m = bundle["model"]
    p = m.predict_proba(Xf, context=None if context is None else context.reindex(columns=bundle["features"])) \
        if isinstance(m, SeqModel) else m.predict_proba(Xf)
    mu, var = bundle["bucket_mu"], bundle["bucket_var"]
    ez = p @ mu
    sz = np.sqrt(np.clip(p @ (var + mu ** 2) - ez ** 2, 1e-12, None))
    sig = X["nifty_rv60"].to_numpy() * sigma_scale(bundle["spec"])
    out = pd.DataFrame(p, columns=[f"p{k}" for k in range(K)], index=X.index)
    return out.assign(exp_ret=ez * sig, ret_sd=sz * sig)
