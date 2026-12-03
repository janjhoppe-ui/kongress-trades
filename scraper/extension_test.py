#!/usr/bin/env python3
"""Extending the paper model with findings of further studies. All rules were written down BEFORE
the first run and are not changed afterwards.

Universe: the events of the paper model (scraper/paper_model.py, variant A), i.e. insider purchases of
at least 100k $ in companies with 100 Mio. to 2 Bn. $ market value, opportunistic insiders, entry at
the close after the filing. Return over 3 months (63 trading days) against the Russell 2000 (IWM) over
exactly the same days. For each hypothesis the group is compared with the rest of the universe, the
difference gets a t value (Welch), and it is checked separately in two halves (2015 to 2020 and
2021 to 2026). A filter only counts as confirmed if the difference has the expected sign in both
halves and t of at least 2 over the whole span.

Hypotheses (source, expected direction)
  H1  Zhao 2026, arXiv 2602.06198: purchases after a rise of more than 10 % in the month before do better
  H2  Zhao 2026 and Hong & Li (JFQA): first purchase of this insider in this company for 24 months does better
  H3  Hill, Korczak & Wang: purchases in loss making companies (net income < 0) do better
  H4  Novy-Marx 2013 with insider purchases: high gross profitability (top third of gross profit / assets) does better
  H5  value: high book to market (top third of equity / market value) does better
  H6  Armstrong, Blackburne & Quinn 2021: costly purchases, value of at least 0.1 % of the market value, do better
  H7  Ravina & Sapienza 2010: purchases only by directors do as well as by officers (no difference expected)
  H8  MDPI 2026 (J. Risk Financial Manag. 19/5/306): banks do better, technology does worse
  H9  Gilstrap, Petkevich & Wang 2019: insiders of at least 3 other companies of the same industry (SIC 2 digits)
      bought in the 30 days before, the stock does better
  H10 Lakonishok & Lee 2001, Cohen u. a. 2012: returns keep rising beyond 3 months, compared at 1, 3, 6 and 12 months
  H11 Seyhun 1992, Lakonishok & Lee 2001: when unusually many companies have insider purchases in a month (top quarter
      of the months, measured against the 12 months before), the Russell 2000 does better over the next 3 and 12 months
  H12 filing delay: purchases reported more than 2 business days late do worse (less urgency)
Output: data/extension_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fundamentals  # noqa: E402
import paper_model as pm  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
HALF = "2021-01-01"


def bdays(a, b):
    d0, d1 = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    n, d = 0, d0
    while d < d1:
        d += dt.timedelta(days=1)
        n += d.weekday() < 5
    return n


def welch(a, b):
    if len(a) < 10 or len(b) < 10:
        return None
    va, vb = st.variance(a) / len(a), st.variance(b) / len(b)
    return round((st.mean(a) - st.mean(b)) / math.sqrt(va + vb), 2) if va + vb > 0 else None


def tercile_flags(evs, key):
    vals = sorted(e[key] for e in evs if e.get(key) is not None)
    if len(vals) < 30:
        return None, None
    return vals[len(vals) // 3], vals[2 * len(vals) // 3]


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    fund = fundamentals.load()
    sic = {k: v.get("sic") for k, v in json.loads((DATA / "cache" / "sic.json").read_text()).items()}
    iwm = pm.q_of("IWM")
    # history per owner and company, and purchases per industry, from all rows (also before START)
    by_owner = defaultdict(list)
    by_ind = defaultdict(list)
    for r in rows:
        by_owner[(r["ticker"], r["owner"])].append(r["filed"])
        s2 = (sic.get(r["ticker"]) or "")[:2]
        if s2:
            by_ind[s2].append((r["filed"], r["ticker"]))
    rows_s = [r for r in rows if r["filed"] >= pm.START]
    evs = pm.events("A", fund, rows_s)
    grp = defaultdict(list)
    for r in rows_s:
        grp[(r["ticker"], r["filed"])].append(r)
    out_ev = []
    for e in evs:
        q = pm.q_of(e["ticker"])
        i, c = e["i"], q["closes"]
        rs = grp[(e["ticker"], e["filed"])]
        x = {"ticker": e["ticker"], "filed": e["filed"], "cap": e["cap"]}
        for name, k in (("1", 21), ("3", 63), ("6", 126), ("12", 252)):
            if i + k < len(c):
                a, b = idx_on(iwm, q["dates"][i]), idx_on(iwm, q["dates"][i + k])
                x["r" + name] = c[i + k] / c[i] - 1 - (iwm["closes"][b] / iwm["closes"][a] - 1)
        if "r3" not in x:
            continue
        x["mom1"] = c[i - 1] / c[i - 22] - 1 if i >= 22 else None  # month before the filing, known at entry
        f = fundamentals.at(fund.get(e["ticker"]), e["filed"])
        x["loss"] = None if not f or f.get("ni") is None else f["ni"] < 0
        x["gpa"] = f["gp"] / f["assets"] if f and f.get("gp") is not None and f.get("assets") else None
        x["bm"] = f["eq"] / e["cap"] if f and f.get("eq") is not None else None
        val = sum(r["value"] for r in rs)
        x["rel"] = val / e["cap"]
        x["first"] = all(not any(dt.date.fromisoformat(r["filed"]) - dt.timedelta(days=730) <= dt.date.fromisoformat(p) < dt.date.fromisoformat(r["filed"])
                                 for p in by_owner[(r["ticker"], r["owner"])]) for r in rs)
        roles = " ".join(r.get("role") or "" for r in rs)
        x["dir_only"] = "Direktor" in roles and not any(k in roles for k in ("Chief", "CEO", "CFO", "President", "Officer", "COO", "Manager", "VP", "Vice"))
        s = sic.get(e["ticker"]) or ""
        x["bank"] = s[:3] in ("602", "603", "609", "671") or s[:2] == "60"
        x["tech"] = s[:3] in ("357", "367", "737", "366", "481", "482", "489")
        if s[:2]:
            lo = (dt.date.fromisoformat(e["filed"]) - dt.timedelta(days=30)).isoformat()
            x["ind_n"] = len({t for d, t in by_ind[s[:2]] if lo <= d < e["filed"] and t != e["ticker"]})
        else:
            x["ind_n"] = None
        x["late"] = max(bdays(r["date"], r["filed"]) for r in rs) > 2
        out_ev.append(x)
    print(f"{len(out_ev)} events", file=sys.stderr)
    g_lo, g_hi = tercile_flags(out_ev, "gpa")
    b_lo, b_hi = tercile_flags(out_ev, "bm")
    H = [
        ("H1", "Zhao 2026", "Kurs stieg im Monat davor um mehr als 10 %", "+", lambda x: x["mom1"] is not None and x["mom1"] > .1, lambda x: x["mom1"] is not None and x["mom1"] <= .1),
        ("H1b", "Kurzfristige Umkehr", "Kurs fiel im Monat davor um mehr als 10 %", "+", lambda x: x["mom1"] is not None and x["mom1"] < -.1, lambda x: x["mom1"] is not None and x["mom1"] >= -.1),
        ("H2", "Zhao 2026, Hong und Li", "Erster Kauf dieses Insiders seit 2 Jahren", "+", lambda x: x["first"], lambda x: not x["first"]),
        ("H3", "Hill, Korczak und Wang", "Firma schreibt Verluste", "+", lambda x: x["loss"] is True, lambda x: x["loss"] is False),
        ("H4", "Novy-Marx 2013", "Hohe Bruttoprofitabilität (oberes Drittel)", "+", lambda x: x["gpa"] is not None and x["gpa"] >= g_hi, lambda x: x["gpa"] is not None and x["gpa"] < g_hi),
        ("H5", "Fama und French, Value", "Hohes Buchwert zu Börsenwert Verhältnis (oberes Drittel)", "+", lambda x: x["bm"] is not None and x["bm"] >= b_hi, lambda x: x["bm"] is not None and x["bm"] < b_hi),
        ("H6", "Armstrong, Blackburne und Quinn 2021", "Kauf von mindestens 0,1 % des Börsenwerts", "+", lambda x: x["rel"] >= .001, lambda x: x["rel"] < .001),
        ("H7", "Ravina und Sapienza 2010", "Nur Direktoren kaufen, kein Manager", "0", lambda x: x["dir_only"], lambda x: not x["dir_only"]),
        ("H8", "MDPI 2026", "Banken", "+", lambda x: x["bank"], lambda x: not x["bank"]),
        ("H8b", "MDPI 2026", "Technologie", "-", lambda x: x["tech"], lambda x: not x["tech"]),
        ("H9", "Gilstrap, Petkevich und Wang 2019", "Insider von mindestens 3 Firmen derselben Branche kauften in den 30 Tagen davor", "+",
         lambda x: x["ind_n"] is not None and x["ind_n"] >= 3, lambda x: x["ind_n"] is not None and x["ind_n"] < 3),
        ("H12", "Meldeverzug", "Mehr als 2 Geschäftstage zu spät gemeldet", "-", lambda x: x["late"], lambda x: not x["late"]),
    ]
    res = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "events": len(out_ev), "first": min(x["filed"] for x in out_ev),
           "terciles": {"gpa": g_hi, "bm": b_hi}, "hypotheses": [], "horizons": [], "timing": None}
    for key, src, name, exp, test, other in H:
        h = {"key": key, "source": src, "name": name, "expect": exp}
        for part, lo, hi in (("all", "", "9999"), ("first_half", "", HALF), ("second_half", HALF, "9999")):
            a = [x["r3"] for x in out_ev if lo <= x["filed"] < hi and test(x)]
            b = [x["r3"] for x in out_ev if lo <= x["filed"] < hi and other(x)]
            h[part] = {"n": len(a), "n_rest": len(b), "avg": round(st.mean(a), 4) if a else None, "median": round(st.median(a), 4) if a else None,
                       "rest": round(st.mean(b), 4) if b else None, "diff": round(st.mean(a) - st.mean(b), 4) if a and b else None, "t": welch(a, b)}
        d = [h[p]["diff"] for p in ("first_half", "second_half")]
        sign = 1 if exp == "+" else -1 if exp == "-" else 0
        h["confirmed"] = bool(sign and all(v is not None and v * sign > 0 for v in d) and (h["all"]["t"] or 0) * sign >= 2)
        h["contradicted"] = bool(sign and (h["all"]["t"] or 0) * sign <= -2)
        res["hypotheses"].append(h)
        a = h["all"]
        print(f"{key:4} {name[:58]:58} n {a['n']:5} Ø {a['avg'] if a['avg'] is not None else 0:+.4f} Rest {a['rest'] if a['rest'] is not None else 0:+.4f} Diff {a['diff'] if a['diff'] is not None else 0:+.4f} t {a['t']} | "
              f"H1 {h['first_half']['diff']} H2 {h['second_half']['diff']} | {'BESTÄTIGT' if h['confirmed'] else 'widerlegt' if h['contradicted'] else '-'}", file=sys.stderr)
    # H10 horizons
    for k in ("1", "3", "6", "12"):
        v = [x["r" + k] for x in out_ev if "r" + k in x]
        se = st.stdev(v) / len(v) ** .5
        res["horizons"].append({"months": int(k), "n": len(v), "avg": round(st.mean(v), 4), "median": round(st.median(v), 4), "t": round(st.mean(v) / se, 2),
                                "per_month": round(st.mean(v) / int(k), 4), "beat": round(sum(x > 0 for x in v) / len(v), 3)})
        print("H10", res["horizons"][-1], file=sys.stderr)
    # H11 aggregate timing: companies with purchases per month, all sizes
    per_m = defaultdict(set)
    for r in rows:
        per_m[r["filed"][:7]].add(r["ticker"])
    months = sorted(m for m in per_m if m >= "2013-01")
    sig = []
    for k, m in enumerate(months):
        if k < 12 or m < pm.START[:7]:
            continue
        base = st.mean(len(per_m[months[j]]) for j in range(k - 12, k))
        ratio = len(per_m[m]) / base
        nxt = (dt.date.fromisoformat(m + "-01").replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        i0 = idx_on(iwm, nxt.isoformat())
        fw = {}
        for h, n in (("3", 63), ("12", 252)):
            if i0 is not None and i0 + n < len(iwm["closes"]) and i0 > 0:
                fw[h] = iwm["closes"][i0 - 1 + n] / iwm["closes"][i0 - 1] - 1
        sig.append({"month": m, "firms": len(per_m[m]), "ratio": round(ratio, 3), **{"f" + h: round(v, 4) for h, v in fw.items()}})
    q75 = sorted(s["ratio"] for s in sig)[3 * len(sig) // 4]
    tim = {"q75": q75, "months": sig, "groups": {}}
    for lbl, t in (("hoch", lambda s: s["ratio"] >= q75), ("übrige", lambda s: s["ratio"] < q75)):
        for h in ("3", "12"):
            v = [s["f" + h] for s in sig if t(s) and "f" + h in s]
            tim["groups"][f"{lbl}|{h}"] = {"n": len(v), "avg": round(st.mean(v), 4), "median": round(st.median(v), 4)}
    res["timing"] = tim
    print("H11", q75, tim["groups"], [s["month"] for s in sig if s["ratio"] >= q75][:40], file=sys.stderr)
    (DATA / "extension_test.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
