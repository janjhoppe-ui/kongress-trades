#!/usr/bin/env python3
"""Findings of the trading literature since 2010, checked on the purchases of the paper model.

All rules were written down before the first run. Prices only up to the filing day, the purchase at
the next close, held 3 months, return against the Russell 2000 over the same days (as in tech_test.py).
A rule is confirmed if the difference to the rest has the expected sign in both halves (2015 to 2020,
2021 to 2026) and t of at least 2 overall, robust if t is at least 3 (Harvey, Liu & Zhu 2016),
contradicted if t is at least 2 in the other direction.

1 Quality (Novy-Marx 2013, Asness, Frazzini & Pedersen 2019), fundamentals as known on the filing day
  Q1  net income of the last fiscal year above 0                                      +
  Q2  gross profit over total assets in the top third of the purchases               +
  Q3  equity at least half of total assets                                            +
  Q4  negative equity                                                                 -
  Q5  junk: a loss and equity below 30 % of total assets                              -
  portfolio: paper model and momentum variant only with Q1
2 Momentum crashes (Barroso & Santa-Clara 2015, Daniel & Moskowitz 2016), on the daily portfolio
  C1  exposure = min(1, target / volatility of the last 126 days of the portfolio itself), target =
      median of that volatility on all earlier days (at least one year), the rest stays in cash
  C2  exposure halved while the Russell 2000 is below its level of 24 months ago (bear market state)
  every change of exposure costs 0.25 % of the traded part
3 Market trend (Neely, Rapach, Tu & Zhou 2014, Hurst, Ooi & Pedersen 2017)
  M1  Russell 2000 above its 210 day average on the day before the purchase           +
  portfolio: paper model and momentum variant only while M1 holds
4 Bitcoin trend (Moskowitz, Ooi & Pedersen 2012, Liu, Tsyvinski & Wu 2022), Coin Metrics prices
  B1  hold Bitcoin while the return of the last 365 days is positive, otherwise cash
  B2  hold Bitcoin while the price is above its 200 day average, otherwise cash
  the signal of a day acts from the next day, every switch costs 0.25 %
Output: data/literature_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extension_test as ext  # noqa: E402
import fundamentals  # noqa: E402
import paper_model as pm  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
HALF = "2021-01-01"
FIVE = "2021-12-01"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def curve(daily, lo="", per_year=252):
    xs = [r for d, r in daily if d >= lo]
    if len(xs) < 60:
        return None
    v, peak, mdd = 1.0, 1.0, 0.0
    for r in xs:
        v *= 1 + r
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    sd = st.stdev(xs)
    return {"cagr": round(v ** (per_year / len(xs)) - 1, 4), "max_dd": round(mdd, 4),
            "sharpe": round(st.mean(xs) / sd * math.sqrt(per_year), 2) if sd else None, "vol": round(sd * math.sqrt(per_year), 4)}


def both(daily, per_year=252, five=FIVE):
    return {"all": curve(daily, "", per_year), "five": curve(daily, five, per_year)}


def rule_stats(obs, test, exp):
    h = {}
    for part, lo, hi in (("all", "", "9999"), ("first_half", "", HALF), ("second_half", HALF, "9999"), ("five", FIVE, "9999")):
        a = [x["r3"] for x in obs if lo <= x["filed"] < hi and test(x)]
        b = [x["r3"] for x in obs if lo <= x["filed"] < hi and not test(x)]
        h[part] = {"n": len(a), "avg": round(st.mean(a), 4) if a else None, "rest": round(st.mean(b), 4) if b else None,
                   "diff": round(st.mean(a) - st.mean(b), 4) if a and b else None, "t": ext.welch(a, b)}
    sign = 1 if exp == "+" else -1
    d = [h[p]["diff"] for p in ("first_half", "second_half")]
    t = (h["all"]["t"] or 0) * sign
    h["confirmed"] = bool(all(v is not None and v * sign > 0 for v in d) and t >= 2)
    h["robust"] = bool(h["confirmed"] and t >= 3)
    h["contradicted"] = bool(t <= -2)
    return h


def scaled(daily, iwm, rule):
    """Daily portfolio with time varying exposure, decided from data before each day."""
    out, w_prev, hist = [], 1.0, []
    rvs = []
    for k, (d, r, _) in enumerate(daily):
        w = 1.0
        if rule == "C1":
            if len(hist) >= 126:
                rv = st.pstdev(hist[-126:]) * math.sqrt(252)
                if len(rvs) >= 252 and rv > 0:
                    w = min(1.0, st.median(rvs) / rv)
                rvs.append(rv)
        elif rule == "C2":
            i = idx_on(iwm, d)
            if i and i - 1 >= 504 and iwm["closes"][i - 1] < iwm["closes"][i - 1 - 504]:
                w = 0.5
        if hist or r:
            hist.append(r)
        out.append((d, w * r - abs(w - w_prev) * pm.COST))
        w_prev = w
    return out


def trend_ok(iwm, day):
    i = idx_on(iwm, day)
    if not i or i < 211:
        return False
    c = iwm["closes"]
    return c[i - 1] > sum(c[i - 211:i - 1]) / 210


def btc():
    import btc_indicators as bi
    rows = bi.coinmetrics()
    if len(rows) < 1000:
        return None
    rows = [r for r in rows if r[0] >= "2012-01-01"]
    d = [r[0] for r in rows]
    p = [r[1] for r in rows]
    COST = 0.0025

    def run(sig):
        out, pos = [], 0
        for k in range(1, len(p)):
            r = p[k] / p[k - 1] - 1
            new = sig(k - 1)  # signal at the close of the previous day
            c = COST if new != pos else 0
            pos = new
            out.append((d[k], (r if pos else 0) - c))
        return out

    def sma(k, n):
        return sum(p[k - n + 1:k + 1]) / n if k >= n - 1 else None

    hold = [(d[k], p[k] / p[k - 1] - 1) for k in range(1, len(p))]
    b1 = run(lambda k: int(k >= 365 and p[k] > p[k - 365]))
    b2 = run(lambda k: int(sma(k, 200) is not None and p[k] > sma(k, 200)))
    res = {}
    for key, daily in (("hold", hold), ("B1", b1), ("B2", b2)):
        res[key] = {"all": curve([x for x in daily if x[0] >= "2013-01-01"], "", 365), "since_2018": curve(daily, "2018-01-01", 365),
                    "since_2022": curve(daily, "2022-01-01", 365),
                    "in_market": round(sum(1 for x in daily if x[0] >= "2013-01-01" and x[1] != 0) / sum(1 for x in daily if x[0] >= "2013-01-01"), 3)}
    k = len(p) - 1
    m200 = sma(k, 200)
    res["now"] = {"date": d[k], "price": round(p[k]), "r365": round(p[k] / p[k - 365] - 1, 4), "sma200": round(m200),
                  "B1": p[k] > p[k - 365], "B2": p[k] > m200}
    return res


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= pm.START]
    fund = fundamentals.load()
    iwm = pm.q_of("IWM")
    days = [x for x in pm.q_of("SPY")["dates"] if x >= pm.START]
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "variants": {}}
    for var in ("A", "D"):
        evs = pm.events(var, fund, rows)
        obs = []
        for e in evs:
            q = pm.q_of(e["ticker"])
            i = e["i"]
            if i + 63 >= len(q["closes"]):
                continue
            f = fundamentals.at(fund.get(e["ticker"]), e["filed"]) or {}
            a, b = idx_on(iwm, q["dates"][i]), idx_on(iwm, q["dates"][i + 63])
            if not a or not b:
                continue
            x = {"filed": e["filed"], "r3": q["closes"][i + 63] / q["closes"][i] - 1 - (iwm["closes"][b] / iwm["closes"][a] - 1),
                 "ni": f.get("ni"), "gpa": f["gp"] / f["assets"] if f.get("gp") is not None and f.get("assets") else None,
                 "eqa": f["eq"] / f["assets"] if f.get("eq") is not None and f.get("assets") else None, "trend": trend_ok(iwm, q["dates"][i])}
            obs.append(x)
        gp = sorted(x["gpa"] for x in obs if x["gpa"] is not None)
        cut = gp[int(len(gp) * 2 / 3)] if gp else 1e9
        H = [
            ("Q1", "Asness, Frazzini und Pedersen 2019", "Gewinn im letzten Geschäftsjahr", "+", lambda x: x["ni"] is not None and x["ni"] > 0),
            ("Q2", "Novy-Marx 2013", "Bruttogewinn je Bilanzsumme im oberen Drittel", "+", lambda x: x["gpa"] is not None and x["gpa"] >= cut),
            ("Q3", "Asness, Frazzini und Pedersen 2019", "Eigenkapital mindestens die Hälfte der Bilanz", "+", lambda x: x["eqa"] is not None and x["eqa"] >= .5),
            ("Q4", "Asness, Frazzini und Pedersen 2019", "Negatives Eigenkapital", "-", lambda x: x["eqa"] is not None and x["eqa"] < 0),
            ("Q5", "Asness, Frazzini und Pedersen 2019", "Junk, also Verlust und Eigenkapital unter 30 %", "-", lambda x: x["ni"] is not None and x["ni"] < 0 and x["eqa"] is not None and x["eqa"] < .3),
            ("M1", "Neely und andere 2014, Hurst und andere 2017", "Russell 2000 über seinem 210 Tage Durchschnitt", "+", lambda x: x["trend"]),
        ]
        res = {"events": len(obs), "with_fund": sum(1 for x in obs if x["ni"] is not None), "rules": [], "portfolios": []}
        for key, src, name, exp, test in H:
            h = {"key": key, "source": src, "name": name, "expect": exp, **rule_stats(obs, test, exp)}
            res["rules"].append(h)
            a = h["all"]
            log(f"{var} {key} {name[:44]:44} n {a['n']:5} diff {a['diff']} t {a['t']} H1 {h['first_half']['diff']} H2 {h['second_half']['diff']} "
                f"{'ROBUST' if h['robust'] else 'BESTÄTIGT' if h['confirmed'] else 'WIDERLEGT' if h['contradicted'] else '-'}")
        base = pm.portfolio(evs, days)
        qual = pm.portfolio([e for e in evs if ((fundamentals.at(fund.get(e["ticker"]), e["filed"]) or {}).get("ni") or 0) > 0], days)
        trend = pm.portfolio([e for e in evs if trend_ok(iwm, e["entry"])], days)
        plain = [(d, r) for d, r, _ in base]
        for key, name, daily in (("P0", "Ohne Zusatzregel", plain), ("PQ", "Nur Firmen mit Gewinn", [(d, r) for d, r, _ in qual]),
                                 ("PC1", "Schwankung begrenzt", scaled(base, iwm, "C1")), ("PC2", "Halbe Position im Bärenmarkt", scaled(base, iwm, "C2")),
                                 ("PM", "Nur Käufe bei steigendem Markt", [(d, r) for d, r, _ in trend])):
            p = {"key": key, "name": name, **both(daily)}
            res["portfolios"].append(p)
            log(f"{var} {key:4} {name:30} {p['all']}  5J {p['five']}")
        out["variants"][var] = res
    out["btc"] = btc()
    log("BTC", json.dumps(out["btc"])[:600] if out["btc"] else None)
    (DATA / "literature_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
