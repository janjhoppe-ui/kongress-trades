#!/usr/bin/env python3
"""Research 2015 to today: can any version of the model beat the S&P 500 out of sample?

Method: walk-forward analysis. For every test year from 2018 on, the weights are chosen on the
three preceding years only and then applied unchanged to the test year. The concatenated test
years are the out-of-sample result. A configuration that only looks good in-sample is reported
as such and not used.

Data: SEC insider data sets since 2011 (Form 4 open market purchases of 100,000 $ or more),
13F filings of the observed investors since 2014, Yahoo Finance closing prices.
Additional factors:
  opportunistic insiders  purchases by insiders who did NOT buy in the same calendar month in each
                          of the three previous years (Cohen, Malloy & Pomorski 2012)
  CEO/CFO purchases       purchases by top executives
  momentum 12-1           return from 12 months to 1 month ago (Jegadeesh & Titman 1993)
  short-term reversal     last month's return, inverted (Jegadeesh 1990)
  low volatility          60 day volatility below the monthly median of the candidates
Output: data/research.json (observations cached in data/cache/research_obs.json)
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import re
import statistics as st
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest as bt  # noqa: E402
import calibrate  # noqa: E402
import model  # noqa: E402
import signals  # noqa: E402
import ta  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE = DATA / "cache"
START = dt.date(2015, 1, 1)
PER_MONTH = 60
TOP_N = 10
TRAIN_YEARS = 3
CEO = re.compile(r"\b(CEO|CFO|Chief Executive|Chief Financial|President)\b", re.I)
GRID = {
    "insider": [0, 0.5, 1], "opportunistic_only": [False, True], "ceo": [0, 1], "inst": [0, 0.5, 1],
    "sma200": [0, 1, 3], "rsi": [0, 1], "mom": [0, 1, 2], "rev": [0, 1], "lowvol": [0, 1],
    "require_above_200": [False, True],
}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def month_starts():
    d, out = START, []
    while d <= dt.date.today():
        out.append(d)
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def mark_opportunistic(rows):
    """Routine insider: bought in the same calendar month in each of the three previous years."""
    months = defaultdict(set)
    for r in rows:
        months[r["owner"]].add(r["date"][:7])
    for r in rows:
        y, m = int(r["date"][:4]), r["date"][5:7]
        r["routine"] = all(f"{y - k}-{m}" in months[r["owner"]] for k in (1, 2, 3))
        r["ceo"] = bool(CEO.search(r.get("role") or ""))


def collect():
    ins = bt.insider_history(first_q="2011q4")
    mark_opportunistic(ins)
    f13 = bt.f13_history(min_period="2014-03-31")
    days = month_starts()
    snaps, extra = {}, {}
    by_filed = sorted(ins, key=lambda r: r["filed"])
    for d in days:
        iso = d.isoformat()
        snaps[d] = bt.scores_at(d, ins, f13, [])
        cut60 = (d - dt.timedelta(days=60)).isoformat()
        e = defaultdict(lambda: {"opp": False, "ceo": False, "stake": 0.0})
        for r in by_filed:
            if r["filed"] >= iso:
                break
            if r["date"] >= cut60:
                x = e[r["ticker"]]
                x["opp"] |= not r["routine"]
                x["ceo"] |= r["ceo"]
                before = (r.get("owned_after") or 0) - (r.get("shares") or 0)
                inc = (r.get("shares") or 0) / before if before > 0 else (1.0 if r.get("shares") else 0.0)
                x["stake"] = max(x["stake"], inc)
        extra[d] = e
        log(f"  scored {iso}")
    universe = set()
    for comp in snaps.values():
        ranked = sorted(((c["insider"] + c["inst"], tk) for tk, c in comp.items()), reverse=True)
        universe |= {tk for v, tk in ranked[:PER_MONTH] if v > 0}
    log(f"insider rows {len(ins)}, 13F filings {len(f13)}, universe {len(universe)}")
    prices = {}
    for i, tk in enumerate(sorted(universe | {"SPY"}), 1):
        q = signals.quote(tk.replace(".", "-"), rng="since:2013-06-01")
        time.sleep(0.1)
        if q and (q["type"] in ("EQUITY", "") or tk == "SPY"):
            prices[tk] = q
        if i % 250 == 0:
            log(f"  prices {i}/{len(universe)}")
    spy = prices["SPY"]

    def idx_on(q, day):
        iso = day.isoformat()
        lo, hi = 0, len(q["dates"])
        while lo < hi:
            mid = (lo + hi) // 2
            if q["dates"][mid] < iso:
                lo = mid + 1
            else:
                hi = mid
        return lo if lo < len(q["dates"]) else None

    obs = []
    for d in days:
        comp = snaps[d]
        ranked = sorted(((c["insider"] + c["inst"], tk) for tk, c in comp.items()), reverse=True)[:PER_MONTH]
        si = idx_on(spy, d)
        if si is None or si + bt.H1 >= len(spy["closes"]):
            continue
        for v, tk in ranked:
            if v <= 0 or tk not in prices:
                continue
            q = prices[tk]
            i = idx_on(q, d)
            if i is None or i < 260 or i + bt.H1 >= len(q["closes"]) or q["dates"][i - 1] < (d - dt.timedelta(days=7)).isoformat():
                continue
            c = q["closes"]
            if c[i - 1] < 2:
                continue
            t = ta.technicals(c[i - 300:i])
            _, _, flags = model.tech_points(t)
            rets = [c[k] / c[k - 1] - 1 for k in range(i - 60, i)]
            obs.append({
                "day": d.isoformat(), "ticker": tk, "insider": comp[tk]["insider"], "inst": comp[tk]["inst"],
                "opp": extra[d][tk]["opp"] if tk in extra[d] else False, "ceo": extra[d][tk]["ceo"] if tk in extra[d] else False,
                "stake": round(extra[d][tk]["stake"], 4) if tk in extra[d] else 0.0, "price": c[i - 1],
                "parts": flags.get("parts", {}), "above200": flags.get("sma200") == "buy",
                "mom": c[i - 22] / c[i - 253] - 1, "rev": c[i - 1] / c[i - 22] - 1, "vol": st.pstdev(rets),
                "r1": c[i + bt.H1] / c[i] - 1, "r1_spy": spy["closes"][si + bt.H1] / spy["closes"][si] - 1,
            })
    (CACHE / "research_obs.json").write_text(json.dumps({"obs": obs, "insider_rows": len(ins), "f13": len(f13),
                                                         "universe": len(universe)}, separators=(",", ":")))
    return obs, len(ins), len(f13), len(universe)


# ------------------------------------------------------------------ evaluation
def prepare(obs):
    by = defaultdict(list)
    for o in obs:
        by[o["day"]].append(o)
    for rows in by.values():
        med = st.median(o["vol"] for o in rows)
        for o in rows:
            o["lv"] = 3 if o["vol"] < med else -3
    return dict(sorted(by.items()))


def run(by_day, w, days):
    out = []
    for d in days:
        rows = by_day.get(d)
        if not rows:
            continue
        spy = rows[0]["r1_spy"]
        cand = []
        for o in rows:
            ins = o["insider"] * w["insider"] if (not w["opportunistic_only"] or o["opp"]) else 0
            src = ins + o["inst"] * w["inst"] + (4 * w["ceo"] if o["ceo"] and o["insider"] > 0 else 0)
            if src <= 0 or (w["require_above_200"] and not o["above200"]):
                continue
            score = (src + o["parts"].get("sma200", 0) * w["sma200"] + o["parts"].get("rsi", 0) * w["rsi"]
                     + max(-5, min(5, o["mom"] * 10)) * w["mom"] - max(-3, min(3, o["rev"] * 10)) * w["rev"] + o["lv"] * w["lowvol"])
            cand.append((score, o["r1"]))
        cand.sort(key=lambda x: -x[0])
        pick = cand[:TOP_N]
        ret = st.mean(r for _, r in pick) if len(pick) >= 3 else spy
        out.append({"day": d, "ret": ret, "spy": spy, "n": len(pick)})
    return out


def evaluate(obs):
    by_day = prepare(obs)
    days = list(by_day)
    years = sorted({d[:4] for d in days})
    keys = list(GRID)
    combos = [dict(zip(keys, c)) for c in itertools.product(*(GRID[k] for k in keys))]
    combos = [w for w in combos if w["insider"] or w["inst"]]
    cache = {}

    def months_of(w, ds):
        k = (tuple(w[x] for x in keys), ds[0], ds[-1])
        if k not in cache:
            cache[k] = run(by_day, w, ds)
        return cache[k]

    wf, chosen = [], []
    for y in years:
        if int(y) < int(years[0]) + TRAIN_YEARS:
            continue
        train = [d for d in days if int(y) - TRAIN_YEARS <= int(d[:4]) < int(y)]
        test = [d for d in days if d[:4] == y]
        best = max(combos, key=lambda w: st.mean(m["ret"] - m["spy"] for m in run(by_day, w, train)))
        tm = run(by_day, best, test)
        wf += tm
        s_ = calibrate.stats(tm)
        chosen.append({"year": y, "weights": best, "train_excess": round(st.mean(m["ret"] - m["spy"] for m in run(by_day, best, train)), 4),
                       "test": s_})
        log(f"walk-forward {y}: {s_['total']:+.3f} vs SPY {s_['spy_total']:+.3f}")
    # reference: equal weight of all candidates, and the best fixed configuration over everything (in-sample!)
    eq = []
    for d in days:
        rows = by_day[d]
        eq.append({"day": d, "ret": st.mean(o["r1"] for o in rows), "spy": rows[0]["r1_spy"]})
    eq = [m for m in eq if m["day"] >= wf[0]["day"]]
    ins_best = max(combos, key=lambda w: st.mean(m["ret"] - m["spy"] for m in run(by_day, w, days)))
    ins_m = [m for m in run(by_day, ins_best, days) if m["day"] >= wf[0]["day"]]
    stability = {k: dict((str(v), sum(1 for c in chosen if c["weights"][k] == v)) for v in GRID[k]) for k in keys}
    return {
        "walk_forward": calibrate.stats(wf), "walk_forward_years": chosen, "stability": stability,
        "equal_weight": calibrate.stats(eq), "in_sample_best": {"weights": ins_best, "stats": calibrate.stats(ins_m)},
        "curve": calibrate.curve(wf, [{"day": m["day"], "ret": m["spy"], "spy": m["spy"]} for m in wf], eq),
        "curve_labels": ["Walk Forward Modell", "S&P 500", "Alle Kandidaten gleich gewichtet"],
        "beats_spy": calibrate.stats(wf)["total"] > calibrate.stats(wf)["spy_total"],
        "robust": calibrate.stats(wf)["total"] > calibrate.stats(wf)["spy_total"] and (calibrate.stats(wf)["avg_excess_without_best"] or 0) > 0,
        "combinations": len(combos), "train_years": TRAIN_YEARS,
    }


def main():
    cf = CACHE / "research_obs.json"
    if cf.exists() and "--refresh" not in sys.argv:
        d = json.loads(cf.read_text())
        obs, n_ins, n_f13, n_uni = d["obs"], d["insider_rows"], d["f13"], d["universe"]
    else:
        obs, n_ins, n_f13, n_uni = collect()
    log(f"observations: {len(obs)}")
    res = evaluate(obs)
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "start": START.isoformat(),
           "observations": len(obs), "insider_rows": n_ins, "f13_filings": n_f13, "universe": n_uni, **res}
    (DATA / "research.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: out[k] for k in ("walk_forward", "equal_weight", "beats_spy", "robust")}, indent=1))
    print("in-sample best", out["in_sample_best"])
    for c in out["walk_forward_years"]:
        print(c["year"], f"{c['test']['total']:+.3f} vs {c['test']['spy_total']:+.3f}", {k: v for k, v in c["weights"].items() if v})


if __name__ == "__main__":
    main()
