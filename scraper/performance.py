#!/usr/bin/env python3
"""Compute how well each politician's stock trades of the last 12 months performed.

Method
  For every stock trade with a ticker whose trade date lies within the last 365 days,
  the dividend adjusted closing price on the trade date (or the last trading day before it)
  is compared with the latest close.
    Purchase:  return = P_now / P_trade - 1
    Sale:      return = -(P_now / P_trade - 1)   (a sale "wins" if the stock fell afterwards)
  The same is done for the S&P 500 ETF (SPY) over the identical window, which gives the
  excess return of each trade against simply holding the market.
  Per politician the simple (equal weighted) mean over all trades is reported, plus a
  mean weighted by the middle of the disclosed amount range.

Prices: Yahoo Finance chart API (no key required). Output: fields "ret" and "bench" on each
trade in data/trades.json and a ranking in data/performance.json.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WINDOW_DAYS = 365
MIN_TRADES = 5  # minimum number of priced trades for the ranking
STOCK_TYPES = {"ST", "Stock"}
BENCH = "SPY"

session = requests.Session()
session.headers["User-Agent"] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def yahoo_symbol(ticker: str) -> str:
    return ticker.strip().upper().replace(".", "-")


def history(symbol: str):
    """Return (dates, adjusted closes) sorted ascending, or None."""
    for host in ("query1", "query2"):
        try:
            r = session.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                            params={"range": "2y", "interval": "1d", "events": "div,splits"}, timeout=30)
        except requests.RequestException:
            continue
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            time.sleep(2)
            continue
        res = (r.json().get("chart") or {}).get("result")
        if not res or not res[0].get("timestamp"):
            return None
        res = res[0]
        closes = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or res["indicators"]["quote"][0]["close"]
        pts = [(dt.datetime.utcfromtimestamp(ts).date().isoformat(), c)
               for ts, c in zip(res["timestamp"], closes) if c]
        if not pts:
            return None
        return [p[0] for p in pts], [p[1] for p in pts]
    return None


def price_on(hist, day: str):
    dates, closes = hist
    i = bisect.bisect_right(dates, day) - 1
    if i < 0:
        return None
    # ignore if the last known price is more than a week before the trade (delisted, data gap)
    if (dt.date.fromisoformat(day) - dt.date.fromisoformat(dates[i])).days > 7:
        return None
    return closes[i]


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def main():
    db = json.loads((DATA / "trades.json").read_text())
    trades = db["trades"]
    today = dt.date.today()
    cutoff = (today - dt.timedelta(days=WINDOW_DAYS)).isoformat()

    for t in trades:
        t.pop("ret", None)
        t.pop("bench", None)
    window = [t for t in trades
              if t.get("ticker") and t.get("date") and t["date"] >= cutoff
              and t.get("asset_type") in STOCK_TYPES and t["type"] != "Tausch"]
    symbols = sorted({yahoo_symbol(t["ticker"]) for t in window} | {BENCH})
    log(f"{len(window)} trades in window, {len(symbols)} symbols")

    hist = {}
    for i, sym in enumerate(symbols, 1):
        h = history(sym)
        if h:
            hist[sym] = h
        time.sleep(0.15)
        if i % 100 == 0:
            log(f"  prices {i}/{len(symbols)}")
    if BENCH not in hist:
        raise SystemExit("benchmark prices missing, aborting without changes")
    bench = hist[BENCH]
    asof = bench[0][-1]

    priced = 0
    for t in window:
        h = hist.get(yahoo_symbol(t["ticker"]))
        if not h:
            continue
        p0, p1 = price_on(h, t["date"]), h[1][-1]
        b0, b1 = price_on(bench, t["date"]), bench[1][-1]
        if not p0 or not b0:
            continue
        sign = 1 if t["type"] == "Kauf" else -1
        t["ret"] = round(sign * (p1 / p0 - 1), 5)
        t["bench"] = round(sign * (b1 / b0 - 1), 5)
        priced += 1
    log(f"priced trades: {priced}")

    members = {}
    for t in window:
        if "ret" not in t:
            continue
        m = members.setdefault(t["member"], {
            "member": t["member"], "party": t.get("party", ""), "chamber": t["chamber"],
            "state": t.get("state", ""), "district": t.get("district", ""), "rets": [], "excess": [],
            "weights": [], "buys": 0, "sells": 0, "tickers": {}})
        m["rets"].append(t["ret"])
        m["excess"].append(t["ret"] - t["bench"])
        lo, hi = t.get("amount_min") or 0, t.get("amount_max")
        m["weights"].append((lo + hi) / 2 if hi else lo)
        m["buys" if t["type"] == "Kauf" else "sells"] += 1
        m["tickers"][t["ticker"]] = m["tickers"].get(t["ticker"], 0) + 1

    ranking = []
    for m in members.values():
        n = len(m["rets"])
        wsum = sum(m["weights"]) or 1
        ranking.append({
            "member": m["member"], "party": m["party"], "chamber": m["chamber"],
            "state": m["state"], "district": m["district"], "n": n,
            "avg_ret": round(mean(m["rets"]), 5),
            "avg_excess": round(mean(m["excess"]), 5),
            "weighted_ret": round(sum(r * w for r, w in zip(m["rets"], m["weights"])) / wsum, 5),
            "hit_rate": round(sum(1 for r in m["rets"] if r > 0) / n, 4),
            "buys": m["buys"], "sells": m["sells"],
            "top_tickers": [k for k, _ in sorted(m["tickers"].items(), key=lambda kv: -kv[1])[:5]],
            "ranked": n >= MIN_TRADES,
        })
    ranking.sort(key=lambda r: (not r["ranked"], -r["avg_ret"]))

    spy_year = None
    b_year = price_on(bench, cutoff)
    if b_year:
        spy_year = round(bench[1][-1] / b_year - 1, 5)

    perf = {"asof": asof, "window_start": cutoff, "min_trades": MIN_TRADES,
            "benchmark": BENCH, "benchmark_1y": spy_year, "priced_trades": priced,
            "window_trades": len(window), "members": ranking}
    (DATA / "performance.json").write_text(json.dumps(perf, ensure_ascii=False, separators=(",", ":")))
    (DATA / "trades.json").write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")))
    log(f"members: {len(ranking)}, ranked: {sum(r['ranked'] for r in ranking)}")


if __name__ == "__main__":
    main()
