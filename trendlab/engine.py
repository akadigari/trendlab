"""Portfolio engine: monthly time-series-momentum signals, daily simulation.

Honesty rules (same discipline as MechLab):
- Signals use only data up to and including the signal date's close.
- Orders execute at the close `execution_lag_days` trading days later; the
  new weights start earning the day AFTER execution. No same-bar fills.
- One-way costs (bps) are charged on turnover at every rebalance.
- Cash (1 - invested weight) earns the daily T-bill rate.
- A sleeve only enters the universe once it has a full signal history
  (lookback + skip + a vol window) — no backfilling, no hindsight universe.

Weights are held constant between rebalances (monthly reset makes intra-month
drift a bps-level approximation; stated, not hidden).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS_PER_MONTH = 21
TRADING_DAYS_PER_YEAR = 252


def rebalance_positions(px: pd.DataFrame, offset_days: int = 0) -> np.ndarray:
    """Integer positions (into the daily index) of each signal date:
    the last trading day of each month, optionally shifted `offset_days`
    forward (the rebalance-timing-luck knob)."""
    idx = px.index
    is_month_end = np.array(
        [i == len(idx) - 1 or idx[i].month != idx[i + 1].month
         for i in range(len(idx))])
    pos = np.flatnonzero(is_month_end)
    if offset_days:
        pos = pos + offset_days
        pos = pos[pos < len(idx)]
    return pos


def compute_signals(data: dict, cfg: dict, offset_days: int = 0):
    """Signal matrix S and budget matrix B on the rebalance grid.

    S[m, i] = 1 if sleeve i's trend signal is ON at rebalance date m.
    B[m, i] = inverse-vol risk budget (independent of the signal, capped).
    Both use only information available at the rebalance date's close.
    """
    px, rets, rf = data["px"], data["rets"], data["rf_daily"]
    pos = rebalance_positions(px, offset_days)
    n = px.shape[1]

    lb = cfg["lookback_months"] * TRADING_DAYS_PER_MONTH
    skip = cfg["skip_months"] * TRADING_DAYS_PER_MONTH
    vol_lb = cfg["vol_lookback_days"]

    p = px.to_numpy()
    r = rets.to_numpy()
    rfv = rf.to_numpy()
    log_rf = np.log1p(rfv)
    cum_log_rf = np.concatenate([[0.0], np.cumsum(log_rf)])

    S = np.zeros((len(pos), n))
    B = np.zeros((len(pos), n))

    # rolling daily vol (annualized), computed once
    vol = (pd.DataFrame(r, index=px.index, columns=px.columns)
           .rolling(vol_lb).std().to_numpy() * np.sqrt(TRADING_DAYS_PER_YEAR))

    sma_w = cfg["sma_months"] * TRADING_DAYS_PER_MONTH
    sma = (pd.DataFrame(p, index=px.index, columns=px.columns)
           .rolling(sma_w).mean().to_numpy())

    for m, t in enumerate(pos):
        if t - lb < 0:
            # Not enough price history yet for a full lookback window — skip
            # this sleeve for this month rather than fake a signal from
            # partial data.
            continue
        p_now, p_skip, p_far = p[t], p[t - skip], p[t - lb]
        # "valid" means: this sleeve actually has real prices at every point
        # the signal needs (not still-listed-but-missing data, not a
        # zero/undefined vol window). If any piece is missing, the sleeve
        # sits out that month instead of getting a signal built on holes.
        valid = ~np.isnan(p_far) & ~np.isnan(p_skip) & ~np.isnan(vol[t]) & (vol[t] > 0)
        if cfg["signal"] == "sma":
            valid &= ~np.isnan(sma[t]) & ~np.isnan(p_now)
            sig = p_now > sma[t]
        else:
            # Trailing return from lb months ago to skip months ago (the
            # "12-1" window: skip the most recent month so short-term
            # reversal doesn't cancel out the momentum signal).
            mom = p_skip / p_far - 1.0
            if cfg["hurdle"] == "tbill":
                # Compare against what T-bills paid over that SAME window —
                # not just "is momentum positive" but "did this beat the
                # risk-free rate" (absolute momentum, Antonacci). Built from
                # log returns so the two compounding periods line up exactly.
                hurdle = np.exp(cum_log_rf[t - skip + 1] - cum_log_rf[t - lb + 1]) - 1.0
            else:
                hurdle = 0.0
            sig = mom > hurdle
        # Risk budget = inverse volatility: calmer sleeves get more weight,
        # capped so one asset can never dominate the book.
        inv_vol = np.where(valid, 1.0 / vol[t], 0.0)
        if inv_vol.sum() == 0:
            continue
        budgets = inv_vol / inv_vol.sum()
        budgets = np.minimum(budgets, cfg["max_weight"])   # excess stays in cash
        B[m] = budgets
        S[m] = np.where(valid, sig.astype(float), 0.0)

    return S, B, pos


def simulate(W_m: np.ndarray, pos: np.ndarray, data: dict, cfg: dict,
             cost_bps: float) -> pd.DataFrame:
    """Daily P&L for a matrix of monthly target weights W_m on grid `pos`.

    Execution at close of pos[m] + lag; weights earn from the next day.
    Returns a daily frame: portfolio return (net), cost drag, invested weight.
    """
    px, rets, rf = data["px"], data["rets"], data["rf_daily"]
    n_days = len(px)
    lag = cfg["execution_lag_days"]
    R = np.nan_to_num(rets.to_numpy(), nan=0.0)
    rfv = data["rf_daily"].to_numpy()

    # Push every signal date forward by the execution lag: the portfolio
    # can only trade on the close `lag` days after it decided to, never on
    # the signal date itself. That's what keeps this backtest honest — no
    # peeking at today's close and pretending you traded on it.
    exec_pos = pos + lag
    keep = exec_pos < n_days - 1
    W_m, exec_pos = W_m[keep], exec_pos[keep]

    W_d = np.zeros((n_days, W_m.shape[1]))
    cost = np.zeros(n_days)
    prev_w = np.zeros(W_m.shape[1])
    for m, x in enumerate(exec_pos):
        end = exec_pos[m + 1] if m + 1 < len(exec_pos) else n_days - 1
        # New weights start earning returns the day AFTER the trade fills
        # (row x+1, not row x) — the fill day itself only pays the cost of
        # getting there, it doesn't earn the new position's return yet.
        W_d[x + 1: end + 1] = W_m[m]
        # Cost = how much of the book had to be bought or sold to get from
        # the old weights to the new ones, times the per-side cost rate.
        cost[x] += np.abs(W_m[m] - prev_w).sum() * cost_bps / 1e4
        prev_w = W_m[m]

    invested = W_d.sum(axis=1)
    # Whatever isn't invested sits in cash and earns the T-bill rate; costs
    # come straight off the top of that day's return.
    r_p = (W_d * R).sum(axis=1) + (1.0 - invested) * rfv - cost
    return pd.DataFrame({"ret": r_p, "cost": cost, "invested": invested},
                        index=px.index)


def run_strategy(data: dict, cfg: dict, cost_bps: float,
                 offset_days: int = 0) -> dict:
    """Full pipeline for one configuration. Returns daily results + internals."""
    S, B, pos = compute_signals(data, cfg, offset_days)
    W_m = S * B
    daily = simulate(W_m, pos, data, cfg, cost_bps)
    # Trim to the first rebalance with at least min_live sleeves budgeted,
    # so early single-sleeve years don't masquerade as a diversified portfolio.
    live = (B > 0).sum(axis=1)
    min_live = cfg.get("min_live_sleeves", 5)
    first = next((m for m in range(len(pos)) if live[m] >= min_live), None)
    start = data["px"].index[pos[first]] if first is not None else daily.index[0]
    return {
        "daily": daily.loc[daily.index > start],
        "S": S, "B": B, "pos": pos, "W_m": W_m,
        "start": start,
        "exposure": float(daily.loc[daily.index > start, "invested"].mean()),
    }


def static_benchmark(data: dict, cfg: dict, cost_bps: float,
                     scale: float = 1.0) -> dict:
    """Always-invested inverse-vol portfolio (signals forced ON), optionally
    scaled to match the strategy's average invested fraction. This is the
    'is the timing adding anything?' comparator (cf. Huang et al. 2020)."""
    S, B, pos = compute_signals(data, cfg)
    active = (B > 0).astype(float)
    W_m = B * active * scale
    daily = simulate(W_m, pos, data, cfg, cost_bps)
    return {"daily": daily, "pos": pos}
