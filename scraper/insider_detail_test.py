#!/usr/bin/env python3
"""Details of the insider purchase itself, checked on the purchases of the paper model.

All rules were written down before the first run, the method is the one of literature_test.py
(3 months against the Russell 2000, confirmed with the expected sign in both halves and t >= 2,
robust with t >= 3, contradicted with t >= 2 in the other direction).

  P1  Ali & Hirshleifer 2017: a buyer of the filing has earlier purchases whose 3 months are over,
      and they beat the Russell 2000 on average                                            +
  S1  Chung, Sul & Wang: purchase value over market value in the top third                 +
  S2  conviction: the purchase raises the holdings of the buyer by the top third of all     +
  R1  Blitz, Huij & Martens 2011: in the month before the filing more than 10 % better
      than the Russell 2000 (residual instead of raw momentum)                             +
  V1  Ben-David, Birru & Rossi: idiosyncratic volatility of the 60 days before the filing
      (daily return minus the Russell 2000) in the top third                               +
  H1  Akbas, Jiang & Koch 2020: the buyer sold shares of the same firm in the 2 years before
      (short horizon); the summaries of the paper disagree on the sign, so two sided        ?
  X1  days to cover of at least 10 at the last FINRA report before the filing (from 2018)  -
  X2  Laksanabunsong & Wu 2016: short position up by at least 50 % against the report about
      one month earlier (from 2018)                                                        -
Portfolios: each rule as an extra filter on the paper model and on the momentum variant, and the
momentum variant with residual instead of raw momentum.
Output: data/insider_detail_test.json, FINRA cache in data/cache/finra_si.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extension_test as ext  # noqa: E402
import fundamentals  # noqa: E402
import literature_test as lt  # noqa: E402
import paper_model as pm  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
SI_CACHE = DATA / "cache" / "finra_si.json"
FINRA = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
log = lt.log


def owners(r):
    return {o.strip() for o in (r.get("owner") or "").split("·") if o.strip()}


def excess3(tk, filed, iwm):
    q = pm.q_of(tk)
    if not q:
        return None
    i = idx_on(q, filed)
    if i is None or i < 1:
        return None
    if q["dates"][i] == filed:
        i += 1
    if i + 63 >= len(q["closes"]):
        return None
    a, b = idx_on(iwm, q["dates"][i]), idx_on(iwm, q["dates"][i + 63])
    if not a or not b:
        return None
    return q["closes"][i + 63] / q["closes"][i] - 1 - (iwm["closes"][b] / iwm["closes"][a] - 1), q["dates"][i + 63]


def si_dates():
    """Candidate settlement days: the 15th and the last day of each month, moved back to a weekday."""
    out, d = [], dt.date(2018, 1, 1)
    while d < dt.date.today() - dt.timedelta(days=10):
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        for x in (d.replace(day=15), nxt - dt.timedelta(days=1)):
            out.append(x)
        d = nxt
    return out


def finra_si(tickers):
    cache = json.loads(SI_CACHE.read_text()) if SI_CACHE.exists() else {}
    tickers = sorted(tickers)
    for base in si_dates():
        key = base.isoformat()
        if key in cache:
            continue
        got = None
        for back in range(0, 5):
            d = base - dt.timedelta(days=back)
            if d.weekday() >= 5:
                continue
            rows = []
            for k in range(0, len(tickers), 900):
                body = {"limit": 5000, "fields": ["symbolCode", "currentShortPositionQuantity", "daysToCoverQuantity"],
                        "compareFilters": [{"compareType": "EQUAL", "fieldName": "settlementDate", "fieldValue": d.isoformat()}],
                        "domainFilters": [{"fieldName": "symbolCode", "values": tickers[k:k + 900]}]}
                for _ in range(3):
                    try:
                        r = requests.post(FINRA, json=body, headers={"Accept": "application/json"}, timeout=60)
                        if r.status_code == 200:
                            rows += r.json() if r.text.strip() else []
                            break
                    except (requests.RequestException, ValueError):
                        pass
                    time.sleep(3)
                time.sleep(0.4)
            if rows:
                got = {"date": d.isoformat(), "si": {x["symbolCode"]: [x.get("currentShortPositionQuantity"), x.get("daysToCoverQuantity")] for x in rows}}
                break
        cache[key] = got
        log("FINRA", key, got and got["date"], got and len(got["si"]))
        SI_CACHE.write_text(json.dumps(cache, separators=(",", ":")))
    return sorted((v for v in cache.values() if v), key=lambda v: v["date"])


def si_before(reports, tk, day, back=0):
    """Report number `back` before the last one published before `day` (FINRA publishes about 8 days later)."""
    cut = (dt.date.fromisoformat(day) - dt.timedelta(days=9)).isoformat()
    xs = [r for r in reports if r["date"] <= cut]
    if len(xs) <= back:
        return None
    return xs[-1 - back]["si"].get(tk)


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    sales = json.loads((DATA / "cache" / "insider_sales.json").read_text())
    fund = fundamentals.load()
    iwm = pm.q_of("IWM")
    days = [x for x in pm.q_of("SPY")["dates"] if x >= pm.START]
    by_ev = defaultdict(list)
    for r in rows:
        by_ev[(r["ticker"], r["filed"])].append(r)
    # track record of every buyer: earlier purchases with the 3 months over
    hist = defaultdict(list)
    for (tk, filed), rs in by_ev.items():
        e = excess3(tk, filed, iwm)
        if not e:
            continue
        for o in set().union(*(owners(r) for r in rs)):
            hist[o].append((e[1], e[0]))
    sold = defaultdict(list)
    for s in sales:
        for o in owners(s):
            sold[(o, s["ticker"])].append(s["filed"])
    evs_by = {var: [e for e in pm.events(var, fund, rows) if e["filed"] >= pm.START] for var in ("A", "D")}
    tickers = {e["ticker"] for e in evs_by["A"]}
    reports = finra_si(tickers)
    log("FINRA reports", len(reports))

    def feat(e):
        q = pm.q_of(e["ticker"])
        i = e["i"]
        rs = by_ev[(e["ticker"], e["filed"])]
        own = set().union(*(owners(r) for r in rs))
        prior = [x for o in own for d, x in hist.get(o, []) if d < e["filed"]]
        val = sum(r.get("value") or 0 for r in rs)
        incs = [r["shares"] / (r["owned_after"] - r["shares"]) if (r.get("owned_after") or 0) > (r.get("shares") or 0) > 0 else 10.0 for r in rs if r.get("shares")]
        a = idx_on(iwm, q["dates"][i - 1])
        r1 = q["closes"][i - 1] / q["closes"][i - 22] - 1 if i >= 22 else None
        m1 = iwm["closes"][a] / iwm["closes"][a - 21] - 1 if a and a >= 21 else None
        dr = []
        if a and i >= 61 and a >= 61:
            for k in range(1, 61):
                dr.append(q["closes"][i - k] / q["closes"][i - k - 1] - 1 - (iwm["closes"][a - k + 1] / iwm["closes"][a - k] - 1))
        horizon = any(e["filed"] > d >= (dt.date.fromisoformat(e["filed"]) - dt.timedelta(days=730)).isoformat() for o in own for d in sold.get((o, e["ticker"]), []))
        s0, s1 = si_before(reports, e["ticker"], e["filed"]), si_before(reports, e["ticker"], e["filed"], 2)
        return {"prior_n": len(prior), "prior": st.mean(prior) if prior else None, "size": val / e["cap"] if e["cap"] else None,
                "inc": max(incs) if incs else None, "res": r1 - m1 if r1 is not None and m1 is not None else None,
                "ivol": st.pstdev(dr) if len(dr) >= 40 else None, "short_h": horizon,
                "dtc": s0[1] if s0 and s0[1] is not None else None, "si_old": reports and e["filed"] >= "2018-02-15",
                "spike": (s0[0] / s1[0] - 1) if s0 and s1 and s0[0] and s1[0] else None}

    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "finra_reports": len(reports), "variants": {}}
    feats_all = {}
    for e in evs_by["A"]:
        feats_all[(e["ticker"], e["filed"])] = feat(e)
    third = {}
    for k in ("size", "inc", "ivol"):
        vals = sorted(f[k] for f in feats_all.values() if f[k] is not None)
        third[k] = vals[int(len(vals) * 2 / 3)]
    log("cut offs", third)
    out["size_cut"] = third["size"]
    H = [
        ("P1", "Ali und Hirshleifer 2017", "Käufer mit Erfolgsbilanz bei früheren Käufen", "+", lambda f: f["prior_n"] > 0 and f["prior"] > 0),
        ("S1", "Chung, Sul und Wang", "Kaufbetrag im Verhältnis zum Börsenwert im oberen Drittel", "+", lambda f: f["size"] is not None and f["size"] >= third["size"]),
        ("S2", "Überzeugung des Käufers", "Bestand des Käufers stark erhöht, oberes Drittel", "+", lambda f: f["inc"] is not None and f["inc"] >= third["inc"]),
        ("R1", "Blitz, Huij und Martens 2011", "Im Monat davor über 10 % besser als der Russell 2000", "+", lambda f: f["res"] is not None and f["res"] > .10),
        ("V1", "Ben-David, Birru und Rossi", "Eigene Schwankung im oberen Drittel", "+", lambda f: f["ivol"] is not None and f["ivol"] >= third["ivol"]),
        ("H1", "Akbas, Jiang und Koch 2020", "Käufer hat in den 2 Jahren davor verkauft", "?", lambda f: f["short_h"]),
        ("X1", "Leerverkäufe laut FINRA", "Leerverkäufe von mindestens 10 Tagesumsätzen", "-", lambda f: f["dtc"] is not None and f["dtc"] >= 10),
        ("X2", "Laksanabunsong und Wu 2016", "Leerverkäufe binnen eines Monats um 50 % gestiegen", "-", lambda f: f["spike"] is not None and f["spike"] >= .5),
    ]
    for var, evs in evs_by.items():
        obs = []
        for e in evs:
            x = excess3(e["ticker"], e["filed"], iwm)
            if not x:
                continue
            f = dict(feats_all.get((e["ticker"], e["filed"])) or feat(e), filed=e["filed"], r3=x[0])
            obs.append(f)
        res = {"events": len(obs), "rules": [], "portfolios": []}
        for key, src, name, exp, test in H:
            sub = [o for o in obs if o["filed"] >= "2018-02-15"] if key.startswith("X") else obs
            h = {"key": key, "source": src, "name": name, "expect": exp, **lt.rule_stats(sub, test, exp if exp != "?" else "+")}
            if exp == "?":  # two sided
                neg = lt.rule_stats(sub, test, "-")
                h["confirmed"], h["robust"], h["contradicted"] = h["confirmed"] or neg["confirmed"], h["robust"] or neg["robust"], False
            res["rules"].append(h)
            a = h["all"]
            log(f"{var} {key} {name[:50]:50} n {a['n']:5} diff {a['diff']} t {a['t']} H1 {h['first_half']['diff']} H2 {h['second_half']['diff']} "
                f"{'ROBUST' if h['robust'] else 'BESTÄTIGT' if h['confirmed'] else 'WIDERLEGT' if h['contradicted'] else '-'}")
        ports = [("P0", "Ohne Zusatzregel", evs)]
        for key, _, name, exp, test in H:
            if exp == "+":
                ports.append((key, name, [e for e in evs if test(feats_all.get((e["ticker"], e["filed"])) or feat(e))]))
        for key, name, sel in ports:
            daily = [(d, r) for d, r, _ in pm.portfolio(sel, days)]
            p = {"key": key, "name": name, "trades": len(sel), **lt.both(daily)}
            res["portfolios"].append(p)
            log(f"{var} {key:3} {name[:46]:46} {len(sel):5} {p['all']}  5J {p['five']}")
        out["variants"][var] = res
    # momentum variant with residual momentum, from the paper model purchases
    resid = [e for e in evs_by["A"] if (feats_all[(e["ticker"], e["filed"])]["res"] or 0) > .10]
    daily = [(d, r) for d, r, _ in pm.portfolio(resid, days)]
    out["residual_momentum"] = {"trades": len(resid), **lt.both(daily)}
    log("D residual", out["residual_momentum"])
    (DATA / "insider_detail_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
