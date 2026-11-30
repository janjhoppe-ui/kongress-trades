#!/usr/bin/env python3
"""Current quotes and one year history for major markets (Yahoo Finance chart API).
Output: data/markets.json. Runs every hour via GitHub Actions."""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
MARKETS = [
    ("^GSPC", "S&P 500", "Index", "Punkte"),
    ("^IXIC", "Nasdaq Composite", "Index", "Punkte"),
    ("GC=F", "Gold", "Rohstoff", "$ je Feinunze"),
    ("SI=F", "Silber", "Rohstoff", "$ je Feinunze"),
    ("BTC-USD", "Bitcoin", "Kryptowährung", "$"),
    ("ETH-USD", "Ethereum", "Kryptowährung", "$"),
]
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def chart(symbol, rng, interval):
    for host in ("query1", "query2"):
        try:
            r = s.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                      params={"range": rng, "interval": interval}, timeout=30)
            if r.ok:
                return r.json()["chart"]["result"][0]
        except (requests.RequestException, KeyError, TypeError, IndexError):
            pass
        time.sleep(1)
    return None


def series(res):
    q = res["indicators"]["quote"][0]["close"]
    return [[dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(), round(c, 4)]
            for t, c in zip(res.get("timestamp") or [], q) if c is not None]


def change(hist, days, price):
    if not hist:
        return None
    target = (dt.date.fromisoformat(hist[-1][0]) - dt.timedelta(days=days)).isoformat()
    base = next((c for d, c in reversed(hist) if d <= target), None)
    return round(price / base - 1, 5) if base else None


def main():
    old = json.loads((DATA / "markets.json").read_text()) if (DATA / "markets.json").exists() else {"markets": []}
    old_by = {m["symbol"]: m for m in old.get("markets", [])}
    out = []
    for sym, name, kind, unit in MARKETS:
        res = chart(sym, "5y", "1d")
        if not res:
            print(f"{sym}: no data", file=sys.stderr)
            if sym in old_by:
                out.append(old_by[sym])
            continue
        meta = res["meta"]
        hist = series(res)
        price = meta.get("regularMarketPrice") or hist[-1][1]
        prev = None
        intraday = chart(sym, "1d", "5m")
        day_series = []
        if intraday:
            prev = intraday["meta"].get("chartPreviousClose") or intraday["meta"].get("previousClose")
            day_series = [[dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="minutes"), round(c, 4)]
                          for t, c in zip(intraday.get("timestamp") or [], intraday["indicators"]["quote"][0]["close"]) if c is not None]
        if prev is None and len(hist) > 1:
            prev = hist[-2][1]
        ytd_base = next((c for d, c in reversed(hist) if d < f"{dt.date.today().year}-01-01"), None)
        t = meta.get("regularMarketTime")
        out.append({
            "symbol": sym, "name": name, "kind": kind, "unit": unit, "currency": meta.get("currency", "USD"),
            "price": price, "prev_close": prev,
            "change_1d": round(price / prev - 1, 5) if prev else None,
            "change_1w": change(hist, 7, price), "change_1m": change(hist, 30, price),
            "change_ytd": round(price / ytd_base - 1, 5) if ytd_base else None,
            "change_1y": change(hist, 365, price), "change_5y": change(hist, 365 * 5 - 5, price),
            "high_52w": max((c for d, c in hist[-252:]), default=None),
            "low_52w": min((c for d, c in hist[-252:]), default=None),
            "time": dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="minutes") if t else None,
            "history": hist, "intraday": day_series,
        })
        time.sleep(0.3)
    fx = chart("EURUSD=X", "5d", "1d")
    eurusd = fx["meta"].get("regularMarketPrice") if fx else old.get("eurusd")
    (DATA / "markets.json").write_text(json.dumps(
        {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "eurusd": eurusd, "markets": out},
        separators=(",", ":")))
    print(f"markets: {len(out)}", file=sys.stderr)


if __name__ == "__main__":
    main()
