# TrendLab

The sequel to [MechLab](../mechlab). MechLab mechanized a hyped retail strategy (the
ICT/PB "mech model") and honestly killed it: zero pre-cost signal, −0.226R/trade after
costs, indistinguishable from random. TrendLab asks the natural next question: **what
does a strategy with a real edge look like, and can it survive the exact same rigor?**

The candidate wasn't picked by vibes: four contenders (trend following, dual momentum,
volatility risk premium, crypto funding carry) were argued by independent advocates and
scored by skeptical judges — see [docs/why-trend.md](docs/why-trend.md). Winner:
**diversified time-series momentum (trend following) on asset-class ETFs** — the
best-documented anomaly in empirical finance (Moskowitz-Ooi-Pedersen 2012; Hurst et
al. 2017: positive in every decade since 1880; live SG Trend Index since 2000).

## The strategy (pre-registered, zero tuning)

Every parameter is fixed **ex ante** from the published literature — citations sit next
to each value in [config.py](config.py). There is no tuning stage: if the strategy
works, it works with numbers published years ago, and everything after 2013 is
out-of-sample by construction.

- **Universe:** 10 asset-class ETFs — SPY, EFA, EEM (equities), IEF, TLT (Treasuries),
  LQD, HYG (credit), GLD (gold), DBC (commodities), VNQ (REITs).
- **Signal (monthly):** hold a sleeve if its trailing 12-month total return, skipping
  the most recent month, beats T-bills (MOP 2012; skip-month per Jegadeesh-Titman
  1993; T-bill hurdle per Antonacci). Otherwise that sleeve sits in T-bills.
- **Sizing:** inverse-volatility risk budgets, 25% cap per sleeve, no leverage, no
  shorting (Faber 2007 long/flat form).
- **Execution:** signals at month-end close, orders at the **next day's** close, 5bps
  one-way costs on all turnover. Cash earns the T-bill rate.

## The rigor gates (same bar MechLab had to clear)

1. **Out-of-sample** — chronological holdout (last 35%) *plus* the post-publication
   window (2013+), which no parameter could have been fit to.
2. **Timing null** — 1,000 runs that circularly shift each sleeve's on/off signal,
   preserving exposure, switch frequency, sizing and costs, destroying only the
   *alignment* with returns. Gated on the **post-publication window** (pre-2013 is the
   literature's own discovery sample). Also: an exposure-matched always-in benchmark,
   answering the published critique (Huang et al., JFE 2020) that TSMOM is just scaled
   long bias.
3. **Robustness** — lookbacks 6/9/15m, SMA variant, vol windows, weight caps,
   execution lag, rebalance-day offsets (timing luck), and 3×/5× cost stress.
4. **Breadth** — per-sleeve timing value (trend vs static on each asset) and per-year
   consistency.
5. **Sample size** — floor on out-of-sample months.
6. **Monte Carlo** — block bootstrap of **daily** returns (126-day blocks), so the
   drawdown distribution has the same granularity as the headline maxDD: CIs on excess
   return, Sharpe, drawdown.

## Results: 5 of 6 gates pass — a real premium, but the magic isn't the timing

22.9 years (2003–2026), 10 sleeves, all numbers net of costs:

- **Strategy: Sharpe 0.70, +3.7%/yr over T-bills, maxDD −16.2%** — vs SPY buy-and-hold
  (Sharpe 0.57, maxDD −55%) and 60/40 (0.66, −31%). Bootstrap CI on excess return
  [+1.7%, +5.4%] excludes zero; 100% of parameter perturbations (including 5× costs)
  stay positive; positive in the holdout and post-publication windows.
- **The failed gate is the finding:** against 1,000 random-timing clones with identical
  exposure, sizing and costs, the trend signal's post-publication edge is +1.9% vs
  +1.8%/yr — p = 0.44. The timing itself is statistically indistinguishable from
  random on post-2013 data, exactly echoing Huang et al. (JFE 2020). Most of the
  return is diversified multi-asset beta + inverse-vol construction.
- **What the timing demonstrably buys is the tails:** GFC +6.9% vs SPY −46%; 2022
  −3.2% vs 60/40's −16.4%. The cost: lagging every V-shaped recovery (2020). Trend is
  a drawdown hedge with ~break-even expected cost, not a return enhancer.
- The code survived a 52-agent adversarial review (look-ahead, statistics, data
  integrity, plausibility); all confirmed findings were fixed in the strict direction —
  including moving gate G2 itself to the tougher post-publication statistic.

Full scoreboard, benchmarks, crisis windows, per-sleeve breadth, robustness grid, and
verdict: [reports/report.md](reports/report.md).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python run_trendlab.py backtest    # downloads free data on first run
.venv/bin/python tests/test_trendlab.py      # unit tests (or: pytest tests/)
```

## Honest expectations (written before the results)

This is a **modest, real risk premium** — think Sharpe ~0.4–0.7 net, not a money
printer. It will lag buy-and-hold equities for years at a stretch (2010–2019 was a
famous desert), pays off in long bear markets (2008, 2022), gets whipsawed in V-shaped
crashes (2020), and its true cost is the discipline to keep running it — which is
precisely why the premium has survived two centuries and publication. In taxable
accounts expect ~1%/yr extra tax drag; an IRA is the right home. If the backtest had
shown Sharpe > 0.9, the pre-registered conclusion was "find the bug."
