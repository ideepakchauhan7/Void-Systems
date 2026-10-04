"""Tabular classifiers over the five direction buckets.

Every model exposes fit(X, y, X_val, y_val) and predict_proba(X) -> (n, 5), and
always returns all five columns even if a training fold never saw a bucket.

* logit    -- multinomial logistic regression (scikit-learn), L2
* ordinal  -- cumulative-logit ordinal regression, L2 (scipy): uses the fact that
              strong_down < mild_down < flat < mild_up < strong_up
* xgboost, lightgbm, catboost -- shallow, heavily regularised boosted trees with
              early stopping on the validation slice (the last part of the
              training window, never the test fold)
* ensemble -- mean of the members' probabilities
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

K = 5


def _expand(proba: np.ndarray, classes) -> np.ndarray:
    out = np.zeros((len(proba), K))
    out[:, np.asarray(classes, int)] = proba
    return out / out.sum(axis=1, keepdims=True)


class _Scaled:
    """Median imputation and standardisation fitted on the training rows only."""

    def _fit_scale(self, X: pd.DataFrame) -> np.ndarray:
        self.cols = list(X.columns)
        self.med = X.median()
        self.mu = X.fillna(self.med).mean()
        self.sd = X.fillna(self.med).std().replace(0.0, 1.0).fillna(1.0)
        return self._scale(X)

    def _scale(self, X: pd.DataFrame) -> np.ndarray:
        Z = ((X[self.cols].fillna(self.med) - self.mu) / self.sd).to_numpy(float)
        return np.clip(np.nan_to_num(Z), -5, 5)


def _val_loss(model, X_val, y_val) -> float:
    p = model.predict_proba(X_val)
    return float(-np.mean(np.log(np.clip(p[np.arange(len(y_val)), y_val.astype(int).to_numpy()], 1e-12, None))))


def _choose(make_model, grid, X, y, X_val, y_val):
    """Penalty chosen on the validation slice (the end of the training window),
    never on the test fold; without a slice the middle of the grid is used."""
    if X_val is None or len(X_val) < 20:
        return make_model(grid[len(grid) // 2]).fit(X, y)
    fits = [make_model(g).fit(X, y) for g in grid]
    best = min(fits, key=lambda m: _val_loss(m, X_val, y_val))
    best.grid_losses = {g: _val_loss(m, X_val, y_val) for g, m in zip(grid, fits)}
    return best


class Logit(_Scaled):
    GRID = (0.001, 0.003, 0.01, 0.03, 0.1)

    def __init__(self, C: float | None = None):
        self.C = C

    def fit(self, X, y, X_val=None, y_val=None):
        if self.C is None:
            chosen = _choose(lambda c: Logit(c), self.GRID, X, y, X_val, y_val)
            self.__dict__.update(chosen.__dict__)
            return self
        from sklearn.linear_model import LogisticRegression
        self.m = LogisticRegression(C=self.C, max_iter=2000).fit(self._fit_scale(X), y.astype(int))
        return self

    def predict_proba(self, X):
        return _expand(self.m.predict_proba(self._scale(X)), self.m.classes_)

    def importance(self) -> pd.Series:
        return pd.Series(np.abs(self.m.coef_).mean(axis=0), index=self.cols)


class Ordinal(_Scaled):
    """P(y <= k) = sigmoid(theta_k - x.beta); thresholds kept increasing by
    parametrising their gaps as exp(a)."""

    GRID = (30.0, 100.0, 300.0, 1000.0, 3000.0)

    def __init__(self, l2: float | None = None):
        self.l2 = l2

    def _unpack(self, w, d):
        beta, a = w[:d], w[d:]
        return beta, np.concatenate([[a[0]], a[0] + np.cumsum(np.exp(a[1:]))])

    def _nll(self, w, Z, y):
        d = Z.shape[1]
        beta, theta = self._unpack(w, d)
        eta = Z @ beta
        cdf = expit(theta[None, :] - eta[:, None])                    # (n, K-1)
        cdf = np.hstack([np.zeros((len(Z), 1)), cdf, np.ones((len(Z), 1))])
        p = np.clip(cdf[np.arange(len(Z)), y + 1] - cdf[np.arange(len(Z)), y], 1e-12, None)
        pdf = cdf * (1 - cdf)
        f_hi, f_lo = pdf[np.arange(len(Z)), y + 1], pdf[np.arange(len(Z)), y]
        g_eta = (f_hi - f_lo) / p                                      # d(-log p)/d eta
        g_beta = Z.T @ g_eta + self.l2 * beta
        g_theta = np.zeros(K - 1)
        np.add.at(g_theta, np.minimum(y, K - 2), -f_hi / p * (y < K - 1))
        np.add.at(g_theta, np.maximum(y - 1, 0), f_lo / p * (y > 0))
        # chain rule into (a0, log-gaps)
        jac = np.tril(np.ones((K - 1, K - 1)))
        jac[:, 1:] *= np.exp(w[d + 1:])[None, :]
        return -np.log(p).sum() + 0.5 * self.l2 * beta @ beta, np.concatenate([g_beta, g_theta @ jac])

    def fit(self, X, y, X_val=None, y_val=None):
        if self.l2 is None:
            chosen = _choose(lambda g: Ordinal(g), self.GRID, X, y, X_val, y_val)
            self.__dict__.update(chosen.__dict__)
            return self
        Z = self._fit_scale(X)
        y = y.astype(int).to_numpy() if hasattr(y, "to_numpy") else np.asarray(y, int)
        w0 = np.concatenate([np.zeros(Z.shape[1]), [-1.0], np.log(np.full(K - 2, 0.7))])
        self.w = minimize(self._nll, w0, args=(Z, y), jac=True, method="L-BFGS-B").x
        return self

    def predict_proba(self, X):
        Z = self._scale(X)
        beta, theta = self._unpack(self.w, Z.shape[1])
        cdf = np.hstack([np.zeros((len(Z), 1)), expit(theta[None, :] - (Z @ beta)[:, None]), np.ones((len(Z), 1))])
        return np.clip(np.diff(cdf, axis=1), 1e-9, None)

    def importance(self) -> pd.Series:
        return pd.Series(np.abs(self.w[:len(self.cols)]), index=self.cols)


class _Boosted:
    def predict_proba(self, X):
        return _expand(self.m.predict_proba(X[self.cols]), self.classes)

    def _prep(self, X, y):
        self.cols = list(X.columns)
        self.classes = np.unique(y.astype(int))
        self.remap = {c: i for i, c in enumerate(self.classes)}
        return y.astype(int).map(self.remap)


class XGB(_Boosted):
    def fit(self, X, y, X_val=None, y_val=None):
        from xgboost import XGBClassifier
        yy = self._prep(X, y)
        val = X_val is not None and y_val.astype(int).isin(self.classes).all()
        self.m = XGBClassifier(n_estimators=600, max_depth=3, learning_rate=0.03, subsample=0.8,
                               colsample_bytree=0.6, min_child_weight=20, reg_lambda=5.0,
                               tree_method="hist", early_stopping_rounds=50 if val else None, verbosity=0)
        self.m.fit(X, yy, eval_set=[(X_val[self.cols], y_val.astype(int).map(self.remap))] if val else None, verbose=False)
        return self

    def importance(self):
        return pd.Series(self.m.feature_importances_, index=self.cols)


class LGBM(_Boosted):
    def fit(self, X, y, X_val=None, y_val=None):
        import lightgbm as lgb
        yy = self._prep(X, y)
        val = X_val is not None and y_val.astype(int).isin(self.classes).all()
        self.m = lgb.LGBMClassifier(n_estimators=800, num_leaves=7, learning_rate=0.02, min_child_samples=40,
                                    colsample_bytree=0.6, subsample=0.8, subsample_freq=1, reg_lambda=5.0, verbose=-1)
        self.m.fit(X, yy, eval_set=[(X_val[self.cols], y_val.astype(int).map(self.remap))] if val else None,
                   callbacks=[lgb.early_stopping(50, verbose=False)] if val else None)
        return self

    def importance(self):
        return pd.Series(self.m.booster_.feature_importance("gain"), index=self.cols)


class Cat(_Boosted):
    def fit(self, X, y, X_val=None, y_val=None):
        from catboost import CatBoostClassifier
        yy = self._prep(X, y)
        val = X_val is not None and y_val.astype(int).isin(self.classes).all()
        self.m = CatBoostClassifier(iterations=800, depth=4, learning_rate=0.03, l2_leaf_reg=10.0,
                                    loss_function="MultiClass", verbose=0, thread_count=4, allow_writing_files=False)
        self.m.fit(X, yy, eval_set=(X_val[self.cols], y_val.astype(int).map(self.remap)) if val else None,
                   early_stopping_rounds=50 if val else None)
        return self

    def importance(self):
        return pd.Series(self.m.get_feature_importance(), index=self.cols)


class Ensemble:
    def __init__(self, members: list):
        self.members = members

    def fit(self, X, y, X_val=None, y_val=None):
        for m in self.members:
            m.fit(X, y, X_val, y_val)
        return self

    def predict_proba(self, X):
        return np.mean([m.predict_proba(X) for m in self.members], axis=0)

    def importance(self):
        parts = [m.importance() for m in self.members]
        return pd.concat([p / p.sum() for p in parts], axis=1).mean(axis=1)


REGISTRY = {"logit": Logit, "ordinal": Ordinal, "xgboost": XGB, "lightgbm": LGBM, "catboost": Cat}


def make(name: str, params: dict | None = None):
    if name == "ensemble":
        return Ensemble([make(n, params) for n in ("ordinal", "xgboost", "lightgbm", "catboost")])
    return REGISTRY[name](**(params or {}).get(name, {}))
