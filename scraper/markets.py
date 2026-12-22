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
    ("BZ=F", "Öl Brent", "Rohstoff", "$ je Barrel"),
    ("CL=F", "Öl WTI", "Rohstoff", "$ je Barrel"),
    ("EURUSD=X", "Euro in Dollar", "Währung", "US Dollar je Euro"),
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



SECTORS = [  # SPDR sector ETFs of the S&P 500 and the matching sector names used elsewhere on the site
    ("XLK", "Technologie", "Technologie"), ("XLF", "Finanzen", "Finanzen"), ("XLV", "Gesundheit", "Gesundheit"),
    ("XLE", "Energie", "Öl & Gas"), ("XLI", "Industrie", "Industrie"), ("XLY", "Zyklischer Konsum", "Handel & Konsum"),
    ("XLP", "Basiskonsum", "Nahrungsmittel"), ("XLU", "Versorger", "Versorger"), ("XLB", "Grundstoffe", "Rohstoffe & Metalle"),
    ("XLRE", "Immobilien", "Immobilien"), ("XLC", "Kommunikation", "Telekom & Medien"),
]
RRG_N = 10      # weeks for the normalisation window
RRG_TAIL = 6    # weeks shown as tail


def weekly(dates, closes):
    """Last close of every calendar week."""
    out = {}
    for d, c in zip(dates, closes):
        y, w, _ = dt.date.fromisoformat(d).isocalendar()
        out[(y, w)] = (d, c)
    return [out[k] for k in sorted(out)]


def zscore_series(xs, n):
    out = [None] * len(xs)
    for i in range(n - 1, len(xs)):
        win = [x for x in xs[i - n + 1:i + 1] if x is not None]
        if len(win) < n:
            continue
        m = sum(win) / n
        sd = (sum((x - m) ** 2 for x in win) / (n - 1)) ** 0.5
        out[i] = (xs[i] - m) / sd if sd else 0.0
    return out


def ema(xs, n):
    k, out, e = 2 / (n + 1), [], None
    for x in xs:
        e = x if e is None else x * k + e * (1 - k)
        out.append(e)
    return out


def rrg(etf, bench):
    """Approximation of the Relative Rotation Graph after Julius de Kempenaer, on weekly closes.
    RS-Ratio: short trend of the relative strength versus its long trend (100 = in line with the market).
    RS-Momentum: 4 week rate of change of the RS-Ratio, smoothed (100 = no change)."""
    b = dict(bench)
    pairs = [(d, c / b[d]) for d, c in etf if d in b]
    if len(pairs) < 40:
        return []
    rs = [r for _, r in pairs]
    ratio = [100 * s_ / l_ for s_, l_ in zip(ema(rs, 4), ema(rs, RRG_N * 2 + 6))]
    roc = [100 * (ratio[i] / ratio[i - 4] - 1) if i >= 4 else 0 for i in range(len(ratio))]
    mom = [100 + v for v in ema(roc, 3)]
    pts = [{"day": d, "x": round(x, 3), "y": round(y, 3)} for (d, _), x, y in zip(pairs, ratio, mom)]
    return pts[-RRG_TAIL:]


def quadrant(x, y):
    if x >= 100 and y >= 100:
        return "Führend"
    if x >= 100:
        return "Schwächer werdend"
    if y >= 100:
        return "Sich erholend"
    return "Nachlaufend"


def sector_rotation():
    spy = chart("SPY", "2y", "1d")
    if not spy:
        return None
    sd = series(spy)
    sw = weekly([d for d, _ in sd], [c for _, c in sd])
    spy_last = sd[-1][1]
    out = []
    for sym, name, site_sector in SECTORS:
        res = chart(sym, "2y", "1d")
        time.sleep(0.3)
        if not res:
            continue
        h = series(res)
        w = weekly([d for d, _ in h], [c for _, c in h])
        tail = rrg(w, sw)
        price = res["meta"].get("regularMarketPrice") or h[-1][1]
        rel = {}
        for key, days in (("1w", 7), ("1m", 30), ("3m", 91), ("1y", 365)):
            a, b = change(h, days, price), change(sd, days, spy_last)
            rel[key] = round(a - b, 5) if a is not None and b is not None else None
        x, y = (tail[-1]["x"], tail[-1]["y"]) if tail else (None, None)
        prev = quadrant(tail[-5]["x"], tail[-5]["y"]) if len(tail) >= 5 else None
        out.append({"symbol": sym, "name": name, "sector": site_sector, "price": price,
                    "change_1m": change(h, 30, price), "rel": rel, "tail": tail,
                    "quadrant": quadrant(x, y) if x is not None else None, "quadrant_4w": prev})
    return {"benchmark": "SPY", "window_weeks": RRG_N, "tail_weeks": RRG_TAIL, "sectors": out}


