"""The rigor gates, adapted from MechLab to a monthly portfolio strategy.

One structural difference from MechLab, stated explicitly: there is NO tuning
step here — every parameter is pre-registered from the literature (see
config.py). That means the full sample is legitimate for the null benchmark
and Monte Carlo (nothing was fit to it), while gate 1 still demands the edge
hold on the chronological holdout AND on the post-publication window.
"""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from . import engine, metrics


def split_dates(daily: pd.DataFrame, oos_fraction: float, publication_year: int):
    start, end = daily.index[0], daily.index[-1]
    t_split = start + (end - start) * (1 - oos_fraction)
    t_pub = pd.Timestamp(f"{publication_year}-01-01")
    return t_split, t_pub


def window(daily: pd.DataFrame, t0=None, t1=None) -> pd.DataFrame:
    out = daily
    if t0 is not None:
        out = out.loc[out.index >= t0]
    if t1 is not None:
        out = out.loc[out.index < t1]
    return out


# ---------------------------------------------------------------------------
# Gate 2: circular-shift timing null
# ---------------------------------------------------------------------------

def timing_null(data: dict, cfg: dict, cost_bps: float, res: dict,
                rigor: dict, t_oos, t_pub) -> dict:
    """Destroy the ALIGNMENT of each sleeve's on/off signal with returns while
    preserving everything else — exposure fraction, switch frequency, sizing,
    costs. Each null run circularly shifts each sleeve's signal sequence by a
    random offset within that sleeve's live window. If trend timing carries
    information, the real alignment must beat the shifted ones.
    """
    S, B, pos = res["S"], res["B"], res["pos"]
    rng = np.random.default_rng(rigor["seed"])
    runs = rigor["null_runs"]
    idx = data["px"].index
    rf = data["rf_daily"]

    def ann_excess(daily, t0=None):
        d = window(daily, t0)
        r = d["ret"]
        ex = r - rf.reindex(r.index).fillna(0.0)
        yrs = len(r) / 252
        return (1 + ex).prod() ** (1 / yrs) - 1 if yrs > 0.5 else np.nan

    strat_daily = res["daily"]
    strat_full = ann_excess(strat_daily)
    strat_oos = ann_excess(strat_daily, t_oos)
    strat_pub = ann_excess(strat_daily, t_pub)

    live_spans = {}
    for i in range(S.shape[1]):
        live = np.flatnonzero(B[:, i] > 0)
        if len(live) > 12:
            live_spans[i] = (live[0], live[-1] + 1)

    null_full = np.empty(runs)
    null_oos = np.empty(runs)
    null_pub = np.empty(runs)
    for k in range(runs):
        S_null = S.copy()
        for i, (a, b) in live_spans.items():
            seg = S[a:b, i]
            S_null[a:b, i] = np.roll(seg, rng.integers(1, len(seg)))
        daily = engine.simulate(S_null * B, pos, data, cfg, cost_bps)
        daily = daily.loc[daily.index > res["start"]]
        null_full[k] = ann_excess(daily)
        null_oos[k] = ann_excess(daily, t_oos)
        null_pub[k] = ann_excess(daily, t_pub)

    def pval(strat, null):
        null = null[~np.isnan(null)]
        return (int((null >= strat).sum()) + 1) / (len(null) + 1)

    return {
        "strategy_full": strat_full, "strategy_oos": strat_oos,
        "strategy_pub": strat_pub,
        "null_full_mean": float(np.nanmean(null_full)),
        "null_full_p95": float(np.nanpercentile(null_full, 95)),
        "null_oos_mean": float(np.nanmean(null_oos)),
        "null_pub_mean": float(np.nanmean(null_pub)),
        "p_full": pval(strat_full, null_full),
        "p_oos": pval(strat_oos, null_oos),
        # The gated statistic: pre-2013 data is the literature's own discovery
        # sample (the 12-1 parameters were chosen on it), so only the
        # post-publication window gives an uncontaminated test of timing.
        "p_pub": pval(strat_pub, null_pub),
        "runs": runs,
    }


