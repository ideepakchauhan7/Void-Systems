"""Sequence models: LSTM and Transformer encoder over the last `lookback`
pre-open feature vectors, predicting the five direction buckets.

Only session rows have a regular cadence, so these run on session rows. Row i's
sequence is rows i-lookback+1 .. i, each built point-in-time, so the sequence
adds no lookahead beyond what each row already obeys.

Deliberately small (hidden 32, dropout, weight decay, early stopping on the
validation slice): ~2,700 daily rows cannot support a large network.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from macro_shock.models.tabular import K, _Scaled


def windows(Z: np.ndarray, lookback: int) -> np.ndarray:
    pad = np.zeros((lookback - 1, Z.shape[1]), dtype=Z.dtype)
    Zp = np.vstack([pad, Z])
    return np.stack([Zp[i:i + lookback] for i in range(len(Z))])


class SeqModel(_Scaled):
    def __init__(self, arch: str = "lstm", lookback: int = 20, hidden: int = 32, epochs: int = 60,
                 lr: float = 1e-3, weight_decay: float = 1e-3, dropout: float = 0.3, seed: int = 7):
        self.arch, self.lookback, self.hidden, self.epochs = arch, lookback, hidden, epochs
        self.lr, self.wd, self.dropout, self.seed = lr, weight_decay, dropout, seed

    def _net(self, d: int):
        import torch.nn as nn

        class LSTMNet(nn.Module):
            def __init__(s):
                super().__init__()
                s.rnn = nn.LSTM(d, self.hidden, batch_first=True)
                s.head = nn.Sequential(nn.Dropout(self.dropout), nn.Linear(self.hidden, K))

            def forward(s, x):
                return s.head(s.rnn(x)[0][:, -1])

        class TransformerNet(nn.Module):
            def __init__(s):
                super().__init__()
                s.inp = nn.Linear(d, self.hidden)
                s.pos = nn.Parameter(np.sqrt(1.0 / self.hidden) * __import__("torch").randn(self.lookback, self.hidden))
                layer = nn.TransformerEncoderLayer(self.hidden, nhead=4, dim_feedforward=64,
                                                   dropout=self.dropout, batch_first=True)
                s.enc = nn.TransformerEncoder(layer, num_layers=2)
                s.head = nn.Linear(self.hidden, K)

            def forward(s, x):
                return s.head(s.enc(s.inp(x) + s.pos)[:, -1])

        return LSTMNet() if self.arch == "lstm" else TransformerNet()

    def _tensor(self, X: pd.DataFrame, context: pd.DataFrame | None):
        """Sequences for X's rows; `context` (the rows that precede X in time,
        e.g. the training window) fills the first windows of a test fold."""
        full = X if context is None else pd.concat([context, X])
        W = windows(self._scale(full).astype(np.float32), self.lookback)
        return W[len(full) - len(X):]

    def fit(self, X, y, X_val=None, y_val=None):
        import torch

        torch.manual_seed(self.seed)
        self._fit_scale(X)
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.net = self._net(X.shape[1]).to(self.dev)
        opt = torch.optim.AdamW(self.net.parameters(), lr=self.lr, weight_decay=self.wd)
        xt = torch.tensor(self._tensor(X, None), device=self.dev)
        yt = torch.tensor(y.astype(int).to_numpy(), device=self.dev)
        if X_val is not None:
            xv = torch.tensor(self._tensor(X_val, X), device=self.dev)
            yv = torch.tensor(y_val.astype(int).to_numpy(), device=self.dev)
        loss_fn = torch.nn.CrossEntropyLoss()
        best, best_state, patience = np.inf, None, 0
        for _ in range(self.epochs):
            self.net.train()
            for idx in torch.randperm(len(xt), device=self.dev).split(128):
                opt.zero_grad()
                loss_fn(self.net(xt[idx]), yt[idx]).backward()
                opt.step()
            if X_val is None:
                continue
            self.net.eval()
            with torch.no_grad():
                v = loss_fn(self.net(xv), yv).item()
            if v < best - 1e-4:
                best, patience = v, 0
                best_state = {k: t.detach().clone() for k, t in self.net.state_dict().items()}
            elif (patience := patience + 1) >= 8:
                break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        self.context = X.tail(self.lookback - 1)
        return self

    def predict_proba(self, X, context: pd.DataFrame | None = None):
        import torch

        self.net.eval()
        ctx = self.context if context is None else context
        with torch.no_grad():
            logits = self.net(torch.tensor(self._tensor(X, ctx), device=self.dev))
        return torch.softmax(logits, dim=-1).cpu().numpy()

    def importance(self) -> pd.Series:
        return pd.Series(np.nan, index=self.cols)

    # nets are built inside _net, so pickle the weights and rebuild on load
    def __getstate__(self):
        state = self.__dict__.copy()
        if "net" in state:
            state["net"] = {k: v.cpu() for k, v in self.net.state_dict().items()}
        return state

    def __setstate__(self, state):
        import torch
        weights = state.pop("net", None)
        self.__dict__.update(state)
        if weights is not None:
            self.dev = "cuda" if torch.cuda.is_available() else "cpu"
            self.net = self._net(len(self.cols)).to(self.dev)
            self.net.load_state_dict(weights)
