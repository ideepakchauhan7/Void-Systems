"""Causal, multi-sleeve PPO budget environment for offline research.

Rows are decision-time feature snapshots. ``strategy_returns[t]`` is the
validated return earned over the *following* interval, never the interval that
produced features at row t. Sleeve returns include their fill-level cost model;
the optional environment charge applies only to changes in sleeve budget.
Actions are budget multipliers for validated sleeves; this environment emits no
orders. NaN features are represented by a separate missingness mask.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
    _GymEnv = gym.Env
except ImportError:  # VOID's base research environment intentionally omits SB3 dependencies.
    gym = None
    spaces = None
    _GymEnv = object


@dataclass(frozen=True)
class BudgetEnvConfig:
    initial_equity: float = 1.0
    max_sleeve_multiplier: float = 1.0
    max_total_multiplier: float = 1.0
    # Strategy returns must already include their own fill-level costs. This
    # separate charge represents only controller allocation changes.
    budget_turnover_cost_bps: float = 0.0
    turnover_penalty: float = 0.0


def project_budget(action, *, sleeve_count: int, max_sleeve_multiplier: float, max_total_multiplier: float):
    """Deterministically clamp an action to non-negative sleeve/book limits."""
    target = np.asarray(action, dtype=np.float64)
    if target.shape != (sleeve_count,) or not np.isfinite(target).all():
        raise ValueError("action must have one finite multiplier per sleeve")
    if max_sleeve_multiplier < 0 or max_total_multiplier < 0:
        raise ValueError("budget limits must be non-negative")
    if not math.isfinite(max_sleeve_multiplier) or not math.isfinite(max_total_multiplier):
        raise ValueError("budget limits must be finite")
    target = np.clip(target, 0.0, max_sleeve_multiplier)
    total = target.sum()
    if total > max_total_multiplier and total > 0:
        target *= max_total_multiplier / total
    return target


class PPOBudgetEnv(_GymEnv):
    """Gymnasium-compatible API; Gymnasium is required only at construction."""

    metadata = {"render_modes": []}

    def __init__(self, features, strategy_returns, *, portfolio_state,
                 config: BudgetEnvConfig = BudgetEnvConfig(), portfolio_feasibility):
        if gym is None:
            raise RuntimeError("Install an exact Gymnasium pin in VOID's existing .venv before PPO use")
        if not isinstance(config, BudgetEnvConfig):
            raise TypeError("config must be BudgetEnvConfig")
        if not callable(portfolio_feasibility):
            raise ValueError("a full-book portfolio feasibility callback is required")
        x = np.asarray(features, dtype=np.float32)
        account = np.asarray(portfolio_state, dtype=np.float32)
        r = np.asarray(strategy_returns, dtype=np.float64)
        if x.ndim != 2 or r.ndim != 2 or len(x) != len(r) or len(x) < 2 or x.shape[1] < 1 or r.shape[1] < 1:
            raise ValueError("features and strategy_returns must be aligned 2D arrays with at least two rows")
        if (account.ndim != 2 or len(account) != len(x) or account.shape[1] < 1
                or np.isinf(x).any() or np.isinf(account).any()
                or not np.isfinite(r).all() or (r <= -1.0).any()):
            raise ValueError("aligned portfolio state is required; features/state may be missing; returns must be finite")
        self.feature_missing = np.isnan(x)
        self.features = np.nan_to_num(x, nan=0.0)
        self.portfolio_state_missing = np.isnan(account)
        self.portfolio_state = np.nan_to_num(account, nan=0.0)
        policy_values = (config.initial_equity, config.max_sleeve_multiplier,
                         config.max_total_multiplier, config.budget_turnover_cost_bps,
                         config.turnover_penalty)
        if not all(math.isfinite(value) for value in policy_values):
            raise ValueError("environment configuration values must be finite")
        if not 0 < config.initial_equity or not 0 <= config.max_total_multiplier:
            raise ValueError("equity must be positive and total multiplier non-negative")
        if not 0 <= config.max_sleeve_multiplier or config.budget_turnover_cost_bps < 0:
            raise ValueError("invalid sleeve cap or transaction costs")
        self.returns, self.config = r, config
        self.portfolio_feasibility = portfolio_feasibility
        self.n_sleeves = r.shape[1]
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf,
            shape=(x.shape[1] * 2 + account.shape[1] * 2 + self.n_sleeves + 1,), dtype=np.float32
        )
        self.action_space = spaces.Box(
            low=-1.0, high=1.0, shape=(self.n_sleeves,), dtype=np.float32
        )
        self._step = 0
        self.equity = float(config.initial_equity)
        self.multipliers = np.zeros(self.n_sleeves, dtype=np.float64)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self._step = 0
        self.equity = float(self.config.initial_equity)
        self.multipliers = np.zeros(self.n_sleeves, dtype=np.float64)
        return self._observation(), {"equity": self.equity}

    def _observation(self):
        idx = min(self._step, len(self.features) - 1)
        return np.concatenate((self.features[idx], self.feature_missing[idx].astype(np.float32),
                               self.portfolio_state[idx], self.portfolio_state_missing[idx].astype(np.float32),
                               self.multipliers.astype(np.float32),
                               np.asarray([self.equity], dtype=np.float32))).astype(np.float32)

    def step(self, action):
        raw_action = np.asarray(action, dtype=np.float64)
        if raw_action.shape != (self.n_sleeves,) or not np.isfinite(raw_action).all():
            raise ValueError("action must have one finite multiplier proposal per sleeve")
        normalized_target = (np.clip(raw_action, -1.0, 1.0) + 1.0) * 0.5 * self.config.max_sleeve_multiplier
        target = project_budget(normalized_target, sleeve_count=self.n_sleeves,
                                max_sleeve_multiplier=self.config.max_sleeve_multiplier,
                                max_total_multiplier=self.config.max_total_multiplier)
        risk_feasible = self.portfolio_feasibility(
            target.copy(), self.portfolio_state[self._step].copy(), self.equity, self._step
        )
        if type(risk_feasible) is not bool:
            raise ValueError("portfolio feasibility callback must return a bool")
        risk_veto = not risk_feasible
        if risk_veto:
            target = self.multipliers.copy()
        turnover = float(np.abs(target - self.multipliers).sum())
        cost_rate = self.config.budget_turnover_cost_bps / 10_000.0
        net_return = float(np.dot(target, self.returns[self._step]) - turnover * cost_rate)
        if net_return <= -1.0:
            raise ValueError("projected sleeve returns imply total loss or insolvency")
        before = self.equity
        self.equity *= 1.0 + net_return
        self.multipliers = target
        reward = float(np.log(self.equity / before) - self.config.turnover_penalty * turnover)
        self._step += 1
        terminated = self._step >= len(self.features) - 1
        truncated = False
        info = {"equity": self.equity, "net_return": net_return, "turnover": turnover,
                "multipliers": target.astype(np.float32).tolist(),
                "risk_checked": True, "risk_veto": risk_veto}
        return self._observation(), reward, terminated, truncated, info

    def close(self):
        return None
