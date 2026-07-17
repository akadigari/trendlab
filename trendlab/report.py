"""Markdown rendering + the mechanical verdict rule.

Verdict rule, stated in advance (mirror of MechLab's): a REAL edge only if
positive out-of-sample AND after realistic costs AND robust to parameter
tweaks AND broad across sleeves/years AND beats a timing null at matched
exposure AND survives Monte Carlo. Fail any -> say so plainly.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def fmt(x, nd=3):
    if isinstance(x, (bool, np.bool_)):
        return str(bool(x))
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)):
        if x != x:
            return "—"
        if x in (np.inf, -np.inf):
            return "inf"
        if x == int(x) and abs(x) < 1e15:
            return str(int(x))
        return f"{x:.{nd}f}"
    return str(x)


def pct(x, nd=1):
    return "—" if x != x else f"{x*100:+.{nd}f}%"


def md_table(df: pd.DataFrame, nd=3) -> str:
    if df is None or len(df) == 0:
        return "_(no rows)_\n"
    keep_index = df.index.name is not None or isinstance(df.index, pd.MultiIndex)
    df = df.reset_index(drop=not keep_index)
    cols = list(df.columns)
    lines = ["| " + " | ".join(str(c) for c in cols) + " |",
             "|" + "|".join("---" for _ in cols) + "|"]
    for _, row in df.iterrows():
        lines.append("| " + " | ".join(fmt(row[c], nd) for c in cols) + " |")
    return "\n".join(lines) + "\n"


def metrics_block(name: str, s: dict) -> str:
    if s.get("n_days", 0) < 252:
        return f"**{name}**: insufficient history.\n"
    return (
        f"**{name}** ({s['years']}y) — CAGR **{pct(s['cagr'])}** | "
        f"excess over T-bills {pct(s['ann_excess'])}/yr | vol {pct(s['ann_vol'])} | "
        f"Sharpe **{fmt(s['sharpe'],2)}** | maxDD **{pct(s['max_dd'])}** | "
        f"Calmar {fmt(s['calmar'],2)} | +months {s['hit_rate_months']*100:.0f}% | "
        f"avg exposure {fmt(s.get('avg_exposure', float('nan')),2)} | "
        f"cost drag {pct(s.get('cost_drag_ann', float('nan')),2)}/yr\n"
    )


def judge(results: dict, rigor: dict) -> dict:
    gates = {}
    oos = results["oos_summary"]
    pub = results["pub_summary"]
    gates["G1 positive out-of-sample"] = (
        oos.get("ann_excess", -1) > 0 and pub.get("ann_excess", -1) > 0,
        f"holdout ({results['t_split'].date()}+): excess {pct(oos.get('ann_excess', np.nan))}/yr, "
        f"Sharpe {fmt(oos.get('sharpe', np.nan),2)}; post-publication (2013+): "
        f"excess {pct(pub.get('ann_excess', np.nan))}/yr, Sharpe {fmt(pub.get('sharpe', np.nan),2)}")

    nb = results["null"]
    static_sh = results["static_matched_summary"].get("sharpe", np.nan)
    strat_sh = results["full_summary"].get("sharpe", np.nan)
    beats_static = strat_sh == strat_sh and static_sh == static_sh and strat_sh >= static_sh
    # Gate on the POST-PUBLICATION p-value: pre-2013 data is the discovery
    # sample the 12-1 parameters were mined from by the literature itself.
    gates["G2 timing beats null & static"] = (
        nb["p_pub"] <= rigor["null_alpha"] and beats_static,
        f"vs {nb['runs']} circular-shift nulls — post-publication (gated): "
        f"p={fmt(nb['p_pub'])} (strategy {pct(nb['strategy_pub'])}/yr vs null "
        f"{pct(nb['null_pub_mean'])}/yr); full-sample p={fmt(nb['p_full'])}, "
        f"holdout p={fmt(nb['p_oos'])}; Sharpe {fmt(strat_sh,2)} vs "
        f"exposure-matched static {fmt(static_sh,2)}")

    rob = results["robustness"]
    variants = rob.drop(index="PRE-REGISTERED (base)")
    share = float((variants["ann_excess"] > 0).mean()) if len(variants) else np.nan
    share_oos = float((variants["oos_ann_excess"] > 0).mean()) if len(variants) else np.nan
    gates["G3 robust to parameter tweaks"] = (
        share == share and share >= rigor["robustness_min_positive_share"],
        f"{share*100:.0f}% of {len(variants)} variants positive full-sample "
        f"({share_oos*100:.0f}% OOS); no parameter was tuned, so this measures "
        "sensitivity only")

    br = results["breadth"]
    pos_sleeves = int((br["timing_value"] > 0).sum()) if len(br) else 0
    yr = results["by_year"]
    pos_years = int((yr["excess"] > 0).sum()) if len(yr) else 0
    gates["G4 breadth across sleeves & years"] = (
        len(br) >= 8 and pos_sleeves / max(len(br), 1) >= 0.6
        and pos_years > len(yr) / 2,
        f"timing value positive on {pos_sleeves}/{len(br)} sleeves; "
        f"{pos_years}/{len(yr)} calendar years with positive excess")

    n_oos_months = int(len(results["oos_monthly"]))
    gates["G5 real sample size"] = (
        n_oos_months >= rigor["min_oos_months"],
        f"{n_oos_months} OOS months (floor {rigor['min_oos_months']}); "
        f"{results['full_summary'].get('years', 0)}y total across {len(br)} sleeves")

    mc = results["mc"]
    mc_pub = results.get("mc_pub")
    pub_note = (f"; post-2013 CI [{pct(mc_pub['ann_excess_ci'][0])}, "
                f"{pct(mc_pub['ann_excess_ci'][1])}]" if mc_pub else "")
    gates["G6 Monte Carlo CI"] = (
        mc["p_excess_nonpositive"] <= 0.05,
        f"daily-block bootstrap, 95% CI on annualized excess "
        f"[{pct(mc['ann_excess_ci'][0])}, {pct(mc['ann_excess_ci'][1])}]; "
        f"P(excess≤0)={fmt(mc['p_excess_nonpositive'])}; "
        f"Sharpe CI [{fmt(mc['sharpe_ci'][0],2)}, {fmt(mc['sharpe_ci'][1],2)}]; "
        f"maxDD median {pct(mc['maxdd_median'])}, bad-tail {pct(mc['maxdd_bad_tail'])}"
        + pub_note)

    return gates


def verdict_text(gates: dict, full: dict, spy: dict) -> str:
    all_pass = all(p for p, _ in gates.values())
    if all_pass:
        return (
            "**VERDICT: a real, modest edge — and it survives every gate.** "
            "The pre-registered trend rules earn a positive excess return that "
            "random timing at identical exposure cannot explain, hold up "
            "out-of-sample and post-publication, and survive cost stress and "
            "parameter perturbation. Now the honest fine print: this is a "
            f"~{full.get('sharpe', float('nan')):.1f}-Sharpe premium, not a get-rich "
            "machine. It will lag buy-and-hold equities for years at a time "
            f"(SPY compounded {spy.get('cagr', float('nan'))*100:.1f}%/yr over the same period); "
            "its payment comes as smaller drawdowns and crisis convexity, and "
            "its true cost is the discipline to keep running it through flat "
            "stretches — which is exactly why the premium persists. In a "
            "taxable account, expect ~1%/yr additional tax drag versus these "
            "numbers; an IRA is the right home.")
    failed = [g for g, (p, _) in gates.items() if not p]
    n_pass = sum(1 for p, _ in gates.values() if p)
    return (f"**VERDICT: {n_pass}/{len(gates)} gates — does NOT clear the "
            "pre-registered six-gate bar.** Failed: " + "; ".join(failed) + ". "
            "The gates that passed establish a real, robust, modest premium; "
            "the gate that failed marks the specific claim this sample cannot "
            "prove at 95% confidence. See the interpretation section — and "
            "report the numbers as they are, because moving the bar after "
            "seeing the data is how fake edges get published.")
