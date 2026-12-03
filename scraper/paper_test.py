#!/usr/bin/env python3
"""Findings of academic papers, checked with the data of this site.

Part A, insider purchases (data/cache/research_obs.json: every month since 2015 the 60 stocks with
the strongest insider and 13F signals, return of the following month). For each group an equal
weighted portfolio of all its stocks is formed every month and compared with the S&P 500 (SPY).
  Lakonishok & Lee (2001)            purchases are informative mainly in small firms
  Cohen, Malloy & Pomorski (2012)    opportunistic insiders carry the signal, routine ones do not
  Seyhun (1986), top executives      purchases by CEO or CFO
  Alldredge & Blank (2019), clusters several insiders buying at the same time
  size of the purchase               insiders raising their holding by at least 20 %
  Cohen, Polk & Silli (2010)         stocks that the observed 13F investors are buying
  contrarian insiders                purchases after the stock fell more than 30 % in a year
Part B, members of Congress (data/trades.json, purchases of stocks since 2015)
  Ziobrowski et al. (2004) found strong outperformance, Eggers & Hainmueller (2013) and Belmont et al.
  (2022) found none. Return of each purchase from the trade date and from the filing date (when the
  public learns of it) over 1, 3, 6 and 12 months, against SPY over the same days.
Output: data/paper_test.json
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
from hold_profit_test import prices_for  # noqa: E402
from hold_test import idx_on  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
SPLIT = "2025-01-01"


def cap(o, fund):
    f = fundamentals.at(fund.get(o["ticker"]), o["day"])
    return f["shares"] * o["price"] if f and f.get("shares") else None


GROUPS_A = [
    # key, paper, name, test, counter group (name, test)
    ("pool", "", "Alle Kandidaten", lambda o: True, None),
    ("small", "Lakonishok & Lee 2001", "Kleine Firmen unter 1 Mrd. $", lambda o: o["cap"] is not None and o["cap"] < 1e9,
     ("Große Firmen ab 1 Mrd. $", lambda o: o["cap"] is not None and o["cap"] >= 1e9)),
    ("opp", "Cohen, Malloy & Pomorski 2012", "Opportunistische Insider", lambda o: o["insider"] > 0 and o["opp"],
     ("Nur routinemäßige Insider", lambda o: o["insider"] > 0 and not o["opp"])),
    ("ceo", "Seyhun 1986", "Kauf durch CEO oder CFO", lambda o: o["insider"] > 0 and o["ceo"],
     ("Ohne CEO oder CFO", lambda o: o["insider"] > 0 and not o["ceo"])),
    ("cluster", "Alldredge & Blank 2019", "Mehrere Insider gleichzeitig", lambda o: o["insider"] >= 22,
     ("Ein einzelner Insider", lambda o: 0 < o["insider"] < 22)),
    ("stake", "Größe des Kaufs", "Bestand um mindestens 20 % erhöht", lambda o: o["insider"] > 0 and o["stake"] >= 0.2,
     ("Bestand um weniger als 5 % erhöht", lambda o: o["insider"] > 0 and 0 < o["stake"] < 0.05)),
    ("inst", "Cohen, Polk & Silli 2010", "Beobachtete 13F Investoren kaufen", lambda o: o["inst"] > 0,
     ("Ohne 13F Käufe", lambda o: o["inst"] == 0)),
    ("contra", "Lakonishok & Lee 2001, Kontrarian", "Kauf nach über 30 % Kursverlust im Jahr", lambda o: o["insider"] > 0 and o["mom"] < -0.3,
     ("Kauf nach steigendem Kurs", lambda o: o["insider"] > 0 and o["mom"] > 0)),
    ("combo", "Kombination der Studien", "Klein, opportunistisch und mehrere Insider",
     lambda o: o["cap"] is not None and o["cap"] < 1e9 and o["opp"] and o["insider"] >= 22, None),
]


def portfolio(obs, test):
    by = defaultdict(list)
    for o in obs:
        if test(o):
            by[o["day"]].append(o)
    months = [{"day": d, "ret": st.mean(o["r1"] for o in xs), "spy": xs[0]["r1_spy"], "n": len(xs)} for d, xs in sorted(by.items())]
    return months


def stats(ms):
    if len(ms) < 6:
        return None
    ex = [m["ret"] - m["spy"] for m in ms]
    v = s = 1.0
    for m in ms:
        v *= 1 + m["ret"]
        s *= 1 + m["spy"]
    yrs = len(ms) / 12
    se = st.stdev(ex) / len(ex) ** .5
    return {"months": len(ms), "stocks": round(st.mean(m["n"] for m in ms), 1), "excess": round(st.mean(ex), 4), "se": round(se, 4),
            "t": round(st.mean(ex) / se, 2) if se else None, "beat": round(sum(e > 0 for e in ex) / len(ex), 3),
            "cagr": round(v ** (1 / yrs) - 1, 4), "cagr_spy": round(s ** (1 / yrs) - 1, 4)}


def part_a():
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    fund = fundamentals.load()
    for o in obs:
        o["cap"] = cap(o, fund)
    out = []
    for key, paper, name, test, counter in GROUPS_A:
        g = {"key": key, "paper": paper, "name": name}
        for lbl, t in [("group", test)] + ([("counter", counter[1])] if counter else []):
            ms = portfolio(obs, t)
            g[lbl] = {"all": stats(ms), "before_2025": stats([m for m in ms if m["day"] < SPLIT]), "since_2025": stats([m for m in ms if m["day"] >= SPLIT])}
        if counter:
            g["counter_name"] = counter[0]
        out.append(g)
        a = g["group"]["all"]
        c = g.get("counter", {}).get("all")
        print(f"{name[:42]:42} Ø {a['excess']:+.4f} t {a['t']:+.2f} ({a['stocks']} je Monat) | vor 2025 {g['group']['before_2025']['excess']:+.4f} seit {(g['group']['since_2025'] or {}).get('excess', 0):+.4f}"
              + (f" || Gegengruppe Ø {c['excess']:+.4f} t {c['t']:+.2f}" if c else ""), file=sys.stderr)
    return out, {"observations": len(obs), "with_cap": sum(o["cap"] is not None for o in obs), "first": obs[0]["day"], "last": obs[-1]["day"]}


def part_b():
    t = json.loads((DATA / "trades.json").read_text())["trades"]
    buys = [x for x in t if x.get("ticker") and x["type"] == "Kauf" and x.get("asset_type") in ("ST", "Stock", None, "")]
    prices = prices_for(sorted({x["ticker"] for x in buys} | {"SPY"}))
    spy = prices["SPY"]
    H = {"1 Monat": 21, "3 Monate": 63, "6 Monate": 126, "12 Monate": 252}
    rows = []
    for x in buys:
        q = prices.get(x["ticker"])
        if not q:
            continue
        r = {"chamber": x["chamber"], "party": x.get("party"), "amount": x.get("amount_min") or 0, "date": x["date"], "lag": None}
        try:
            r["lag"] = (dt.date.fromisoformat(x["filed"]) - dt.date.fromisoformat(x["date"])).days
        except (ValueError, KeyError, TypeError):
            pass
        for base, day in (("trade", x["date"]), ("filed", x.get("filed") or x["date"])):
            i, s = idx_on(q, day), idx_on(spy, day)
            for h, k in H.items():
                ok = i is not None and s is not None and i + k < len(q["closes"]) and s + k < len(spy["closes"]) and abs(dt.date.fromisoformat(q["dates"][i]).toordinal() - dt.date.fromisoformat(day).toordinal()) < 7
                r[f"{base}_{h}"] = (q["closes"][i + k] / q["closes"][i] - 1) - (spy["closes"][s + k] / spy["closes"][s] - 1) if ok else None
        rows.append(r)
    groups = [("Alle Käufe", lambda r: True), ("Käufe ab 15.001 $", lambda r: r["amount"] >= 15001), ("Käufe ab 50.001 $", lambda r: r["amount"] >= 50001),
              ("ab 15.001 $, Käufe 2025", lambda r: r["amount"] >= 15001 and r["date"][:4] == "2025"), ("ab 15.001 $, Käufe 2026", lambda r: r["amount"] >= 15001 and r["date"][:4] == "2026"),
              ("Senat", lambda r: r["chamber"] == "Senate"), ("Repräsentantenhaus", lambda r: r["chamber"] == "House"),
              ("Demokraten", lambda r: r["party"] == "Democrat"), ("Republikaner", lambda r: r["party"] == "Republican")]
    out = []
    for name, test in groups:
        xs = [r for r in rows if test(r)]
        g = {"name": name, "n": len(xs), "h": {}}
        for base in ("trade", "filed"):
            for h in H:
                v = [r[f"{base}_{h}"] for r in xs if r[f"{base}_{h}"] is not None]
                if len(v) >= 10:
                    # trades of the same member and month are not independent; the standard error is a lower bound
                    g["h"][f"{base}_{h}"] = {"n": len(v), "excess": round(st.mean(v), 4), "median": round(st.median(v), 4),
                                             "se": round(st.stdev(v) / len(v) ** .5, 4), "beat": round(sum(e > 0 for e in v) / len(v), 3)}
        out.append(g)
        a, b = g["h"].get("trade_12 Monate"), g["h"].get("filed_12 Monate")
        print(name, len(xs), {k: (v["excess"], v["se"], v["n"]) for k, v in g["h"].items()}, file=sys.stderr)
    lags = [r["lag"] for r in rows if r["lag"] is not None and r["lag"] >= 0]
    meta = {"purchases": len(buys), "priced": len(rows), "lag_median": st.median(lags) if lags else None, "first": sorted(x["date"] for x in buys)[len(buys) // 100]}  # ignore a few very old late filings
    return out, meta


def main():
    a, am = part_a()
    b, bm = part_b()
    (DATA / "paper_test.json").write_text(json.dumps({"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "insider": a, "insider_meta": am,
                                                      "congress": b, "congress_meta": bm}, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
