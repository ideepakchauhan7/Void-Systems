"""Black-Scholes pricing, implied volatility and delta, standard library only.

Needed for one thing: A11's unhedged straddle test could not detect a variance
risk premium because the directional risk of an unhedged position swamps it.
Delta-hedging removes that risk, and computing the hedge needs a delta, which
needs an implied volatility backed out of the observed price.

No scipy, matching `alpha_statistics.py`. The normal CDF comes from `math.erf`,
which is exact to machine precision, and the implied-vol solve is a bisection
rather than Newton -- a straddle's price is monotone in volatility, so bisection
cannot diverge, and thirty extra iterations cost nothing at this scale while a
Newton step near zero vega can fly off to a nonsense root.

Everything here is a MODEL laid over observed prices. A11 measured P&L
model-free, from quoted premiums alone; the moment a delta is used, the result
inherits whatever the model gets wrong -- most obviously the assumption that a
single volatility describes every strike, which is false in every equity index
in the world. The hedge ratio is only as good as that assumption.
"""

from __future__ import annotations

import math

# Indian risk-free proxy. Over a one-week option the rate moves the price by far
# less than the bid-ask spread, so precision here is not the binding concern.
DEFAULT_RATE = 0.065

# A day less than this to expiry is treated as expiry: with no time left, vega
# collapses and the implied-vol solve stops being meaningful.
MIN_YEARS = 1.0 / 365.0 / 4.0


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def d1_d2(spot: float, strike: float, years: float, vol: float, rate: float) -> tuple[float, float]:
    numerator = math.log(spot / strike) + (rate + 0.5 * vol * vol) * years
    denominator = vol * math.sqrt(years)
    first = numerator / denominator
    return first, first - denominator


