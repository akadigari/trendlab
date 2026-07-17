# Why trend following? — the selection record

Before writing any code, four candidate "actually works" strategies were argued by
independent advocates and scored by two skeptical judges (one weighting evidence,
one weighting implementability + testability). This document records the decision
so the strategy choice itself is auditable, not vibes.

## Candidates and scores

| Candidate | Judge 1 (evidence-weighted, /50) | Judge 2 (implementability-weighted, /10) |
|---|---|---|
| **Diversified ETF time-series momentum (trend)** | **45** | **9.3** |
| Dual momentum (GEM-style rotation) | 43 | 9.0 |
| Volatility risk premium (index put-writing) | 36 | 6.8 |
| Crypto perpetual funding-rate carry | 28 | 6.1 |

**Unanimous winner: diversified time-series momentum on liquid ETFs.**

## Why it won

1. **Only candidate whose live, post-publication record attaches to the strategy
   as traded** — the SG Trend Index (investable CTA benchmark, live since 2000)
   shows a diminished-but-positive ~0.3–0.5 Sharpe, with the crisis-alpha payoff
   arriving on schedule in 2022 (+20–27% while 60/40 lost ~17%).
2. **Deepest evidence base in empirical finance:** Moskowitz, Ooi & Pedersen (JFE
   2012) across 58 futures markets; Hurst, Ooi & Pedersen (JPM 2017) positive in
   every decade since 1880; Lempérière et al. (2014) t-stats ~10 over two
   centuries; Geczy & Samonov (FAJ 2016) back to 1801.
3. **A persistence mechanism that survives publication:** slow information
   diffusion + herding (behavioral hardware), non-profit-seeking flows (hedgers,
   rebalancers), and career-risk limits to arbitrage — the strategy demands
   sitting through years of underperformance (2010–2019), which benchmarked
   institutions and impatient retail cannot do. The discomfort IS the payment.
4. **Cost structure is the anti-MechLab:** ~1–3 signal flips per sleeve per year
   on ETFs with 1–3bp spreads → cost drag <10% of the gross edge. The mech model
   died because costs were ~30–50% of its target per trade.
5. **Fully testable with free data on the exact tradeable instruments** (Yahoo
   dividend-adjusted daily closes, FRED T-bills), 20+ years.

## Why the others lost

- **Dual momentum (GEM):** same literature, but the specific top-N rotation adds a
  specification garden, its timing claim rests on ~4 bear markets, and GEM has
  lagged the S&P since publication. Close second; effectively unified into this
  build as the T-bill-hurdle ("absolute momentum") component.
- **Put-writing (VRP):** real premium, but the version testable with free data
  (CBOE PUT index) is not the version a small account can trade (defined-risk
  spreads), and ~180 monthly observations are dominated by a handful of crashes.
- **Crypto funding carry:** real, contractually observable edge — but a ~10-year
  sample, and the dominant risk (exchange failure, e.g. FTX) is invisible in the
  downloadable P&L, so a backtest structurally overstates it. Fine as a side
  paper-sim (see `funding_arb/`), wrong as the flagship rigor project.

## Design constraints the panel imposed

- **Pre-registration:** all parameters fixed from the published papers (12-1
  momentum, T-bill hurdle, 10-month SMA variant, inverse-vol sizing, monthly
  rebalance). No tuning stage at all. Everything post-2013 is out-of-sample by
  construction.
- **The Huang et al. (JFE 2020) critique must be answered:** TSMOM's alpha may be
  volatility scaling + long bias rather than timing skill. Hence the
  exposure-matched static benchmark and the circular-shift timing null.
- **Rebalance-timing luck must be tested** (day-of-month offsets).
- **Honest expectations:** net Sharpe ~0.4–0.7. If the backtest shows >0.9, the
  correct conclusion is a bug, not genius.
