"""TrendLab configuration — every parameter, PRE-REGISTERED.

The single most important honesty device in this project: nothing here was
tuned on our data. Every parameter is fixed ex ante from the published
literature (citation next to each one). There is no in-sample grid search:
if the strategy works, it works with the numbers the papers published years
ago — which also makes everything after publication out-of-sample by
construction. The robustness gate perturbs these values to measure
sensitivity, never to select.

Contrast with MechLab (the ICT/PB mech model we falsified): that strategy had
no published parameters, so we had to tune in-sample and quarantine the tune.
Here the literature did the pre-registration for us.
"""

# ---------------------------------------------------------------------------
# Universe — one ETF per major asset-class risk premium. Chosen by asset
# class, not by past performance (an asset class cannot delist, which is why
# survivorship bias is mild here — stated, not hidden). Spreads are typical
# quoted spreads in bps; costs.one_way_bps below is applied on top per trade.
# ---------------------------------------------------------------------------
UNIVERSE = {
    "SPY": {"asset_class": "US equities"},
    "EFA": {"asset_class": "Intl developed equities"},
    "EEM": {"asset_class": "Emerging-mkt equities"},
    "IEF": {"asset_class": "US 7-10y Treasuries"},
    "TLT": {"asset_class": "US 20y+ Treasuries"},
    "LQD": {"asset_class": "IG corporate credit"},
    "HYG": {"asset_class": "High-yield credit"},
    "GLD": {"asset_class": "Gold"},
    "DBC": {"asset_class": "Broad commodities"},
    "VNQ": {"asset_class": "US REITs"},
}

RISK_FREE_FRED_SERIES = "DGS3MO"   # 3-month T-bill, daily, from FRED

# ---------------------------------------------------------------------------
# Strategy — long/flat time-series momentum
# ---------------------------------------------------------------------------
STRATEGY = {
    # Signal: sign of trailing 12-month total return, skipping the most recent
    # month, measured in EXCESS of T-bills over the same window.
    #   12-month lookback: Moskowitz, Ooi & Pedersen (JFE 2012), Table 1.
    #   Skip-month: Jegadeesh & Titman (JF 1993) short-term reversal.
    #   T-bill hurdle ("absolute momentum"): Antonacci (2014).
    "signal": "tsmom",            # "tsmom" or "sma" (Faber 2007 variant)
    "lookback_months": 12,
    "skip_months": 1,
    "hurdle": "tbill",            # "tbill" or "zero"
    "sma_months": 10,             # used when signal == "sma" (Faber 2007)

    # Long/flat: no shorting, no leverage — the retail-sane implementation
    # (Faber 2007). Cash earns the T-bill rate.
    "long_only": True,

    # Sizing: risk budgets proportional to inverse 60-day realized vol across
    # the whole universe (MOP 2012 scale positions by inverse vol), capped so
    # no sleeve dominates. A sleeve's budget goes to cash when its signal is
    # off — budgets do NOT re-concentrate into the remaining sleeves, which
    # keeps the exposure-matched null comparison clean.
    "vol_lookback_days": 60,
    "max_weight": 0.25,

    # Rebalance monthly at the close of the last trading day; ORDERS EXECUTE
    # AT THE NEXT DAY'S CLOSE (no same-bar fills — same discipline as MechLab).
    "rebalance": "monthly",
    "execution_lag_days": 1,

    # The headline backtest starts once this many sleeves are live, so a
    # single-ETF period never masquerades as a diversified portfolio.
    "min_live_sleeves": 5,
}

# ---------------------------------------------------------------------------
# Costs — applied to every reported number
# ---------------------------------------------------------------------------
COSTS = {
    "one_way_bps": 5.0,           # spread + slippage per side; generous for
                                  # SPY/IEF (1-3bps real), fair for DBC/EEM
    "stress_multipliers": [1, 3, 5],   # cost-stress robustness runs
    "expense_drag_included": True,     # ETF expense ratios are already inside
                                       # adjusted-close total returns
}

# ---------------------------------------------------------------------------
# Rigor gates
# ---------------------------------------------------------------------------
RIGOR = {
    "oos_fraction": 0.35,         # chronological holdout, same as MechLab
    "publication_year": 2013,     # MOP published 2012; 2013+ = OOS by construction
    "null_runs": 1000,            # circular-shift timing null (see gates.py)
    "null_alpha": 0.05,
    "mc_iterations": 10_000,
    "mc_block_days": 126,         # ~6 trading months; DAILY blocks so the
                                  # drawdown distribution has the same
                                  # granularity as the headline maxDD
    "min_oos_months": 60,
    "robustness_min_positive_share": 2 / 3,
    "seed": 20260709,
}

# Gate 3 perturbations — sensitivity measurement, NOT selection.
ROBUSTNESS_VARIANTS = {
    "lookback_months": [6, 9, 15],
    "vol_lookback_days": [30, 90],
    "hurdle": ["zero"],
    "signal": ["sma"],            # Faber 10-month SMA variant
    "max_weight": [0.20, 0.30],
    "execution_lag_days": [2],
    "rebalance_offset_days": [5, 10, 15],   # rebalance-timing-luck test
    "cost_multiplier": [3, 5],
}

BENCHMARKS = ["SPY buy-and-hold", "60/40 SPY/IEF", "exposure-matched static"]
