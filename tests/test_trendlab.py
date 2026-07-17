"""Unit tests on synthetic data: signals, execution lag, costs, sizing, null.

Run: .venv/bin/python tests/test_trendlab.py   (or pytest tests/)
"""

import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import STRATEGY  # noqa: E402
from trendlab import engine  # noqa: E402


def mk_cfg(**over):
    cfg = copy.deepcopy(STRATEGY)
    cfg.update({"min_live_sleeves": 1})
    cfg.update(over)
    return cfg


def mk_data(price_map: dict, rf_annual: float = 0.0):
    n = max(len(v) for v in price_map.values())
    idx = pd.bdate_range("2015-01-02", periods=n)
    px = pd.DataFrame({k: pd.Series(v, index=idx[:len(v)]) for k, v in price_map.items()},
                      index=idx)
    rets = px.pct_change(fill_method=None)
    rf_daily = pd.Series(rf_annual / 252.0, index=idx)
    return {"px": px, "rets": rets, "rf_daily": rf_daily,
            "rf_annual": pd.Series(rf_annual, index=idx)}


def steady(n, daily_ret):
    return 100.0 * np.cumprod(np.full(n, 1.0 + daily_ret))


N = 900  # ~3.5 years of business days


def test_rebalance_positions_are_month_ends():
    data = mk_data({"A": steady(N, 0.0)})
    pos = engine.rebalance_positions(data["px"])
    idx = data["px"].index
    for p in pos[:-1]:
        assert idx[p].month != idx[p + 1].month


def test_signal_on_for_uptrend_off_for_downtrend():
    data = mk_data({"UP": steady(N, 0.0008), "DOWN": steady(N, -0.0008)})
    S, B, pos = engine.compute_signals(data, mk_cfg())
    warm = 15 * 21
    live = [m for m, t in enumerate(pos) if t >= warm]
    assert all(S[m, 0] == 1.0 for m in live)      # uptrend held
    assert all(S[m, 1] == 0.0 for m in live)      # downtrend flat
    assert all(B[m, 0] > 0 and B[m, 1] > 0 for m in live)  # budgets exist regardless


def test_tbill_hurdle_blocks_weak_trends():
    # +2%/yr drift loses to a 5%/yr T-bill hurdle, passes a zero hurdle.
    drift = (1.02) ** (1 / 252) - 1
    data = mk_data({"WEAK": steady(N, drift)}, rf_annual=0.05)
    S_tb, _, pos = engine.compute_signals(data, mk_cfg(hurdle="tbill"))
    S_z, _, _ = engine.compute_signals(data, mk_cfg(hurdle="zero"))
    live = [m for m, t in enumerate(pos) if t >= 15 * 21]
    assert all(S_tb[m, 0] == 0.0 for m in live)
    assert all(S_z[m, 0] == 1.0 for m in live)


def test_inverse_vol_budgets_and_cap():
    rng = np.random.default_rng(7)
    calm = 100 * np.cumprod(1 + rng.normal(0.0003, 0.004, N))
    wild = 100 * np.cumprod(1 + rng.normal(0.0003, 0.02, N))
    data = mk_data({"CALM": calm, "WILD": wild})
    _, B, pos = engine.compute_signals(data, mk_cfg(max_weight=1.0))
    live = [m for m, t in enumerate(pos) if t >= 15 * 21]
    assert all(B[m, 0] > B[m, 1] for m in live)           # calm gets more budget
    assert all(abs(B[m].sum() - 1.0) < 1e-9 for m in live)
    _, B_cap, _ = engine.compute_signals(data, mk_cfg(max_weight=0.25))
    assert all(B_cap[m].max() <= 0.25 + 1e-12 for m in live)


def test_execution_lag_no_lookahead_and_costs():
    data = mk_data({"A": steady(120, 0.001)})
    pos = np.array([50])
    W_m = np.array([[1.0]])
    cfg = mk_cfg(execution_lag_days=1)
    out = engine.simulate(W_m, pos, data, cfg, cost_bps=5.0)
    r_a = data["rets"]["A"].to_numpy()
    # exec day = 51: costs charged, position NOT yet earning
    assert abs(out["cost"].iloc[51] - 5e-4) < 1e-12
    assert abs(out["ret"].iloc[51] - (0.0 - 5e-4)) < 1e-12
    assert out["invested"].iloc[51] == 0.0
    # day 52 onward: fully invested, earning the asset return
    assert out["invested"].iloc[52] == 1.0
    assert abs(out["ret"].iloc[52] - r_a[52]) < 1e-12
    # before exec: flat
    assert out["invested"].iloc[50] == 0.0


def test_cash_earns_tbill_when_flat():
    data = mk_data({"A": steady(120, 0.001)}, rf_annual=0.0504)
    pos = np.array([50])
    W_m = np.array([[0.0]])
    out = engine.simulate(W_m, pos, data, mk_cfg(), cost_bps=5.0)
    assert abs(out["ret"].iloc[60] - 0.0504 / 252) < 1e-12
    assert abs(out["cost"].iloc[51]) < 1e-15   # no turnover, no cost


def test_turnover_cost_on_partial_shift():
    data = mk_data({"A": steady(200, 0.0), "B": steady(200, 0.0)})
    pos = np.array([50, 100])
    W_m = np.array([[0.6, 0.0], [0.0, 0.6]])   # rotate A -> B
    out = engine.simulate(W_m, pos, data, mk_cfg(), cost_bps=10.0)
    assert abs(out["cost"].iloc[51] - 0.6 * 10 / 1e4) < 1e-15
    assert abs(out["cost"].iloc[101] - 1.2 * 10 / 1e4) < 1e-15  # sell .6, buy .6


def test_circular_shift_preserves_exposure():
    rng = np.random.default_rng(3)
    S = (rng.random(120) > 0.4).astype(float)
    for k in (1, 17, 63):
        assert np.roll(S, k).mean() == S.mean()


def test_run_strategy_end_to_end_smoke():
    rng = np.random.default_rng(11)
    prices = {f"T{i}": 100 * np.cumprod(1 + rng.normal(0.0003, 0.01, N))
              for i in range(6)}
    data = mk_data(prices, rf_annual=0.02)
    res = engine.run_strategy(data, mk_cfg(min_live_sleeves=5), cost_bps=5.0)
    d = res["daily"]
    assert len(d) > 400
    assert d["invested"].max() <= 1.0 + 1e-9
    assert d["invested"].min() >= 0.0
    assert np.isfinite(d["ret"]).all()


if __name__ == "__main__":
    fns = [(k, v) for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {exc}")
    sys.exit(1 if failed else 0)
