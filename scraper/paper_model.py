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
BIG = 0.0014  # purchase value over market value, variant F (insider_detail_test.py, top third)
VARIANTS = {
    "A": ("Paper Modell", "Alle Insiderkäufe ab 100.000 $ in Firmen mit 100 Mio. bis 2 Mrd. $ Börsenwert, opportunistische Insider, Kauf am Tag nach der Meldung, 3 Monate halten."),
    "B": ("Paper Modell streng", "Wie das Paper Modell, zusätzlich muss ein CEO oder CFO kaufen oder mehrere Insider gleichzeitig."),
    "D": ("Paper Modell mit Momentum", "Wie das Paper Modell, aber nur Käufe, nach denen der Kurs im Monat vor der Meldung um mehr als 10 % gestiegen war (Zhao 2026, im Test mit den Daten dieser Seite bestätigt)."),
    "E": ("Paper Modell technisch", "Wie das Paper Modell, aber nur Käufe mit einem Point and Figure Kaufsignal und einem Kurs über der 200 Tage Linie am Meldetag. Beide Regeln bestanden einzeln den Test der technischen Methoden, die Kombination wurde danach gewählt."),
    "F": ("Paper Modell Momentum groß", "Wie die Momentum Variante, aber nur Käufe, deren Betrag mindestens 0,14 % des Börsenwerts erreicht (Chung, Sul und Wang). Die Regel bestand den Test der Kaufdetails nur knapp, die Schwelle wurde dabei aus den Daten gewählt."),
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
        if variant in ("A", "B", "D", "E", "F") and not 1e8 <= cap < 2e9:
            continue
        if variant == "C" and cap < 2e9:
            continue
        if variant == "B" and not (any(r["ceo"] for r in rs) or len({r["owner"] for r in rs}) >= 2):
            continue
        if variant in ("D", "F") and not (i >= 22 and q["closes"][i - 1] / q["closes"][i - 22] - 1 > 0.10):
            continue
        if variant == "F" and sum(r.get("value") or 0 for r in rs) / cap < BIG:
            continue
        if variant == "E" and not tech_ok(q["closes"][max(0, i - 400):i]):
            continue
        j = min(i + HOLD, len(q["dates"]) - 1)
        held_until[tk] = q["dates"][j]
        out.append({"ticker": tk, "filed": filed, "entry": q["dates"][i], "exit": q["dates"][j], "i": i, "j": j, "cap": cap,
                    "ret": q["closes"][j] / q["closes"][i] - 1})
    return out


def tech_ok(xs):
    """Point and Figure buy signal and close above the 200 day line, from the closes up to the filing day."""
    import ta  # noqa: E402
    if len(xs) < 200:
        return False
    t = ta.technicals(xs)
    return bool(t and t["above_200"] and (t["pnf"] or {}).get("signal") == "buy")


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
        q = signals.quote(tk.replace(".", "-"), rng="2y")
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
        cap = f["shares"] * px if f and f.get("shares") else nasdaq_cap(tk)
        if cap is None or not 1e8 <= cap < 2e9 or px < 2:
            continue
        ceo = any(re.search(r"\b(CEO|CFO|Chief Executive|Chief Financial)\b", r.get("role") or "", re.I) for r in rs)
        people = len({r["owner"] for r in rs})
        k = idx_on(q, first)  # close of the filing day against the close a month earlier
        mom = q["closes"][k] / q["closes"][k - 21] - 1 if k is not None and k >= 21 else None
        out.append({"ticker": tk, "name": rs[0]["issuer"], "filed": first, "entry": entry, "entry_price": px_in, "price": px,
                    "ret": round(px / px_in - 1, 4) if px_in else None, "days_left": HOLD - held, "cap": round(cap), "value": round(sum(r["value"] for r in rs)),
                    "people": people, "ceo": ceo, "strict": ceo or people >= 2, "mom": round(mom, 4) if mom is not None else None, "momentum": bool(mom is not None and mom > 0.10), "big": bool(mom is not None and mom > 0.10 and sum(r["value"] for r in rs) / cap >= BIG), "technical": tech_ok(q["closes"][max(0, k - 399):k + 1]) if k is not None else False, "roles": ", ".join(sorted({r["role"] for r in rs if r.get("role")}))[:80]})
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
    res["grades"] = grade_buys(res["live"])
    (DATA / "paper_model.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


def nasdaq_cap(tk):
    """Market value from Nasdaq for companies missing in the SEC frames cache (often several share
    classes, which the frames do not add up). One slow request per company."""
    from calendar_week import S
    try:
        r = S.get(f"https://api.nasdaq.com/api/quote/{tk.replace('.', '/')}/summary", params={"assetclass": "stocks"}, timeout=20)
        v = (((r.json().get("data") or {}).get("summaryData") or {}).get("MarketCap") or {}).get("value", "")
        time.sleep(1.5)
        return float(v.replace(",", "")) if v.replace(",", "").replace(".", "").isdigit() else None
    except Exception:  # noqa: BLE001
        return None


SIZE_EV = [(3e8, "Unter 300 Mio. $ Börsenwert"), (2e9, "300 Mio. bis 2 Mrd. $"), (1e10, "2 bis 10 Mrd. $"), (float("inf"), "Über 10 Mrd. $")]
HIGH_EV = [(-0.5, "Über 50 % unter dem Jahreshoch"), (-0.3, "30 bis 50 % unter dem Jahreshoch"), (-0.1, "10 bis 30 % unter dem Jahreshoch"), (1, "Bis 10 % unter dem Jahreshoch")]


def grade_buys(live_list):
    """Grades the buy candidates of data/signals.json with the rules of the paper model. No new price
    requests: price from signals.json, shares from the fundamentals cache, 52 week high from the price
    cache where it exists. Expected values are the event study of newer_test.json (3 months after the
    filing, against the S&P 500)."""
    sig = json.loads((DATA / "signals.json").read_text())
    ins = json.loads((DATA / "insiders.json").read_text())["trades"]
    ev = {}
    nt = DATA / "newer_test.json"
    if nt.exists():
        ev = {g["name"]: g.get("fast_3 Monate") for g in json.loads(nt.read_text())["insider"]}
    fund = fundamentals.load() if fundamentals.OUT.exists() else {}
    live_by = {x["ticker"]: x for x in live_list}
    today = dt.date.today()
    cut = (today - dt.timedelta(days=95)).isoformat()
    out = {}
    for b in sig.get("buys", []):
        tk, px = b["ticker"], b.get("price")
        rs = [t for t in ins if t.get("ticker") == tk and t.get("type", "Kauf") == "Kauf" and not t.get("planned")]
        big = [t for t in rs if t["value"] >= 1e5 and t["filed"] >= cut]
        f = fundamentals.at(fund.get(tk), today.isoformat())
        cap = f["shares"] * px if f and f.get("shares") and px else (nasdaq_cap(tk) if big else None)
        if tk in live_by:
            cap = live_by[tk]["cap"]
        high = None
        pc = PRICES / f"{tk}.json"
        if pc.exists():
            q = json.loads(pc.read_text())
            if q["dates"] and q["dates"][-1] >= (today - dt.timedelta(days=10)).isoformat() and px:
                high = px / max(q["closes"][-252:] + [px]) - 1
        g = {"cap": round(cap) if cap else None, "high": round(high, 3) if high is not None else None,
             "value": round(sum(t["value"] for t in big)), "people": len({t["owner"] for t in big})}
        if big and cap and 1e8 <= cap < 2e9 and px and px >= 2:
            ceo = any(re.search(r"\b(CEO|CFO|Chief Executive|Chief Financial)\b", t.get("role") or "", re.I) for t in big)
            strict = ceo or g["people"] >= 2
            g.update(fit=True, strict=strict)
            g["grade"] = "Paper Signal streng" if strict else "Paper Signal"
            g["momentum"] = False
            if tk in live_by:
                g.update(days_left=live_by[tk]["days_left"], ret=live_by[tk]["ret"], mom=live_by[tk].get("mom"), momentum=live_by[tk].get("momentum", False), technical=live_by[tk].get("technical", False), big=live_by[tk].get("big", False))
                if g["momentum"]:
                    g["grade"] = "Paper Signal mit Momentum"
            g["why"] = ("Insiderkäufe über " + (f"{g['value'] / 1e6:.1f}".replace(".", ",") + " Mio. $" if g["value"] >= 1e6 else f"{round(g['value'] / 1e3)} Tsd. $") + " in den letzten 3 Monaten bei einem Börsenwert im Bereich, in dem die Studien und der Test den Effekt finden"
                        + (". Dazu kauft ein CEO oder CFO oder mehrere Insider gleichzeitig." if strict else ".")
                        + (f" Außerdem stieg der Kurs im Monat vor der Meldung um {g['mom'] * 100:.0f} %. Käufe nach einem solchen Anstieg liefen im Test deutlich besser.".replace(".0f", "") if g["momentum"] else "")
                        + (" Der Kaufbetrag erreicht zudem mindestens 0,14 % des Börsenwerts, solche großen Käufe liefen in der Momentum Variante im Test besser." if g.get("big") else "")
                        + (" Am Meldetag lag der Kurs über der 200 Tage Linie mit einem Point and Figure Kaufsignal, auch das lief im Test besser." if g.get("technical") else ""))
        else:
            g.update(fit=False, strict=False)
            if not rs:
                g["grade"], g["why"] = "Kein Insiderkauf", "Das Signal stammt nicht aus Insiderkäufen, für diese Quelle gibt es in den Studien keinen belastbaren Effekt."
            elif not big:
                g["grade"], g["why"] = "Insiderkauf zu klein oder zu alt", "Es gibt keinen eigenen Kauf eines Insiders ab 100 Tsd. $ in den letzten 3 Monaten. Kleine Käufe tragen in den Studien kaum Information."
            elif cap is None:
                g["grade"], g["why"] = "Börsenwert unbekannt", "Für diese Firma fehlt die Aktienzahl in den SEC Daten, deshalb lässt sich die Regel nicht prüfen."
            elif cap >= 2e9:
                g["grade"], g["why"] = "Zu groß", "Der Börsenwert liegt über 2 Mrd. $. Dort brachten Insiderkäufe im Test im Mittel nichts mehr, wie auch Lakonishok und Lee 2001 zeigen."
            else:
                g["grade"], g["why"] = "Zu klein", "Der Börsenwert liegt unter 100 Mio. $ oder der Kurs unter 2 $. Solche Werte sind kaum handelbar und wurden aus dem Modell ausgeschlossen."
        if cap:
            name = next(n for lim, n in SIZE_EV if cap < lim)
            g["size_group"], g["size_ev"] = name, ev.get(name)
        if high is not None:
            name = next(n for lim, n in HIGH_EV if high < lim)
            g["high_group"], g["high_ev"] = name, ev.get(name)
        out[tk] = g
    print(f"grades: {sum(g['fit'] for g in out.values())} of {len(out)} candidates fit the paper model", file=sys.stderr)
    return out


def refresh_live():
    p = DATA / "paper_model.json"
    if not p.exists():
        return
    res = json.loads(p.read_text())
    res["live"] = live()
    res["grades"] = grade_buys(res["live"])
    res["live_updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    if "--grade" in sys.argv:  # only the grades, from the stored live list, without price requests
        p = DATA / "paper_model.json"
        res = json.loads(p.read_text())
        res["grades"] = grade_buys(res.get("live", []))
        p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        refresh_live() if "--live" in sys.argv else main()
