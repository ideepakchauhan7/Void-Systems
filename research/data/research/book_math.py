"""Order-book arithmetic shared by the recorder (quote_recorder.py) and the desk
terminal (market_data.py). Standard library only, so the terminal imports it
without pulling in pyarrow or protobuf (MFT-225).

Every cost is in bps of the book's MID, signed so that a positive number is what
the trade pays: buying walks the ask side up, selling walks the bid side down.
Displayed depth only: no queue position, refill or impact.
"""
from __future__ import annotations


def mid_price(bid_px: list[float], ask_px: list[float]) -> float | None:
    """Mid of the best bid and ask, or None for an empty or crossed book."""
    if not bid_px or not ask_px or bid_px[0] <= 0 or ask_px[0] <= bid_px[0]:
        return None
    return (bid_px[0] + ask_px[0]) / 2


def half_spread_bps(bid_px: list[float], ask_px: list[float]) -> float | None:
    mid = mid_price(bid_px, ask_px)
    return None if mid is None else (ask_px[0] - bid_px[0]) / 2 / mid * 1e4


def _vwap(px: list[float], qty: list[int], want: float) -> float | None:
    left, spent = want, 0.0
    for p, q in zip(px, qty):
        if p <= 0 or q <= 0:
            continue
        take = min(left, q)
        spent += take * p
        left -= take
        if left <= 0:
            return spent / want
    return None


def fill_cost_bps(px: list[float], qty: list[int], want: float, mid: float) -> float | None:
    """Cost of BUYING `want` units through these ask levels, in bps of `mid` (None if too thin)."""
    if want <= 0 or mid <= 0:
        return None
    vwap = _vwap(px, qty, want)
    return None if vwap is None else (vwap - mid) / mid * 1e4


def sell_cost_bps(bid_px: list[float], bid_qty: list[int], want: float, mid: float) -> float | None:
    """Cost of SELLING `want` units through these bid levels, in bps of `mid` (None if too thin)."""
    if want <= 0 or mid <= 0:
        return None
    vwap = _vwap(bid_px, bid_qty, want)
    return None if vwap is None else (mid - vwap) / mid * 1e4


def imbalance(bid_qty: list[int], ask_qty: list[int], levels: int = 5) -> float | None:
    """(bid - ask) / (bid + ask) over the top `levels`: descriptive, not a signal."""
    bid, ask = sum(bid_qty[:levels]), sum(ask_qty[:levels])
    return None if bid + ask <= 0 else (bid - ask) / (bid + ask)


if __name__ == "__main__":
    bids, asks = [99.5, 99.45, 99.4], [100.5, 100.55, 100.6]
    qty = [65, 65, 65]
    mid = mid_price(bids, asks)
    assert mid == 100.0 and abs(half_spread_bps(bids, asks) - 50.0) < 1e-9
    assert abs(fill_cost_bps(asks, qty, 130, mid) - 52.5) < 1e-9
    assert abs(sell_cost_bps(bids, qty, 130, mid) - 52.5) < 1e-9
    assert fill_cost_bps(asks, qty, 1000, mid) is None and mid_price([101], [100]) is None
    assert imbalance([10, 10], [30, 10]) == -1 / 3
    print("book_math self-check passed")