def btc_heatmaps():
    """Monthly return heatmap and 200 week moving average heatmap for Bitcoin (Yahoo Finance, since 2014)."""
    p0 = int(dt.datetime(2014, 9, 1, tzinfo=dt.timezone.utc).timestamp())
    res = None
    for host in ("query1", "query2"):
        try:
            r = s.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/BTC-USD",
                      params={"period1": p0, "period2": int(time.time()), "interval": "1d"}, timeout=60)
            if r.ok:
                res = r.json()["chart"]["result"][0]
                break
        except (requests.RequestException, KeyError, TypeError, IndexError, ValueError):
            pass
    if not res:
        return None
    h = series(res)
    # month end closes and monthly returns
    month_end = {}
    for d, c in h:
        month_end[d[:7]] = c
    keys = sorted(month_end)
    monthly = {}
    for a, b in zip(keys, keys[1:]):
        y, m = b[:4], int(b[5:7])
        monthly.setdefault(y, [None] * 12)[m - 1] = round(month_end[b] / month_end[a] - 1, 4)
    years = {}
    for y in sorted(monthly):
        prev = [k for k in keys if k < f"{y}-01"]
        base = month_end[prev[-1]] if prev else None
        last = [k for k in keys if k.startswith(y)][-1]
        years[y] = round(month_end[last] / base - 1, 4) if base else None
    # 200 week moving average and its 4 week change
    wk = weekly([d for d, _ in h], [c for _, c in h])
    pts = []
    for i in range(len(wk)):
        if i < 199:
            continue
        wma = sum(c for _, c in wk[i - 199:i + 1]) / 200
        pts.append([wk[i][0], round(wk[i][1], 2), round(wma, 2)])
    for i, p in enumerate(pts):
        p.append(round(p[2] / pts[i - 4][2] - 1, 4) if i >= 4 else None)
    return {"monthly": monthly, "yearly": years, "wma": pts, "weekly": [[d, round(c, 2)] for d, c in wk], "first": h[0][0], "last": h[-1][0]}


MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}


def btc_open_interest(old=None):
    """Open interest of all Bitcoin options on Deribit by strike (public API, no key)."""
    r = s.get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency",
              params={"currency": "BTC", "kind": "option"}, timeout=60)
    r.raise_for_status()
    rows = r.json()["result"]
    spot = None
    data = []
    for x in rows:
        try:
            _, exp, strike, kind = x["instrument_name"].split("-")
            d = dt.date(2000 + int(exp[-2:]), MONTHS[exp[-5:-2]], int(exp[:-5]))
        except (ValueError, KeyError):
            continue
        spot = spot or x.get("estimated_delivery_price")
        data.append({"exp": d.isoformat(), "strike": float(strike), "kind": kind, "oi": float(x.get("open_interest") or 0)})
    if not data or not spot:
        return old

    def by_strike(items):
        agg = {}
        for x in items:
            a = agg.setdefault(x["strike"], [0.0, 0.0])
            a[0 if x["kind"] == "C" else 1] += x["oi"]
        return [[k, round(v[0], 1), round(v[1], 1)] for k, v in sorted(agg.items()) if v[0] + v[1] > 0]

    def max_pain(items):
        strikes = sorted({x["strike"] for x in items})
        best, low = None, None
        for k in strikes:
            pay = sum(x["oi"] * max(0.0, k - x["strike"]) for x in items if x["kind"] == "C") + \
                  sum(x["oi"] * max(0.0, x["strike"] - k) for x in items if x["kind"] == "P")
            if low is None or pay < low:
                best, low = k, pay
        return best

    today = dt.date.today().isoformat()
    exps = {}
    for x in data:
        exps[x["exp"]] = exps.get(x["exp"], 0) + x["oi"]
    soon = [e for e in exps if today <= e <= (dt.date.today() + dt.timedelta(days=45)).isoformat()]
    big = max(soon, key=lambda e: exps[e]) if soon else min(exps)
    calls = sum(x["oi"] for x in data if x["kind"] == "C")
    puts = sum(x["oi"] for x in data if x["kind"] == "P")
    hist = [h for h in ((old or {}).get("history") or []) if h["day"] != today][-89:]
    hist.append({"day": today, "calls": round(calls), "puts": round(puts), "spot": round(spot)})
    return {"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "spot": round(spot, 2),
            "calls": round(calls), "puts": round(puts),
            "all": by_strike(data),
            "big_expiry": big, "big_expiry_oi": round(exps[big]), "big": by_strike([x for x in data if x["exp"] == big]),
            "max_pain": max_pain([x for x in data if x["exp"] == big]),
            "expiries": [[e, round(v)] for e, v in sorted(exps.items())], "history": hist}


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
    try:
        rotation = sector_rotation()
    except Exception as e:  # noqa: BLE001  keep the market quotes even if this part fails
        print(f"sector rotation failed: {e!r}", file=sys.stderr)
        rotation = old.get("rotation")
    try:
        btc = btc_heatmaps()
    except Exception as e:  # noqa: BLE001
        print(f"bitcoin heatmap failed: {e!r}", file=sys.stderr)
        btc = None
    btc = btc or old.get("btc")
    try:
        oi = btc_open_interest(old.get("btc_oi"))
    except Exception as e:  # noqa: BLE001
        print(f"bitcoin open interest failed: {e!r}", file=sys.stderr)
        oi = old.get("btc_oi")
    fx = chart("EURUSD=X", "5d", "1d")
    eurusd = fx["meta"].get("regularMarketPrice") if fx else old.get("eurusd")
    (DATA / "markets.json").write_text(json.dumps(
        {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "eurusd": eurusd, "markets": out, "rotation": rotation, "btc": btc, "btc_oi": oi},
        separators=(",", ":")))
    print(f"markets: {len(out)}", file=sys.stderr)


if __name__ == "__main__":
    main()
