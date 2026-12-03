#!/usr/bin/env python3
"""Insider sales as a short signal, and hedging the paper model. Rules fixed before running.

Data: open market sales of insiders from the SEC Form 345 data sets (scraper/sales_history.py), one
event per company and month (the first filing of the month with sales of at least 1 Mio. $ in total),
companies with at least 100 Mio. $ market value and a price of at least 5 $. The short is opened at
the close of the trading day after the filing and closed after 1 and 3 months. A short gains when the
stock falls, so the tables show the return of the stock against the index: negative is good for the
short. Borrow fees are left out; for most large stocks they are below 0.5 % a year, for small and
heavily shorted stocks they can reach many percent.

Groups follow the literature
  Jeng, Metrick & Zeckhauser 2003, Lakonishok & Lee 2001   sales carry little information
  Cohen, Malloy & Pomorski 2012   opportunistic sellers (not the same month in the three years before)
  Seyhun 1986                     sales by CEO or CFO
  clusters                        three or more insiders selling within a month
  SEC rule 10b5-1 (flag since 2023)  sales under a trading plan are planned in advance
Part C, hedging: the paper model long and the Russell 2000 short over the same days (market neutral),
and the paper model long together with a short portfolio of the opportunistic sales.
Output: data/short_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fundamentals  # noqa: E402
import paper_model as pm  # noqa: E402
from hold_profit_test import prices_for  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
H = {"1 Monat": 21, "3 Monate": 63}
MIN_EVENT = 1e6


def routine_flags(sales):
    seen = defaultdict(set)
    for s in sales:
        y, m = int(s["date"][:4]), int(s["date"][5:7])
        seen[(s["ticker"], s["owner"])].add((y, m))
    for s in sales:
        y, m = int(s["date"][:4]), int(s["date"][5:7])
        s["routine"] = all((y - k, m) in seen[(s["ticker"], s["owner"])] for k in (1, 2, 3))


def build_events(sales, fund):
    by = defaultdict(list)
    for s in sales:
        by[(s["ticker"], s["filed"][:7])].append(s)
    evs = []
    for (tk, month), rs in by.items():
        first = min(r["filed"] for r in rs)
        day = [r for r in rs if r["filed"] == first]
        val = sum(r["value"] for r in day)
        if val < MIN_EVENT:
            continue
        px = day[0]["price"]
        f = fundamentals.at(fund.get(tk), first)
        cap = f["shares"] * px if f and f.get("shares") else None
        if cap is None or cap < 1e8 or px < 5:
            continue
        sellers = {r["owner"] for r in rs if r["filed"] <= (dt.date.fromisoformat(first) + dt.timedelta(days=30)).isoformat()}
        evs.append({"ticker": tk, "filed": first, "value": val, "cap": cap, "sellers": len(sellers), "ceo": any(r["ceo"] for r in day),
                    "opp": any(not r["routine"] for r in day), "plan": all(r["plan"] for r in day), "flag": all(r["has_plan_flag"] for r in day)})
    return evs


GROUPS = [
    ("Alle Verkäufe ab 1 Mio. $", "", lambda e: True),
    ("Verkäufe ab 10 Mio. $", "Größe", lambda e: e["value"] >= 1e7),
    ("Opportunistische Verkäufer", "Cohen u. a. 2012", lambda e: e["opp"]),
    ("Routinemäßige Verkäufer", "Cohen u. a. 2012", lambda e: not e["opp"]),
    ("Verkauf durch CEO oder CFO", "Seyhun 1986", lambda e: e["ceo"]),
    ("Drei oder mehr Verkäufer im Monat", "Cluster", lambda e: e["sellers"] >= 3),
    ("Opportunistisch, Cluster und CEO oder CFO", "Kombination", lambda e: e["opp"] and e["sellers"] >= 3 and e["ceo"]),
    ("Mit 10b5-1 Plan (seit 2023)", "SEC Regel 10b5-1", lambda e: e["flag"] and e["plan"]),
    ("Ohne 10b5-1 Plan (seit 2023)", "SEC Regel 10b5-1", lambda e: e["flag"] and not e["plan"]),
    ("Kleine Firmen 100 Mio. bis 2 Mrd. $", "Größe", lambda e: e["cap"] < 2e9),
    ("Opportunistisch in kleinen Firmen", "Größe", lambda e: e["cap"] < 2e9 and e["opp"]),
    ("Große Firmen ab 10 Mrd. $", "Größe", lambda e: e["cap"] >= 1e10),
    ("Meldungen 2015 bis 2018", "Zeitraum", lambda e: e["filed"] < "2019"),
    ("Meldungen 2019 bis 2021", "Zeitraum", lambda e: "2019" <= e["filed"] < "2022"),
    ("Meldungen 2022 bis 2024", "Zeitraum", lambda e: "2022" <= e["filed"] < "2025"),
    ("Meldungen seit 2025", "Zeitraum", lambda e: e["filed"] >= "2025"),
]


def main():
    sales = json.loads((DATA / "cache" / "insider_sales.json").read_text())
    routine_flags(sales)
    sales = [s for s in sales if s["filed"] >= pm.START]
    fund = fundamentals.load()
    evs = build_events(sales, fund)
    tks = sorted({e["ticker"] for e in evs})
    print(f"{len(evs)} events, {len(tks)} companies", file=sys.stderr)
    prices = {}
    missing = []
    for tk in tks + ["SPY", "IWM"]:
        q = pm.q_of(tk)  # cached closes are used whatever their age, only missing companies are requested
        if q:
            prices[tk] = q
        else:
            missing.append(tk)
    print(f"{len(prices)} cached, {len(missing)} to fetch", file=sys.stderr)
    prices.update(prices_for(missing))
    spy, iwm = prices["SPY"], prices["IWM"]
    rows = []
    for e in evs:
        q = prices.get(e["ticker"])
        if not q:
            continue
        i = idx_on(q, e["filed"])
        if i is None:
            continue
        if q["dates"][i] == e["filed"]:
            i += 1
        if i >= len(q["dates"]) or (dt.date.fromisoformat(q["dates"][i]) - dt.date.fromisoformat(e["filed"])).days > 7:
            continue
        r = dict(e, entry=q["dates"][i], i=i)
        for h, k in H.items():
            if i + k < len(q["closes"]):
                d0, d1 = q["dates"][i], q["dates"][i + k]
                a, b = idx_on(spy, d0), idx_on(spy, d1)
                c, d = idx_on(iwm, d0), idx_on(iwm, d1)
                s = q["closes"][i + k] / q["closes"][i] - 1
                r[h] = {"raw": s, "spy": s - (spy["closes"][b] / spy["closes"][a] - 1), "iwm": s - (iwm["closes"][d] / iwm["closes"][c] - 1)}
        rows.append(r)
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "events": len(rows), "companies": len({r["ticker"] for r in rows}),
           "first": min(r["filed"] for r in rows), "groups": []}
    for name, topic, test in GROUPS:
        xs = [r for r in rows if test(r)]
        g = {"name": name, "topic": topic, "n": len(xs)}
        for h in H:
            for b in ("spy", "iwm"):
                v = [r[h][b] for r in xs if h in r]
                if len(v) >= 20:
                    se = st.stdev(v) / len(v) ** .5
                    g[f"{h}|{b}"] = {"n": len(v), "excess": round(st.mean(v), 4), "median": round(st.median(v), 4), "t": round(st.mean(v) / se, 2),
                                     "fall": round(sum(x < 0 for x in v) / len(v), 3)}
            v = [r[h]["raw"] for r in xs if h in r]
            if v:
                g[f"{h}|squeeze"] = round(sum(x > 0.5 for x in v) / len(v), 4)  # share of shorts where the stock rose more than 50 %
        out["groups"].append(g)
        a = g.get("3 Monate|spy") or {}
        print(f"{name:44} n {len(xs):6} | 3M vs SPY Ø {a.get('excess', 0):+.4f} Median {a.get('median', 0):+.4f} t {a.get('t')} fällt {a.get('fall')} | über +50 % {g.get('3 Monate|squeeze')}", file=sys.stderr)
    # ---------------------------------------------------------------- Part C, hedges as calendar time portfolios
    days = [d for d in spy["dates"] if d >= pm.START]
    short_pos = defaultdict(list)
    for r in rows:
        if not r["opp"]:
            continue
        q = prices[r["ticker"]]
        j = min(r["i"] + 63, len(q["closes"]) - 1)
        for k in range(r["i"] + 1, j + 1):
            x = q["closes"][k] / q["closes"][k - 1] - 1
            short_pos[q["dates"][k]].append(x)
    rows_b = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows_b)
    rows_b = [r for r in rows_b if r["filed"] >= pm.START]
    long_daily = {d: r for d, r, _ in pm.portfolio(pm.events("A", fund, rows_b), days)}
    ib = {d: c for d, c in zip(iwm["dates"], iwm["closes"])}
    hedges = {"Paper Modell allein": [], "Paper Modell, Russell 2000 short": [], "Paper Modell, Verkaufssignale short": [], "Nur Verkaufssignale short": []}
    prev = None
    for d in days:
        c = ib.get(d)
        ri = (c / prev - 1) if c and prev else 0.0
        prev = c or prev
        lo = long_daily.get(d, 0.0)
        sh = -st.mean(short_pos[d]) if short_pos.get(d) else 0.0
        hedges["Paper Modell allein"].append((d, lo))
        hedges["Paper Modell, Russell 2000 short"].append((d, lo - ri))
        hedges["Paper Modell, Verkaufssignale short"].append((d, lo + sh))
        hedges["Nur Verkaufssignale short"].append((d, sh))
    out["hedges"] = []
    for name, ser in hedges.items():
        h = {"name": name, "periods": {}}
        for p, lo_, hi in pm.PERIODS:
            xs = [r for d, r in ser if lo_ <= d < hi]
            v, peak, mdd = 1.0, 1.0, 0.0
            for r in xs:
                v *= 1 + r
                peak = max(peak, v)
                mdd = min(mdd, v / peak - 1)
            sd = st.stdev(xs) * 252 ** .5 if len(xs) > 2 else None
            h["periods"][p] = {"cagr": round(v ** (252 / len(xs)) - 1, 4) if v > 0 else -1, "max_dd": round(mdd, 4), "vol": round(sd, 4) if sd else None}
        v, cur = 1.0, []
        for d, r in ser:
            v *= 1 + r
            if cur and cur[-1][0][:7] == d[:7]:
                cur[-1] = [d, round(v, 4)]
            else:
                cur.append([d, round(v, 4)])
        h["curve"] = cur
        out["hedges"].append(h)
        g = h["periods"]
        print(f"{name:38} p.a. {g['gesamt']['cagr']:+.3f} Vol {g['gesamt']['vol']} MDD {g['gesamt']['max_dd']:+.2f} | " + " ".join(f"{p} {g[p]['cagr']:+.3f}" for p, _, _ in pm.PERIODS[1:]), file=sys.stderr)
    (DATA / "short_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