def call_price(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    if years <= MIN_YEARS or vol <= 0.0:
        return max(0.0, spot - strike)
    first, second = d1_d2(spot, strike, years, vol, rate)
    return spot * norm_cdf(first) - strike * math.exp(-rate * years) * norm_cdf(second)


def put_price(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    if years <= MIN_YEARS or vol <= 0.0:
        return max(0.0, strike - spot)
    first, second = d1_d2(spot, strike, years, vol, rate)
    return strike * math.exp(-rate * years) * norm_cdf(-second) - spot * norm_cdf(-first)


def straddle_price(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    return call_price(spot, strike, years, vol, rate) + put_price(spot, strike, years, vol, rate)


def call_delta(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    if years <= MIN_YEARS or vol <= 0.0:
        return 1.0 if spot > strike else 0.0
    return norm_cdf(d1_d2(spot, strike, years, vol, rate)[0])


def put_delta(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Put-call parity: put delta = call delta - 1, always in [-1, 0]."""
    if years <= MIN_YEARS or vol <= 0.0:
        return -1.0 if spot < strike else 0.0
    return call_delta(spot, strike, years, vol, rate) - 1.0


def straddle_delta(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Delta of a LONG straddle: call delta plus put delta, i.e. 2N(d1) - 1.

    Near zero at the money, which is the whole point -- the position is a bet on
    movement rather than direction, and the hedge only has to correct the drift
    away from that as spot moves.
    """
    return 2.0 * call_delta(spot, strike, years, vol, rate) - 1.0


def whole_lots(notional: float, spot: float, lot_size: int) -> int:
    """Whole contracts a book of `notional` can hold, rounded DOWN (P3, 2026-10-05).

    A futures-hedged study states its book in rupees; the exchange trades lots.
    Rounding down keeps the position inside the declared book.
    """
    if lot_size <= 0 or spot <= 0.0:
        return 0
    return int(notional // (spot * lot_size))


def lot_quantised_delta(delta: float, option_units: float, lot_size: int) -> float:
    """The hedge ratio a futures hedge can actually hold (P3, 2026-10-05).

    `delta` is the hedge as a fraction of the option position; the exchange only
    trades whole lots, so the hedge is rounded to the nearest lot and returned
    as a fraction again. At INR 5M on NIFTY (~3 lots) one lot is ~0.3 of delta,
    which is the granularity a real book would hedge at.
    """
    if option_units <= 0.0 or lot_size <= 0:
        return 0.0
    return round(delta * option_units / lot_size) * lot_size / option_units


def gamma(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Identical for a call and a put (both share the same d1) -- the rate of
    change of delta per unit move in spot. Zero at/after expiry (or with zero
    vol) rather than the model's own singularity there, matching the same
    "no time left, no meaningful second-order sensitivity" convention
    call_price()/call_delta() already use."""
    if years <= MIN_YEARS or vol <= 0.0:
        return 0.0
    first, _ = d1_d2(spot, strike, years, vol, rate)
    return norm_pdf(first) / (spot * vol * math.sqrt(years))


def vega(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Identical for a call and a put. Returned per ONE PERCENTAGE POINT of
    volatility (e.g. vol 0.20 -> 0.21), the standard desk convention -- not
    per unit (0.20 -> 1.20), which would be 100x too large and easy to
    mistake for a correct-looking but wrong number."""
    if years <= MIN_YEARS or vol <= 0.0:
        return 0.0
    first, _ = d1_d2(spot, strike, years, vol, rate)
    return spot * norm_pdf(first) * math.sqrt(years) / 100.0


def theta_call(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Returned PER CALENDAR DAY (divided by 365), not per year -- the unit
    an operator actually wants when reading a daily monitoring signal.
    Time decay is expressed as a loss for a long position (negative), which
    is the standard sign convention."""
    if years <= MIN_YEARS or vol <= 0.0:
        return 0.0
    first, second = d1_d2(spot, strike, years, vol, rate)
    per_year = (
        -(spot * norm_pdf(first) * vol) / (2.0 * math.sqrt(years))
        - rate * strike * math.exp(-rate * years) * norm_cdf(second)
    )
    return per_year / 365.0


def theta_put(spot: float, strike: float, years: float, vol: float, rate: float = DEFAULT_RATE) -> float:
    """Per calendar day, matching theta_call()'s convention."""
    if years <= MIN_YEARS or vol <= 0.0:
        return 0.0
    first, second = d1_d2(spot, strike, years, vol, rate)
    per_year = (
        -(spot * norm_pdf(first) * vol) / (2.0 * math.sqrt(years))
        + rate * strike * math.exp(-rate * years) * norm_cdf(-second)
    )
    return per_year / 365.0


def implied_vol_from_price(
    option_type: str,
    price: float,
    spot: float,
    strike: float,
    years: float,
    rate: float = DEFAULT_RATE,
    *,
    low: float = 1e-4,
    high: float = 5.0,
    iterations: int = 80,
) -> float | None:
    """Volatility implied by a SINGLE option's own quoted price (call or
    put), for a real open position -- implied_vol_from_straddle() above only
    covers a straddle's combined price, which a lone leg does not have.

    Same bisection technique and the same "return None rather than clamp"
    contract as implied_vol_from_straddle(): call_price()/put_price() are
    each monotone increasing in volatility, so bisection cannot diverge, and
    a quote the model cannot reproduce at any volatility in [low, high]
    means the model does not apply here (a stale or crossed quote, a wing so
    far out that the model's assumptions break down) -- silently clamping
    would hand back a volatility, and therefore a delta, that the market
    never actually implied.

    `option_type` is "CE" or "PE" (matching this repo's instrument-master
    convention, void-systems/intelligence/agents/layer3_data/reference_data_agent.py's own
    `_normalize_json_row`/`_normalize_csv_row` "type" field), not "call"/
    "put" or "C"/"P".
    """
    if option_type not in ("CE", "PE"):
        return None
    if years <= MIN_YEARS or price <= 0.0 or spot <= 0.0 or strike <= 0.0:
        return None
    pricer = call_price if option_type == "CE" else put_price
    if price < pricer(spot, strike, years, low, rate):
        return None
    if price > pricer(spot, strike, years, high, rate):
        return None

    for _ in range(iterations):
        mid = 0.5 * (low + high)
        if pricer(spot, strike, years, mid, rate) < price:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)


def implied_vol_from_straddle(
    price: float,
    spot: float,
    strike: float,
    years: float,
    rate: float = DEFAULT_RATE,
    *,
    low: float = 1e-4,
    high: float = 5.0,
    iterations: int = 80,
) -> float | None:
    """Volatility implied by an observed straddle price, or None if unattainable.

    Returns None rather than a clipped bound when the quoted price lies outside
    what the model can produce -- below intrinsic, or above the price at 500%
    volatility. Clamping instead would hand the caller a hedge ratio computed
    from a volatility the market never implied, and a wrong delta is worse than
    no hedge because it converts a variance bet into a directional one.
    """
    if years <= MIN_YEARS or price <= 0.0 or spot <= 0.0 or strike <= 0.0:
        return None
    if price < straddle_price(spot, strike, years, low, rate):
        return None
    if price > straddle_price(spot, strike, years, high, rate):
        return None

    for _ in range(iterations):
        mid = 0.5 * (low + high)
        if straddle_price(spot, strike, years, mid, rate) < price:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)
