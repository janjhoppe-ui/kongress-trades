#!/usr/bin/env python3
"""Popular strategies that people describe as successful, tested with the same rules for all.

Data: daily prices of ETFs from Yahoo with dividends reinvested (adjusted close), cached for a day.
Signals use only closes up to day t and are applied from the return of day t+1 on. Monthly strategies
decide on the last trading day of a month. Each change of position costs 0.1 % of the traded amount.
"Cash" earns the return of short US Treasuries (SHY).

  BH     Kaufen und halten S&P 500 (SPY), the yardstick
  SMA    200 Tage Linie: SPY while the S&P 500 closes above its 200 day average at month end, else IEF
  NDX    Nasdaq bei Aufwärtstrend: QQQ while SPY is above its 200 day average at month end, else IEF
  GC     Golden Cross: SPY while the 50 day average is above the 200 day average, else IEF (daily)
  GEM    Dual Momentum (Antonacci 2014): monthly, if the 12 month return of SPY beats cash, hold the
         better of SPY and international stocks (EFA), else bonds (IEF)
  GTAA   Faber (2006): SPY, EFA, IEF, real estate (VNQ) and commodities (DBC), a fifth each, each one
         only while above its 10 month average at month end, else cash
  SEC    Sector momentum: the 3 of 9 S&P sectors with the best 6 month return, monthly
  RSI2   Connors RSI(2) (2008): buy SPY at the close when RSI(2) < 10 and SPY is above its 200 day
         average, sell at the first close above the 5 day average; otherwise cash
  MAY    Sell in May: SPY from November to April, IEF from May to October
  6040   60 % SPY and 40 % IEF, rebalanced every month

Periods: the whole span, 2007 to 2014 and since 2015. Most rules were published before 2015, so the
years since then are the honest out of sample test.
Output: data/strategies_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import signals  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE = DATA / "cache" / "etf"
START = "2007-01-01"  # first full year with all ETFs and a 12 month history (DBC starts in 2006)
COST = 0.001
SECTORS = ["XLK", "XLF", "XLV", "XLY", "XLP", "XLE", "XLI", "XLU", "XLB"]
TICKERS = ["SPY", "QQQ", "EFA", "IEF", "SHY", "VNQ", "DBC"] + SECTORS
NAMES = {
    "BH": ("Kaufen und halten S&P 500", "Der Maßstab. Einmal kaufen und nie verkaufen."),
    "SMA": ("200 Tage Linie", "S&P 500, solange er am Monatsende über seinem 200 Tage Durchschnitt liegt, sonst Staatsanleihen."),
    "NDX": ("Nasdaq 100 im Aufwärtstrend", "Nasdaq 100, solange der S&P 500 über seiner 200 Tage Linie liegt, sonst Staatsanleihen. Auf Reddit und in Foren oft genannt."),
    "GC": ("Golden Cross", "S&P 500, solange der 50 Tage Durchschnitt über dem 200 Tage Durchschnitt liegt, sonst Staatsanleihen."),
    "GEM": ("Dual Momentum nach Antonacci", "Jeden Monat der stärkere von US und internationalen Aktien, solange US Aktien über ein Jahr besser liefen als Tagesgeld, sonst Anleihen."),
    "GTAA": ("Faber Trendfolge mit 5 Anlageklassen", "US Aktien, internationale Aktien, Anleihen, Immobilien und Rohstoffe zu je einem Fünftel, jede nur über ihrem 10 Monats Durchschnitt."),
    "SEC": ("Sektor Momentum", "Jeden Monat die 3 von 9 Branchen des S&P 500 mit der besten Rendite der letzten 6 Monate."),
    "RSI2": ("Connors RSI(2)", "Kurzfristig nach starken Rücksetzern im Aufwärtstrend kaufen und beim ersten Rebound verkaufen."),
    "MAY": ("Sell in May", "S&P 500 von November bis April, Staatsanleihen von Mai bis Oktober."),
    "6040": ("60/40 Portfolio", "60 % S&P 500 und 40 % Staatsanleihen, monatlich wieder ausgeglichen."),
}
PERIODS = [("gesamt", START, "2100"), ("2007 bis 2014", START, "2015-01-01"), ("seit 2015", "2015-01-01", "2100"), ("seit 2020", "2020-01-01", "2100")]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def fetch(tk):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{tk}.json"
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return json.loads(f.read_text())
    p0 = int(dt.datetime(2005, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    for i in range(3):
        r = signals.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{tk}",
                          params={"period1": p0, "period2": int(time.time()), "interval": "1d", "events": "div,split"}, timeout=30)
        if r.ok:
            res = r.json()["chart"]["result"][0]
            adj = res["indicators"]["adjclose"][0]["adjclose"]
            d = {dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(): c for t, c in zip(res["timestamp"], adj) if c}
            f.write_text(json.dumps(d))
            time.sleep(1.5)
            return d
        log("HTTP", r.status_code, tk)
        time.sleep(10 * (i + 1))
    raise SystemExit(f"no data for {tk}")


def sma(xs, n, i):
    return sum(xs[i - n + 1:i + 1]) / n if i >= n - 1 else None


def rsi2(xs, i):
    if i < 3:
        return None
    up = dn = 0.0
    for k in (i - 1, i):  # simple 2 period RSI
        ch = xs[k] - xs[k - 1]
        up += max(ch, 0)
        dn += max(-ch, 0)
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def main():
    raw = {tk: fetch(tk) for tk in TICKERS}
    days = sorted(set.intersection(*(set(v) for v in raw.values())))
    P = {tk: [raw[tk][d] for d in days] for tk in TICKERS}
    n = len(days)
    s0 = max(next(i for i, d in enumerate(days) if d >= START), 260)
    while not (days[s0 - 1][:7] != days[s0][:7]):  # start on the first day of a month
        s0 += 1
    month_end = [i == n - 1 or days[i][:7] != days[i + 1][:7] for i in range(n)]

    def ret(tk, i, k=1):
        return P[tk][i] / P[tk][i - k] - 1

    def target(key, i, prev):
        """Weights to hold from day i+1 on, decided with closes up to day i."""
        spy = P["SPY"]
        if key == "BH":
            return {"SPY": 1}
        if key == "6040":
            return {"SPY": .6, "IEF": .4} if month_end[i] or not prev else prev
        if key == "MAY":
            m = int(days[min(i + 1, n - 1)][5:7])
            return {"SPY": 1} if m >= 11 or m <= 4 else {"IEF": 1}
        if key == "GC":
            return {"SPY": 1} if sma(spy, 50, i) > sma(spy, 200, i) else {"IEF": 1}
        if key == "RSI2":
            inn = prev.get("SPY")
            if inn:
                return {"SHY": 1} if spy[i] > sma(spy, 5, i) else {"SPY": 1}
            return {"SPY": 1} if rsi2(spy, i) < 10 and spy[i] > sma(spy, 200, i) else {"SHY": 1}
        if not month_end[i] and prev:
            return prev
        if key == "SMA":
            return {"SPY": 1} if spy[i] > sma(spy, 200, i) else {"IEF": 1}
        if key == "NDX":
            return {"QQQ": 1} if spy[i] > sma(spy, 200, i) else {"IEF": 1}
        if key == "GEM":
            if ret("SPY", i, 252) <= ret("SHY", i, 252):
                return {"IEF": 1}
            return {"SPY": 1} if ret("SPY", i, 252) >= ret("EFA", i, 252) else {"EFA": 1}
        if key == "GTAA":
            w = {}
            for tk in ("SPY", "EFA", "IEF", "VNQ", "DBC"):
                k = "SHY" if P[tk][i] <= sma(P[tk], 210, i) else tk
                w[k] = w.get(k, 0) + .2
            return w
        if key == "SEC":
            best = sorted(SECTORS, key=lambda tk: -ret(tk, i, 126))[:3]
            return {tk: 1 / 3 for tk in best}
        raise ValueError(key)

    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "start": days[s0], "end": days[-1], "cost": COST, "strategies": []}
    for key, (name, rule) in NAMES.items():
        w, val, curve, daily, switches = {}, 1.0, [], [], 0
        w = target(key, s0, {})
        for i in range(s0 + 1, n):
            r = sum(x * ret(tk, i) for tk, x in w.items())
            # weights drift with returns until the next decision
            tot = sum(x * (1 + ret(tk, i)) for tk, x in w.items())
            drift = {tk: x * (1 + ret(tk, i)) / tot for tk, x in w.items()}
            new = target(key, i, drift)
            turn = sum(abs(new.get(tk, 0) - drift.get(tk, 0)) for tk in set(new) | set(drift)) / 2
            if turn > 1e-9 and new is not drift:
                switches += turn > 0.2
            else:
                new = drift
            r_net = (1 + r) * (1 - COST * turn) - 1
            val *= 1 + r_net
            daily.append((days[i], r_net))
            if month_end[i]:
                curve.append([days[i], round(val, 4)])
            w = new
        res = {"key": key, "name": name, "rule": rule, "switches_per_year": round(switches / ((n - s0) / 252), 1), "curve": curve, "periods": {}}
        for pname, lo, hi in PERIODS:
            xs = [r for d, r in daily if lo <= d < hi]
            rf = [ret("SHY", i) for i in range(s0 + 1, n) if lo <= days[i] < hi]
            yrs = len(xs) / 252
            v, peak, mdd = 1.0, 1.0, 0.0
            for r in xs:
                v *= 1 + r
                peak = max(peak, v)
                mdd = min(mdd, v / peak - 1)
            mean = sum(xs) / len(xs)
            sd = math.sqrt(sum((r - mean) ** 2 for r in xs) / (len(xs) - 1)) * math.sqrt(252)
            ex = [a - b for a, b in zip(xs, rf)]
            res["periods"][pname] = {"cagr": round(v ** (1 / yrs) - 1, 4), "total": round(v - 1, 4), "vol": round(sd, 4), "max_dd": round(mdd, 4),
                                     "sharpe": round(sum(ex) / len(ex) * 252 / sd, 2) if sd else None}
        out["strategies"].append(res)
        g = res["periods"]
        log(f"{key:5} {name[:34]:34} gesamt {g['gesamt']['cagr']:+.3f} MDD {g['gesamt']['max_dd']:+.2f} Sharpe {g['gesamt']['sharpe']} | "
            f"bis 2014 {g['2007 bis 2014']['cagr']:+.3f} | seit 2015 {g['seit 2015']['cagr']:+.3f} Sharpe {g['seit 2015']['sharpe']} | seit 2020 {g['seit 2020']['cagr']:+.3f} | Wechsel/J {res['switches_per_year']}")
    bh = out["strategies"][0]["periods"]
    for x in out["strategies"]:
        x["beats_bh"] = {p: x["periods"][p]["cagr"] > bh[p]["cagr"] for p in bh}
        x["better_risk"] = {p: (x["periods"][p]["sharpe"] or 0) > (bh[p]["sharpe"] or 0) for p in bh}
    (DATA / "strategies_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
