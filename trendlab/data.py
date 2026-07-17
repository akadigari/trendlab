"""Data layer: Yahoo Finance daily bars (dividend-adjusted) + FRED T-bills.

Adjusted closes are total-return series (dividends reinvested) — essential
for bond/credit ETFs where distributions are most of the return. Raw closes
are kept for reference. Everything is cached locally; delete data/cache to
refresh.
"""

from __future__ import annotations

import json
import ssl
import time
import urllib.request
from io import StringIO
from pathlib import Path

import certifi
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"

_SSL = ssl.create_default_context(cafile=certifi.where())
_UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) TrendLab/1.0 research"}

_YAHOO = ("https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
          "?period1=0&period2=9999999999&interval=1d")
_FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=60, context=_SSL) as resp:
        return resp.read()


def fetch_etf(ticker: str, retries: int = 3) -> pd.DataFrame:
    """Daily [close, adjclose] for one ticker, cached."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{ticker}.pkl"
    if cache.exists():
        return pd.read_pickle(cache)
    last_exc = None
    for attempt in range(retries):
        try:
            raw = json.loads(_get(_YAHOO.format(ticker=ticker)))
            res = raw["chart"]["result"][0]
            ts = pd.to_datetime(res["timestamp"], unit="s", utc=True)
            # Yahoo stamps bars with exchange-local open time; normalize to date.
            idx = ts.tz_convert("America/New_York").normalize().tz_localize(None)
            df = pd.DataFrame({
                "close": res["indicators"]["quote"][0]["close"],
                "adjclose": res["indicators"]["adjclose"][0]["adjclose"],
            }, index=idx)
            df = df.dropna()
            df = df[~df.index.duplicated(keep="last")].sort_index()
            # Yahoo serves an in-progress bar for the current session; a live
            # mid-day quote is not a close. Keep settled days only.
            today_ny = (pd.Timestamp.now(tz="America/New_York")
                        .normalize().tz_localize(None))
            df = df[df.index < today_ny]
            df.to_pickle(cache)
            return df
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"Yahoo fetch failed for {ticker}: {last_exc}")


def fetch_tbill(series: str, retries: int = 4) -> pd.Series:
    """Daily risk-free rate (annualized decimal) from FRED, forward-filled."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"fred_{series}.pkl"
    if cache.exists():
        return pd.read_pickle(cache)
    url = _FRED.format(series=series)
    txt = None
    for attempt in range(retries):
        try:
            txt = _get(url).decode()
            break
        except Exception:  # noqa: BLE001 — FRED sometimes stalls urllib; curl fallback below
            time.sleep(2.0 * (attempt + 1))
    if txt is None:
        import subprocess
        proc = subprocess.run(["curl", "-s", "--max-time", "60", url],
                              capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not proc.stdout.startswith("observation_date"):
            raise RuntimeError(f"FRED fetch failed for {series} (urllib and curl)")
        txt = proc.stdout
    df = pd.read_csv(StringIO(txt))
    df.columns = ["date", "rate"]
    df["date"] = pd.to_datetime(df["date"])
    df["rate"] = pd.to_numeric(df["rate"], errors="coerce")
    s = df.set_index("date")["rate"].div(100.0).ffill()
    s.to_pickle(cache)
    return s


def load_all(universe: dict, rf_series: str) -> dict:
    """Aligned daily panel: adjusted closes, total returns, risk-free rate."""
    prices = {}
    for ticker in universe:
        df = fetch_etf(ticker)
        prices[ticker] = df["adjclose"]
        time.sleep(0.5)
    px = pd.DataFrame(prices).sort_index()
    # Keep only days where at least one sleeve trades (drops weekends/holidays)
    px = px.dropna(how="all")
    rets = px.pct_change(fill_method=None)

    rf_annual = fetch_tbill(rf_series).reindex(px.index).ffill().bfill()
    rf_daily = rf_annual / 252.0

    return {"px": px, "rets": rets, "rf_daily": rf_daily, "rf_annual": rf_annual}
