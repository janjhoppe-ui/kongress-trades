#!/usr/bin/env python3
"""Newer studies (2023 to 2026), checked with the data of this site.

Part A, every single insider purchase of at least 100,000 $ since 2015 (SEC Form 4 data sets),
measured as an event from the filing date. Rules fixed before looking at any result.
  Speed (Finance Research Letters 2024, "Insider filings as trading signals, does it pay to be
  fast?"): buying at the close of the first trading day after the filing compared with buying at the
  first close of the following month, as the model of this site does.
  Distance to the 52 week high (arXiv 2602.06198, 2026, data 2018 to 2024): purchases far below the
  52 week high, especially in mid sized firms, are followed by higher returns.
  Decay (thesis Aalto University 2025, data 2008 to 2024): the abnormal returns after insider
  purchases have shrunk by roughly two thirds.
  Opportunistic insiders (Cohen, Malloy & Pomorski 2012) as a reference.
Part B, members of Congress. Wei & Zhou, "Captain Gains on Capitol Hill" (NBER w34524, 2025): party
leaders and committee chairs earn abnormal returns, rank and file members do not.

Prices: daily closes from the local cache data/cache/prices (Yahoo). Only stocks that are in the cache
are measured, mostly stocks that appeared in the signals of this site or were bought by members of
Congress, which is reported. Every return is measured against SPY over exactly the same days.
Output: data/newer_test.json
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
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
PRICES = DATA / "cache" / "prices"
H = {"1 Monat": 21, "3 Monate": 63, "6 Monate": 126}
_cache = {}


def q_of(tk):
    if tk not in _cache:
        f = PRICES / f"{tk}.json"
        _cache[tk] = json.loads(f.read_text()) if f.exists() else None
    return _cache[tk]


def excess(q, spy, day, k, next_day=False):
    """Return over k trading days from the first close on or after day (the next close if next_day), minus SPY."""
    i = idx_on(q, day)
    if i is None:
        return None
    if next_day and q["dates"][i] == day:
        i += 1
    if i + k >= len(q["closes"]) or abs(dt.date.fromisoformat(q["dates"][i]).toordinal() - dt.date.fromisoformat(day).toordinal()) > 7:
        return None
    s = idx_on(spy, q["dates"][i])
    if s is None or s + k >= len(spy["closes"]) or spy["dates"][s] != q["dates"][i]:
        return None
    return (q["closes"][i + k] / q["closes"][i] - 1) - (spy["closes"][s + k] / spy["closes"][s] - 1)


def summ(v):
    v = [x for x in v if x is not None]
    if len(v) < 20:
        return None
    se = st.stdev(v) / len(v) ** .5
    return {"n": len(v), "excess": round(st.mean(v), 4), "median": round(st.median(v), 4), "se": round(se, 4), "t": round(st.mean(v) / se, 2),
            "beat": round(sum(x > 0 for x in v) / len(v), 3)}


def next_month(day):
    d = dt.date.fromisoformat(day)
    return (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1).isoformat()


# ---------------------------------------------------------------- part A
def part_a(spy):
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= "2015-01-01"]
    by = defaultdict(list)
    for r in rows:
        by[(r["ticker"], r["filed"])].append(r)
    events, last = [], {}
    for (tk, filed), rs in sorted(by.items(), key=lambda x: x[0][1]):
        if last.get(tk) and (dt.date.fromisoformat(filed) - dt.date.fromisoformat(last[tk])).days < 30:
            continue  # one event per stock and month, later filings of the same buying wave are skipped
        last[tk] = filed
        events.append({"ticker": tk, "filed": filed, "value": sum(r["value"] for r in rs), "opp": any(not r["routine"] for r in rs),
                       "people": len({r["owner"] for r in rs}), "price": rs[0]["price"]})
    fund = fundamentals.load()
    have = 0
    for e in events:
        q = q_of(e["ticker"])
        if not q:
            continue
        have += 1
        i = idx_on(q, e["filed"])
        if i is None or i < 252:
            continue
        hi = max(q["closes"][i - 252:i])
        e["below_high"] = 1 - q["closes"][i - 1] / hi
        f = fundamentals.at(fund.get(e["ticker"]), e["filed"])
        e["cap"] = f["shares"] * q["closes"][i - 1] if f and f.get("shares") else None
        for h, k in H.items():
            e[f"fast_{h}"] = excess(q, spy, e["filed"], k, next_day=True)
            e[f"month_{h}"] = excess(q, spy, next_month(e["filed"]), k)
    ev = [e for e in events if "below_high" in e]
    groups = [
        ("Alle Insiderkäufe", "", lambda e: True),
        ("Bis 10 % unter dem Jahreshoch", "52 Wochen Hoch", lambda e: e["below_high"] < 0.10),
        ("10 bis 30 % unter dem Jahreshoch", "52 Wochen Hoch", lambda e: 0.10 <= e["below_high"] < 0.30),
        ("30 bis 50 % unter dem Jahreshoch", "52 Wochen Hoch", lambda e: 0.30 <= e["below_high"] < 0.50),
        ("Über 50 % unter dem Jahreshoch", "52 Wochen Hoch", lambda e: e["below_high"] >= 0.50),
        ("Mittelgroß (300 Mio. bis 2 Mrd. $), über 30 % unter dem Hoch", "52 Wochen Hoch", lambda e: e.get("cap") and 3e8 <= e["cap"] < 2e9 and e["below_high"] >= 0.30),
        ("Unter 300 Mio. $ Börsenwert", "Größe", lambda e: e.get("cap") and e["cap"] < 3e8),
        ("300 Mio. bis 2 Mrd. $", "Größe", lambda e: e.get("cap") and 3e8 <= e["cap"] < 2e9),
        ("2 bis 10 Mrd. $", "Größe", lambda e: e.get("cap") and 2e9 <= e["cap"] < 1e10),
        ("Über 10 Mrd. $", "Größe", lambda e: e.get("cap") and e["cap"] >= 1e10),
        ("Opportunistische Insider", "Cohen u. a. 2012", lambda e: e["opp"]),
        ("Mehrere Insider in einer Meldung", "Cluster", lambda e: e["people"] >= 2),
        ("Meldungen 2015 bis 2018", "Zeitraum", lambda e: e["filed"] < "2019"),
        ("Meldungen 2019 bis 2021", "Zeitraum", lambda e: "2019" <= e["filed"] < "2022"),
        ("Meldungen 2022 bis 2024", "Zeitraum", lambda e: "2022" <= e["filed"] < "2025"),
        ("Meldungen seit 2025", "Zeitraum", lambda e: e["filed"] >= "2025"),
    ]
    out = []
    for name, topic, test in groups:
        xs = [e for e in ev if test(e)]
        g = {"name": name, "topic": topic, "events": len(xs)}
        for h in H:
            g[f"fast_{h}"] = summ([e[f"fast_{h}"] for e in xs])
            g[f"month_{h}"] = summ([e[f"month_{h}"] for e in xs])
        out.append(g)
        f3, m3 = g["fast_3 Monate"], g["month_3 Monate"]
        print(f"{name[:50]:50} n {len(xs):5} | sofort 1M {(g['fast_1 Monat'] or {}).get('excess')} 3M {f3 and f3['excess']} t {f3 and f3['t']} | Monatsanfang 1M {(g['month_1 Monat'] or {}).get('excess')} 3M {m3 and m3['excess']}", file=sys.stderr)
    meta = {"events": len(events), "with_prices": have, "measured": len(ev), "first": ev[0]["filed"] if ev else None, "last": ev[-1]["filed"] if ev else None}
    return out, meta


# ---------------------------------------------------------------- part B
# party leadership and committee chairs among the members who trade in the data of this site,
# with the period of the role (118th Congress until 3 January 2025, 119th from then on)
C119 = "2025-01-03"
ROLES = {
    "Lisa C. McClain": [("Führung", "2023-01-03", "2100", "Republikanische Fraktion, Sekretärin und ab 2025 Vorsitzende der Konferenz")],
    "Kevin Hern": [("Führung", "2023-01-03", "2100", "Vorsitzender des Republican Policy Committee")],
    "Katherine M. Clark": [("Führung", "2023-01-03", "2100", "Fraktionsgeschäftsführerin der Demokraten (Whip)")],
    "John Boozman": [("Vorsitz", C119, "2100", "Landwirtschaftsausschuss des Senats")],
    "Bruce Westerman": [("Vorsitz", "2023-01-03", "2100", "Ausschuss für Natürliche Ressourcen")],
    "James Comer": [("Vorsitz", "2023-01-03", "2100", "Aufsichtsausschuss (Oversight)")],
    "Virginia Foxx": [("Vorsitz", "2023-01-03", "2100", "Bildungsausschuss, ab 2025 Geschäftsordnungsausschuss")],
    "Shelley Moore Capito": [("Vorsitz", C119, "2100", "Umweltausschuss des Senats")],
    "Tim Walberg": [("Vorsitz", C119, "2100", "Bildungsausschuss")],
    "Lindsey Graham": [("Vorsitz", C119, "2100", "Haushaltsausschuss des Senats")],
    "Susan M. Collins": [("Vorsitz", C119, "2100", "Bewilligungsausschuss des Senats")],
    "J. French Hill": [("Vorsitz", C119, "2100", "Finanzausschuss")],
    "Rand Paul": [("Vorsitz", C119, "2100", "Heimatschutzausschuss des Senats")],
    "Roger Williams": [("Vorsitz", "2023-01-03", "2100", "Ausschuss für kleine Unternehmen")],
    "Michael Guest": [("Vorsitz", "2023-01-03", "2100", "Ethikausschuss")],
    "Gary C. Peters": [("Vorsitz", "2021-01-20", C119, "Heimatschutzausschuss des Senats")],
    "Sheldon Whitehouse": [("Vorsitz", "2023-01-03", C119, "Haushaltsausschuss des Senats")],
    "Mark R. Warner": [("Vorsitz", "2021-01-20", C119, "Geheimdienstausschuss des Senats")],
    "Ron Wyden": [("Vorsitz", "2021-01-20", C119, "Finanzausschuss des Senats")],
}


def role(member, day):
    for kind, a, b, _ in ROLES.get(member, []):
        if a <= day < b:
            return kind
    return None


def part_b(spy):
    t = json.loads((DATA / "trades.json").read_text())["trades"]
    buys = [x for x in t if x.get("ticker") and x["type"] == "Kauf" and x.get("asset_type") in ("ST", "Stock", None, "")]
    rows = []
    for x in buys:
        q = q_of(x["ticker"])
        if not q:
            continue
        r = {"member": x["member"], "role": role(x["member"], x["date"]), "amount": x.get("amount_min") or 0}
        for h, k in H.items():
            r[f"trade_{h}"] = excess(q, spy, x["date"], k)
            r[f"filed_{h}"] = excess(q, spy, x.get("filed") or x["date"], k, next_day=True)
        rows.append(r)
    groups = [("Alle Käufe", lambda r: True), ("Führung der Fraktionen", lambda r: r["role"] == "Führung"),
              ("Führung ohne Lisa McClain", lambda r: r["role"] == "Führung" and r["member"] != "Lisa C. McClain"),
              ("Ausschussvorsitzende", lambda r: r["role"] == "Vorsitz"), ("Führung und Vorsitz zusammen", lambda r: r["role"] is not None),
              ("Übrige Abgeordnete", lambda r: r["role"] is None)]
    out = []
    for name, test in groups:
        xs = [r for r in rows if test(r)]
        g = {"name": name, "n": len(xs), "members": len({r["member"] for r in xs})}
        for h in H:
            g[f"trade_{h}"] = summ([r[f"trade_{h}"] for r in xs])
            g[f"filed_{h}"] = summ([r[f"filed_{h}"] for r in xs])
        out.append(g)
        print(name, len(xs), {k: (v["excess"], v["t"], v["n"]) for k, v in g.items() if isinstance(v, dict)}, file=sys.stderr)
    per = []
    for m in ROLES:
        xs = [r for r in rows if r["member"] == m and r["role"]]
        if len(xs) >= 5:
            v = [r["filed_3 Monate"] for r in xs if r["filed_3 Monate"] is not None]
            per.append({"member": m, "roles": [x[3] for x in ROLES[m]], "kind": ROLES[m][0][0], "n": len(xs),
                        "filed_3": round(st.mean(v), 4) if v else None, "n3": len(v)})
    return out, sorted(per, key=lambda x: -x["n"])


def main():
    spy = q_of("SPY")
    a, am = part_a(spy)
    b, per = part_b(spy)
    (DATA / "newer_test.json").write_text(json.dumps({"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "insider": a, "insider_meta": am,
                                                      "congress": b, "congress_members": per}, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
