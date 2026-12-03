#!/usr/bin/env python3
"""Paper model: a new model built only from findings of published studies, rules fixed BEFORE the test.

Rules and their source
  1  only open market purchases of at least 100,000 $, no sales
     (Lakonishok & Lee 2001, Jeng, Metrick & Zeckhauser 2003: purchases are informative, sales not)
  2  only firms with a market value of 100 Mio. to 2 Mrd. $ at the filing
     (Lakonishok & Lee 2001: the signal is concentrated in smaller firms; below 100 Mio. $ the stocks
     are often hard to trade, above 2 Mrd. $ the data of this site show no signal)
  3  only opportunistic insiders (Cohen, Malloy & Pomorski 2012)
  4  bought at the close of the first trading day after the filing
     (Finance Research Letters 2024: the advantage fades quickly after the filing)
  5  every signal is bought with the same weight and held 3 months (63 trading days); no selection of
     the "best" ten, because the excess return sits in a few large winners that a narrow selection
     usually misses (results of the event study on this site)
  6  no rules on the distance to the 52 week high or after large losses: the event study showed that
     these effects were not stable
Variant B adds: at least one CEO or CFO or several insiders in the filing (Seyhun 1986, Alldredge &
Blank 2019). Counter check C: the same rules for firms above 2 Mrd. $.

Portfolio: every trading day the open positions are weighted equally (calendar time portfolio as in
the papers). On days without an open position the money earns nothing. Costs 0.25 % for each
purchase and each sale, because small stocks have wider spreads.
Known biases: firms that were delisted after a bankruptcy usually have no prices at Yahoo and are
missing, which flatters the result.
Output: data/paper_model.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fundamentals  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
PRICES = DATA / "cache" / "prices"
START = "2015-07-01"
HOLD = 63
COST = 0.0025
VARIANTS = {
    "A": ("Paper Modell", "Alle Insiderkäufe ab 100.000 $ in Firmen mit 100 Mio. bis 2 Mrd. $ Börsenwert, opportunistische Insider, Kauf am Tag nach der Meldung, 3 Monate halten."),
    "B": ("Paper Modell streng", "Wie das Paper Modell, zusätzlich muss ein CEO oder CFO kaufen oder mehrere Insider gleichzeitig."),
    "C": ("Gegenprobe große Firmen", "Dieselben Regeln für Firmen ab 2 Mrd. $ Börsenwert, bei denen die Studien keinen Vorteil erwarten."),
}
BENCH = {"SPY": "S&P 500", "IWM": "Russell 2000", "RSP": "S&P 500 gleich gewichtet"}
PERIODS = [("gesamt", START, "2100"), ("2015 bis 2018", START, "2019"), ("2019 bis 2021", "2019", "2022"), ("2022 bis 2024", "2022", "2025"), ("seit 2025", "2025", "2100")]
_c = {}


def q_of(tk):
    if tk not in _c:
        f = PRICES / f"{tk}.json"
        _c[tk] = json.loads(f.read_text()) if f.exists() else None
    return _c[tk]


def events(variant, fund, rows):
    by = defaultdict(list)
    for r in rows:
        by[(r["ticker"], r["filed"])].append(r)
    out, held_until = [], {}
    for (tk, filed), rs in sorted(by.items(), key=lambda x: x[0][1]):
        q = q_of(tk)
        if not q:
            continue
        i = idx_on(q, filed)
        if i is None or i < 1:
            continue
        if q["dates"][i] == filed:
            i += 1  # filings arrive mostly after the close: buy at the close of the next trading day
        if i >= len(q["dates"]) or (dt.date.fromisoformat(q["dates"][i]) - dt.date.fromisoformat(filed)).days > 7:
            continue
        if held_until.get(tk, "") >= q["dates"][i]:
            continue  # already held
        px = q["closes"][i - 1]
        f = fundamentals.at(fund.get(tk), filed)
        cap = f["shares"] * px if f and f.get("shares") else None
        if cap is None or px < 2 or not any(not r["routine"] for r in rs):
            continue
        if variant in ("A", "B") and not 1e8 <= cap < 2e9:
            continue
        if variant == "C" and cap < 2e9:
            continue
        if variant == "B" and not (any(r["ceo"] for r in rs) or len({r["owner"] for r in rs}) >= 2):
            continue
        j = min(i + HOLD, len(q["dates"]) - 1)
        held_until[tk] = q["dates"][j]
        out.append({"ticker": tk, "filed": filed, "entry": q["dates"][i], "exit": q["dates"][j], "i": i, "j": j, "cap": cap,
                    "ret": q["closes"][j] / q["closes"][i] - 1})
    return out


def portfolio(evs, days):
    pos = defaultdict(list)  # day -> daily returns of open positions
    for e in evs:
        q = q_of(e["ticker"])
        for k in range(e["i"] + 1, e["j"] + 1):
            r = q["closes"][k] / q["closes"][k - 1] - 1
            if k == e["i"] + 1:
                r -= COST
            if k == e["j"]:
                r -= COST
            pos[q["dates"][k]].append(r)
    daily = [(d, st.mean(pos[d]) if pos.get(d) else 0.0, len(pos.get(d, []))) for d in days]
    return daily


def stats(daily, bench, lo, hi):
    xs = [(d, r) for d, r, _ in daily if lo <= d < hi]
    if len(xs) < 60:
        return None
    v, peak, mdd = 1.0, 1.0, 0.0
    for _, r in xs:
        v *= 1 + r
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    yrs = len(xs) / 252
    out = {"cagr": round(v ** (1 / yrs) - 1, 4), "total": round(v - 1, 4), "max_dd": round(mdd, 4)}
    # monthly excess against each benchmark, with t value
    for b, q in bench.items():
        m = defaultdict(lambda: [1.0, None, None])
        for d, r in xs:
            m[d[:7]][0] *= 1 + r
        for k, mm in m.items():
            i0 = idx_on(q, k + "-01")
            nxt = (dt.date.fromisoformat(k + "-01").replace(day=28) + dt.timedelta(days=4)).replace(day=1).isoformat()
            i1 = idx_on(q, nxt)
            if i0 and i1:
                mm[1] = q["closes"][i1 - 1] / q["closes"][i0 - 1] - 1
        ex = [mm[0] - 1 - mm[1] for mm in m.values() if mm[1] is not None]
        bv = 1.0
        for mm in m.values():
            if mm[1] is not None:
                bv *= 1 + mm[1]
        se = st.stdev(ex) / len(ex) ** .5 if len(ex) > 2 else None
        out[b] = {"cagr": round(bv ** (12 / len(ex)) - 1, 4), "excess_m": round(st.mean(ex), 4), "t": round(st.mean(ex) / se, 2) if se else None,
                  "beat": round(sum(e > 0 for e in ex) / len(ex), 3)}
    return out


def live():
    """Current positions of the paper model from the daily insider data of the site (data/insiders.json).
    The opportunistic check needs three years of history and is left out here; in the test above it
    removed less than 1 % of the purchases."""
    import signals  # noqa: E402
    ins = json.loads((DATA / "insiders.json").read_text())["trades"]
    fund = fundamentals.load() if fundamentals.OUT.exists() else fundamentals.build(first_year=dt.date.today().year - 1)
    cut = (dt.date.today() - dt.timedelta(days=95)).isoformat()
    by = defaultdict(list)
    for t in ins:
        if t.get("type", "Kauf") == "Kauf" and not t.get("planned") and t["value"] >= 1e5 and t["filed"] >= cut and t.get("ticker"):
            by[t["ticker"]].append(t)
    out = []
    for tk, rs in sorted(by.items()):
        first = min(r["filed"] for r in rs)
        q = signals.quote(tk.replace(".", "-"), rng="6mo")
        if not q:
            continue
        i = idx_on(q, first)
        if i is None:
            continue
        if q["dates"][i] == first:
            i += 1
        if i >= len(q["dates"]):  # filed today, bought at the next close
            entry, px_in = None, None
        else:
            entry, px_in = q["dates"][i], q["closes"][i]
        held = len(q["dates"]) - 1 - i if entry else 0
        if held > HOLD:
            continue
        f = fundamentals.at(fund.get(tk), dt.date.today().isoformat())
        px = q["closes"][-1]
        cap = f["shares"] * px if f and f.get("shares") else None
        if cap is None or not 1e8 <= cap < 2e9 or px < 2:
            continue
        ceo = any(re.search(r"\b(CEO|CFO|Chief Executive|Chief Financial)\b", r.get("role") or "", re.I) for r in rs)
        people = len({r["owner"] for r in rs})
        out.append({"ticker": tk, "name": rs[0]["issuer"], "filed": first, "entry": entry, "entry_price": px_in, "price": px,
                    "ret": round(px / px_in - 1, 4) if px_in else None, "days_left": HOLD - held, "cap": round(cap), "value": round(sum(r["value"] for r in rs)),
                    "people": people, "ceo": ceo, "strict": ceo or people >= 2, "roles": ", ".join(sorted({r["role"] for r in rs if r.get("role")}))[:80]})
        time.sleep(0.3)
    out.sort(key=lambda x: x["filed"], reverse=True)
    print(f"live: {len(out)} positions", file=sys.stderr)
    return out


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= START]
    fund = fundamentals.load()
    bench = {b: q_of(b) for b in BENCH}
    spy = bench["SPY"]
    days = [d for d in spy["dates"] if d >= START]
    res = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "start": days[0], "end": days[-1], "hold": HOLD, "cost": COST,
           "benchmarks": BENCH, "variants": []}
    res["bench_curve"] = {}
    for b, q in bench.items():
        i0 = idx_on(q, START)
        cur = []
        for k in range(i0, len(q["dates"])):
            d = q["dates"][k]
            pt = [d, round(q["closes"][k] / q["closes"][i0 - 1], 4)]
            if cur and cur[-1][0][:7] == d[:7]:
                cur[-1] = pt
            else:
                cur.append(pt)
        res["bench_curve"][b] = cur
    for v, (name, rule) in VARIANTS.items():
        evs = events(v, fund, rows)
        daily = portfolio(evs, days)
        rets = [e["ret"] for e in evs]
        x = {"key": v, "name": name, "rule": rule, "trades": len(evs), "stocks": len({e["ticker"] for e in evs}),
             "avg_open": round(st.mean(n for _, _, n in daily), 1), "empty_days": sum(1 for _, _, n in daily if n == 0),
             "trade_avg": round(st.mean(rets), 4), "trade_median": round(st.median(rets), 4), "trade_hit": round(sum(r > 0 for r in rets) / len(rets), 3),
             "periods": {p: stats(daily, bench, lo, hi) for p, lo, hi in PERIODS}}
        v_, curve = 1.0, []
        for d, r, _ in daily:
            v_ *= 1 + r
            if not curve or curve[-1][0][:7] != d[:7]:
                curve.append([d, round(v_, 4)])
            else:
                curve[-1] = [d, round(v_, 4)]
        x["curve"] = curve
        res["variants"].append(x)
        g = x["periods"]
        print(f"{v} {name:26} Käufe {len(evs):5} offen Ø {x['avg_open']:5} | p.a. {g['gesamt']['cagr']:+.3f} SPY {g['gesamt']['SPY']['cagr']:+.3f} IWM {g['gesamt']['IWM']['cagr']:+.3f} | "
              f"MDD {g['gesamt']['max_dd']:+.2f} | vs IWM Ø/Monat {g['gesamt']['IWM']['excess_m']:+.4f} t {g['gesamt']['IWM']['t']} | "
              + " ".join(f"{p} {g[p]['cagr']:+.3f}/{g[p]['IWM']['cagr']:+.3f}" for p, _, _ in PERIODS[1:] if g[p]), file=sys.stderr)
    res["live"] = live()
    (DATA / "paper_model.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


def refresh_live():
    p = DATA / "paper_model.json"
    if not p.exists():
        return
    res = json.loads(p.read_text())
    res["live"] = live()
    res["live_updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    refresh_live() if "--live" in sys.argv else main()
