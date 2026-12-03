#!/usr/bin/env python3
"""Leverage and options on the paper model (scraper/paper_model.py, variant A). Rules fixed before running.

Part A, credit leverage. The daily returns of the paper model portfolio are multiplied by 1.5, 2 and 3.
Borrowed money costs the effective Federal Funds rate of the year plus 1.5 % (about what a cheap
broker charges). If the equity falls to zero the account is gone. The same is done for the Russell
2000 (IWM) as the yardstick.

Part B, call options instead of shares, synthetic. There are no free historical option prices, so
each purchase of the model is priced with Black and Scholes: volatility = realized volatility of the
60 trading days before the entry times a premium (1.0, 1.15, 1.3; implied volatility of small stocks
lies above realized volatility in most studies), maturity 4 months, sold after 3 months at the Black
and Scholes value with the same volatility. Strikes at the money and 10 % out of the money. Trading
costs 5 % of the option price per side (bid ask spreads of options on small stocks are wide; retail
spreads in Bryzgalova et al. 2023 average 12.6 % for weeklies). This is a model of what options would
have cost, not a record of real prices, and it ignores that many small firms have no listed options.

Output: data/leverage_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fundamentals  # noqa: E402
import paper_model as pm  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
FFR = {2015: .0013, 2016: .0040, 2017: .0100, 2018: .0183, 2019: .0216, 2020: .0038, 2021: .0008, 2022: .0168,
       2023: .0502, 2024: .0514, 2025: .0420, 2026: .0375}  # yearly averages of the effective Federal Funds rate
SPREAD = 0.015
LEVELS = [1, 1.5, 2, 3]
OPT_COST = 0.05
T0, T1 = 4 / 12, 4 / 12 - pm.HOLD / 252


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_call(s, k, t, r, v):
    if t <= 1e-6 or v <= 0:
        return max(s - k, 0.0)
    d1 = (math.log(s / k) + (r + v * v / 2) * t) / (v * math.sqrt(t))
    return s * ncdf(d1) - k * math.exp(-r * t) * ncdf(d1 - v * math.sqrt(t))


def lever(daily, L):
    v, peak, mdd, out = 1.0, 1.0, 0.0, []
    for d, r in daily:
        if v > 0:
            v *= 1 + L * r - (L - 1) * (FFR[int(d[:4])] + SPREAD) / 252
            v = max(v, 0.0)
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1) if peak > 0 else -1
        out.append((d, v))
    return out, mdd


def summary(curve, mdd, lo="", hi="9999"):
    xs = [(d, v) for d, v in curve if lo <= d < hi]
    if len(xs) < 60:
        return None
    v0 = next((v for d, v in reversed(curve) if d < lo), 1.0) if lo else 1.0
    v1 = xs[-1][1]
    yrs = len(xs) / 252
    if v0 <= 0:
        return {"cagr": -1.0, "end": 0.0}
    return {"cagr": round((v1 / v0) ** (1 / yrs) - 1, 4) if v1 > 0 else -1.0, "end": round(v1 / v0, 3)}


def worst_dd(curve, lo, hi):
    peak, mdd = None, 0.0
    for d, v in curve:
        if lo <= d < hi:
            peak = v if peak is None else max(peak, v)
            if peak > 0:
                mdd = min(mdd, v / peak - 1)
    return round(mdd, 4)


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= pm.START]
    fund = fundamentals.load()
    iwm = pm.q_of("IWM")
    days = [d for d in pm.q_of("SPY")["dates"] if d >= pm.START]
    evs = pm.events("A", fund, rows)
    daily = [(d, r) for d, r, _ in pm.portfolio(evs, days)]
    ib = {d: c for d, c in zip(iwm["dates"], iwm["closes"])}
    iwm_daily, prev = [], None
    for d in days:
        c = ib.get(d)
        iwm_daily.append((d, (c / prev - 1) if c and prev else 0.0))
        prev = c or prev
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "start": days[0], "end": days[-1], "spread": SPREAD,
           "leverage": [], "options": {}}
    for name, series in (("Paper Modell", daily), ("Russell 2000", iwm_daily)):
        for L in LEVELS:
            curve, mdd = lever(series, L)
            x = {"name": name, "L": L, "max_dd": round(mdd, 4), "periods": {}}
            for p, lo, hi in pm.PERIODS:
                s = summary(curve, mdd, lo if p != "gesamt" else "", hi)
                if s:
                    s["max_dd"] = worst_dd(curve, lo, hi)
                    x["periods"][p] = s
            x["curve"] = [[d, round(v, 4)] for k, (d, v) in enumerate(curve) if k == len(curve) - 1 or curve[k + 1][0][:7] != d[:7]]
            out["leverage"].append(x)
            g = x["periods"]
            print(f"{name:13} x{L:<3} p.a. {g['gesamt']['cagr']:+.3f} MDD {mdd:+.2f} | " + " ".join(f"{p} {g[p]['cagr']:+.3f}" for p, _, _ in pm.PERIODS[1:] if p in g), file=sys.stderr)
    # ---------------------------------------------------------------- synthetic options
    trades = []
    for e in evs:
        q = pm.q_of(e["ticker"])
        i, j, c = e["i"], e["j"], q["closes"]
        if i < 61 or j - i < pm.HOLD:
            continue
        lr = [math.log(c[k] / c[k - 1]) for k in range(i - 59, i + 1) if c[k - 1] > 0 and c[k] > 0]
        if len(lr) < 50:
            continue
        rv = st.stdev(lr) * math.sqrt(252)
        r = FFR[int(e["entry"][:4])]
        trades.append({"entry": e["entry"], "s0": c[i], "s1": c[j], "rv": rv, "r": r, "stock": c[j] / c[i] - 1})
    print(f"options: {len(trades)} trades, median realized volatility {st.median(t['rv'] for t in trades):.2f}", file=sys.stderr)
    for prem in (1.0, 1.15, 1.3):
        for mny, k_of in (("am Geld", 1.0), ("10 % aus dem Geld", 1.1)):
            rets = []
            for t in trades:
                v = t["rv"] * prem
                p0 = bs_call(t["s0"], t["s0"] * k_of, T0, t["r"], v) * (1 + OPT_COST)
                p1 = bs_call(t["s1"], t["s0"] * k_of, T1, t["r"], v) * (1 - OPT_COST)
                rets.append((t["entry"], p1 / p0 - 1 if p0 > 0 else -1.0))
            key = f"{prem}|{mny}"
            res = {"prem": prem, "moneyness": mny, "n": len(rets), "avg": round(st.mean(x for _, x in rets), 4), "median": round(st.median(x for _, x in rets), 4),
                   "hit": round(sum(x > 0 for _, x in rets) / len(rets), 3), "total_loss": round(sum(x <= -0.9 for _, x in rets) / len(rets), 3), "by_period": {}}
            for p, lo, hi in pm.PERIODS:
                xs = [x for d, x in rets if lo <= d < hi]
                if len(xs) >= 20:
                    res["by_period"][p] = {"n": len(xs), "avg": round(st.mean(xs), 4), "median": round(st.median(xs), 4)}
            out["options"][key] = res
            print(f"Option IV x{prem} {mny:18} Ø {res['avg']:+.3f} Median {res['median']:+.3f} Treffer {res['hit']:.0%} Totalverlust {res['total_loss']:.0%} | "
                  + " ".join(f"{p} {v['avg']:+.3f}" for p, v in res["by_period"].items()), file=sys.stderr)
    st_rets = [t["stock"] for t in trades]
    out["stock_same_trades"] = {"n": len(st_rets), "avg": round(st.mean(st_rets), 4), "median": round(st.median(st_rets), 4), "hit": round(sum(x > 0 for x in st_rets) / len(st_rets), 3),
                                "rv_median": round(st.median(t["rv"] for t in trades), 3)}
    print("Aktie selbst", out["stock_same_trades"], file=sys.stderr)
    (DATA / "leverage_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
