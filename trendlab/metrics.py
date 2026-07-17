"""Performance metrics on daily net return series. Sharpe is always excess
over T-bills; nothing here re-adjusts costs (they're inside the returns)."""

from __future__ import annotations

import numpy as np
import pandas as pd

TDY = 252


def summarize(daily: pd.DataFrame, rf_daily: pd.Series) -> dict:
    """daily: frame with 'ret' (net) aligned to rf_daily."""
    r = daily["ret"].dropna()
    if len(r) < TDY:
        return {"n_days": int(len(r))}
    rf = rf_daily.reindex(r.index).fillna(0.0)
    excess = r - rf

    eq = (1.0 + r).cumprod()
    years = len(r) / TDY
    cagr = float(eq.iloc[-1] ** (1 / years) - 1)          # raw annualized growth rate
    # Excess return uses T-bills as the baseline, not zero, so a strategy
    # that's just sitting in cash doesn't look like it's "earning" anything.
    ann_excess = float((1 + excess).prod() ** (1 / years) - 1)
    vol = float(r.std() * np.sqrt(TDY))                    # daily std, annualized
    # Sharpe = excess return per unit of volatility. Using T-bill excess in
    # the numerator (not raw return) keeps this comparable to a risk-free
    # baseline instead of rewarding a strategy for merely holding cash.
    sharpe = float(excess.mean() / r.std() * np.sqrt(TDY)) if r.std() > 0 else np.nan
    peak = eq.cummax()
    dd = (eq / peak - 1.0)          # drawdown: how far below the running high-water mark
    monthly = (1 + r).resample("ME").prod() - 1

    return {
        "n_days": int(len(r)), "years": round(years, 1),
        "cagr": cagr, "ann_excess": ann_excess, "ann_vol": vol,
        "sharpe": sharpe,
        "max_dd": float(dd.min()),
        "calmar": float(cagr / abs(dd.min())) if dd.min() < 0 else np.nan,
        "hit_rate_months": float((monthly > 0).mean()),
        "worst_month": float(monthly.min()),
        "best_month": float(monthly.max()),
        "avg_exposure": float(daily["invested"].mean()) if "invested" in daily else np.nan,
        "cost_drag_ann": float(daily["cost"].mean() * TDY) if "cost" in daily else np.nan,
    }


def by_year(daily: pd.DataFrame, rf_daily: pd.Series) -> pd.DataFrame:
    rows = []
    for year, grp in daily.groupby(daily.index.year):
        if len(grp) < 40:
            continue
        r = grp["ret"]
        rf = rf_daily.reindex(r.index).fillna(0.0)
        rows.append({
            "year": int(year),
            "return": float((1 + r).prod() - 1),
            "excess": float((1 + r - rf).prod() - 1),
            "max_dd": float(((1 + r).cumprod() / (1 + r).cumprod().cummax() - 1).min()),
            "exposure": float(grp["invested"].mean()) if "invested" in grp else np.nan,
        })
    return pd.DataFrame(rows).set_index("year")


def crisis_windows(daily: pd.DataFrame, benchmarks: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Strategy vs benchmarks over the stress periods that motivate trend."""
    windows = {
        "GFC (Oct07-Mar09)": ("2007-10-01", "2009-03-31"),
        "Covid crash (Feb-Mar20)": ("2020-02-15", "2020-03-31"),
        "2022 stock+bond bear": ("2022-01-01", "2022-12-31"),
        "2020 recovery (Apr-Dec20)": ("2020-04-01", "2020-12-31"),
    }
    rows = []
    for name, (a, b) in windows.items():
        row = {"window": name}
        for label, df in benchmarks.items():
            r = df["ret"].loc[a:b]
            row[label] = float((1 + r).prod() - 1) if len(r) > 10 else np.nan
        rows.append(row)
    return pd.DataFrame(rows).set_index("window")


def block_bootstrap_mc(daily: pd.DataFrame, rf_daily: pd.Series,
                       iterations: int, block_days: int, seed: int) -> dict:
    """Block bootstrap of DAILY net returns (blocks default to ~6 trading
    months): CIs on annualized excess return and Sharpe, and a max-drawdown
    distribution at the same daily granularity as the headline maxDD —
    monthly-close drawdowns would hide intra-month troughs like Mar-2020."""
    r = daily["ret"].dropna()
    rf = rf_daily.reindex(r.index).fillna(0.0)
    exc_all = (r - rf).to_numpy()
    net_all = r.to_numpy()
    n = len(net_all)
    rng = np.random.default_rng(seed)
    n_blocks = int(np.ceil(n / block_days))

    ann_exc = np.empty(iterations)
    sharpes = np.empty(iterations)
    maxdds = np.empty(iterations)
    for it in range(iterations):
        starts = rng.integers(0, n - block_days + 1, size=n_blocks)
        pick = (starts[:, None] + np.arange(block_days)[None, :]).ravel()[:n]
        exc, net = exc_all[pick], net_all[pick]
        ann_exc[it] = (1 + exc).prod() ** (TDY / n) - 1
        sharpes[it] = exc.mean() / exc.std() * np.sqrt(TDY) if exc.std() > 0 else 0.0
        eq = np.cumprod(1 + net)
        maxdds[it] = (eq / np.maximum.accumulate(eq) - 1).min()

    return {
        "ann_excess_ci": (float(np.percentile(ann_exc, 2.5)),
                          float(np.percentile(ann_exc, 97.5))),
        "p_excess_nonpositive": float((ann_exc <= 0).mean()),
        "sharpe_ci": (float(np.percentile(sharpes, 2.5)),
                      float(np.percentile(sharpes, 97.5))),
        "maxdd_median": float(np.percentile(maxdds, 50)),
        "maxdd_bad_tail": float(np.percentile(maxdds, 5)),  # 5th pct of signed DDs = worst tail
        "days": n,
    }