# ---------------------------------------------------------------------------
# Gate 3: parameter robustness (sensitivity, not selection)
# ---------------------------------------------------------------------------

def robustness(data: dict, cfg: dict, cost_bps: float, variants: dict,
               rf: pd.Series, t_oos) -> pd.DataFrame:
    rows = []

    def eval_run(label, vcfg, mult=1.0, offset=0):
        res = engine.run_strategy(data, vcfg, cost_bps * mult, offset_days=offset)
        full = metrics.summarize(res["daily"], rf)
        oos = metrics.summarize(window(res["daily"], t_oos), rf)
        rows.append({
            "variant": label,
            "sharpe": full.get("sharpe", np.nan),
            "ann_excess": full.get("ann_excess", np.nan),
            "max_dd": full.get("max_dd", np.nan),
            "oos_ann_excess": oos.get("ann_excess", np.nan),
            "oos_sharpe": oos.get("sharpe", np.nan),
        })

    eval_run("PRE-REGISTERED (base)", cfg)
    # Change ONE knob at a time and re-run the whole strategy. If the result
    # only looks good at the exact pre-registered numbers and falls apart
    # the moment any single one moves, that's a sign it was luck, not a
    # real, robust premium.
    for param, values in variants.items():
        for v in values:
            if param == "cost_multiplier":
                eval_run(f"costs x{v}", cfg, mult=float(v))
            elif param == "rebalance_offset_days":
                # Shifting WHICH calendar day counts as "month-end" tests
                # whether the edge depends on lucky rebalance timing.
                eval_run(f"rebalance +{v}d", cfg, offset=int(v))
            else:
                vcfg = copy.deepcopy(cfg)
                vcfg[param] = v
                eval_run(f"{param}={v}", vcfg)
    return pd.DataFrame(rows).set_index("variant")


# ---------------------------------------------------------------------------
# Gate 4: breadth — does the timing add value sleeve by sleeve?
# ---------------------------------------------------------------------------

def sleeve_breadth(data: dict, cfg: dict, cost_bps: float, res: dict,
                   rf: pd.Series) -> pd.DataFrame:
    """Per sleeve: long/flat trend on that sleeve alone (full weight when on)
    vs an exposure-matched static holding of the same sleeve. Positive delta =
    the trend signal added timing value for that asset."""
    S, B, pos = res["S"], res["B"], res["pos"]
    idx = data["px"].index
    rows = []
    for i, ticker in enumerate(data["px"].columns):
        # Clip every sleeve to the PORTFOLIO's start so all rows share one
        # sample window (SPY alone has a decade of extra history that would
        # otherwise make its row incomparable with the others).
        live = np.flatnonzero((B[:, i] > 0) & (idx[pos] >= res["start"]))
        if len(live) < 36:
            continue
        W_trend = np.zeros_like(S)
        W_trend[:, i] = S[:, i] * (B[:, i] > 0)
        f = S[live, i].mean()                    # fraction of months ON
        W_static = np.zeros_like(S)
        W_static[:, i] = (B[:, i] > 0) * f
        d_trend = engine.simulate(W_trend, pos, data, cfg, cost_bps)
        d_static = engine.simulate(W_static, pos, data, cfg, cost_bps)
        t0 = idx[pos[live[0]]]
        s_t = metrics.summarize(d_trend.loc[d_trend.index > t0], rf)
        s_s = metrics.summarize(d_static.loc[d_static.index > t0], rf)
        rows.append({
            "sleeve": ticker,
            "months_live": int(len(live)),
            "exposure": round(float(f), 2),
            "trend_ann_excess": s_t.get("ann_excess", np.nan),
            "static_ann_excess": s_s.get("ann_excess", np.nan),
            "timing_value": s_t.get("ann_excess", np.nan) - s_s.get("ann_excess", np.nan),
            "trend_max_dd": s_t.get("max_dd", np.nan),
            "static_max_dd": s_s.get("max_dd", np.nan),
        })
    return pd.DataFrame(rows).set_index("sleeve")
