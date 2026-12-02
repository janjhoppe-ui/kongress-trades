#!/usr/bin/env python3
"""Let winners run: hold stocks longer that did well in the first month? Rules fixed BEFORE looking:

Signals as in hold_profit_test (current weights, at least 40 or 45 points, bought at the first close
of the month, not bought again while held). Decisions only use prices up to the day of the decision.

  B   basis            sold after 1 month (21 trading days), like the model today
  W1  verlängern       after each month the stock is kept for one more month as long as it beat the
                       S&P 500 in that month, at most 12 months
  W2  starker Start    if the stock is up at least 10 % after the first month it is held 12 months
                       in total, otherwise sold after 1 month
  W3  Trailing Stop    if the stock is up after the first month it is held until it closes 15 %
                       below its highest close since purchase, at most 12 months

Added later on request, rules fixed before running (variants on losses):
  L1  nur Verlierer halten   after 1 month a stock more than 10 % below the purchase price is kept until
                             it is back at the purchase price, at most 12 months; all others are sold
  S3  Stop Loss 3 Monate     held 3 months, sold earlier at the first close 10 % below the purchase price
  S12 Stop Loss 12 Monate    the same with 12 months

Added later on request, rules fixed before running (averaging down):
  N1  nachkaufen, bis Einstand   after 1 month a stock more than 10 % below the purchase price is bought
                                 again with the same amount; both parts are held until the close reaches
                                 the average purchase price, at most 12 months after the first purchase;
                                 all others are sold after 1 month
  N2  nachkaufen, 1 Monat        the same, but both parts are sold one month after the second purchase
The second purchase ties up additional capital and counts as a trade of its own.

Each trade is measured against three indices over exactly the same days: S&P 500 (SPY), the equal
weighted S&P 500 (RSP) and small caps (Russell 2000, IWM). The equal weighted index and small caps
are the fairer yardstick for insider buys, which happen mostly in smaller companies.
Yardstick per variant: return per year of tied up capital, exp(sum ln(1 + r) / sum of years) - 1.
Output: data/winner_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402
from hold_profit_test import prices_for  # noqa: E402
from hold_test import idx_on, score  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
M, MAXM = 21, 12
MINS = [40, 45]
IDX = {"SPY": "S&P 500", "RSP": "S&P 500 gleich gewichtet", "IWM": "Russell 2000"}
NAMES = {"B": "1 Monat halten (heutiges Modell)", "W1": "Verlängern, solange der Monat den S&P schlägt",
         "W2": "12 Monate halten, wenn der erste Monat mindestens +10 % brachte", "W3": "Nach gutem ersten Monat Trailing Stop 15 %",
         "L1": "Nur Verlierer über 10 % halten, bis der Kaufkurs zurück ist", "S3": "3 Monate halten, Stop Loss bei −10 %", "S12": "12 Monate halten, Stop Loss bei −10 %",
         "N1": "Bei −10 % nachkaufen, halten bis zum Einstandskurs", "N2": "Bei −10 % nachkaufen, einen Monat später verkaufen"}


def ix_ret(q, d0, d1):
    i, j = idx_on(q, d0), idx_on(q, d1)
    if i is None or j is None:
        return None
    return q["closes"][j] / q["closes"][i] - 1


def exit_index(q, spy, i, v):
    c, n = q["closes"], len(q["closes"])
    j = i + M
    if j >= n:
        return None
    if v == "B":
        return j
    if v == "W1":
        k = i
        for _ in range(MAXM):
            j = k + M
            if j >= n:
                return None
            r = c[j] / c[k] - 1
            s = ix_ret(spy, q["dates"][k], q["dates"][j])
            if s is None or r <= s or j - i >= M * MAXM:
                return j
            k = j
        return j
    if v == "W2":
        if c[j] / c[i] - 1 < 0.10:
            return j
        j = i + M * MAXM
        return j if j < n else None
    if v == "W3":
        if c[j] <= c[i]:
            return j
        peak = max(c[i:j + 1])
        while j < n - 1 and j - i < M * MAXM:
            j += 1
            peak = max(peak, c[j])
            if c[j] <= peak * 0.85:
                return j
        return j if j - i >= M * MAXM else None
    if v == "L1":
        if c[j] / c[i] - 1 >= -0.10:
            return j
        while j < n - 1 and c[j] < c[i] and j - i < M * MAXM:
            j += 1
        return j if c[j] >= c[i] or j - i >= M * MAXM else None
    if v in ("S3", "S12"):
        end = i + M * (3 if v == "S3" else MAXM)
        for k in range(i + 1, min(end, n - 1) + 1):
            if c[k] <= c[i] * 0.90:
                return k
        return end if end < n else None
    if v in ("N1", "N2"):
        if c[j] / c[i] - 1 >= -0.10:
            return j
        if v == "N2":
            return j + M if j + M < n else None
        avg = 2 / (1 / c[i] + 1 / c[j])
        while j < n - 1 and c[j] < avg and j - i < M * MAXM:
            j += 1
        return j if c[j] >= avg or j - i >= M * MAXM else None
    raise ValueError(v)


def summarize(ts):
    yrs = sum(t["years"] for t in ts)
    out = {"n": len(ts), "avg": round(st.mean(t["ret"] for t in ts), 4), "median": round(st.median(t["ret"] for t in ts), 4),
           "hit": round(sum(t["ret"] > 0 for t in ts) / len(ts), 3), "avg_days": round(st.mean(t["days"] for t in ts)),
           "extended": round(sum(t["days"] > M for t in ts) / len(ts), 3), "added": sum(1 for t in ts if t.get("added")),
           "per_year": round(math.exp(sum(math.log(1 + t["ret"]) for t in ts) / yrs) - 1, 4), "vs": {}}
    for k in IDX:
        xs = [t for t in ts if t["idx"][k] is not None]
        y = sum(t["years"] for t in xs)
        out["vs"][k] = {"per_year": round(math.exp(sum(math.log(1 + t["idx"][k]) for t in xs) / y) - 1, 4),
                        "beat": round(sum(t["ret"] > t["idx"][k] for t in xs) / len(xs), 3)}
    return out


def main():
    w = model.WEIGHTS
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    all_sig = sorted(({"day": o["day"], "ticker": o["ticker"], "score": s} for o in obs if (s := score(o, w)) is not None), key=lambda x: x["day"])
    prices = prices_for(sorted({x["ticker"] for x in all_sig if x["score"] >= min(MINS)} | set(IDX)))
    idx = {k: prices[k] for k in IDX}
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "first": all_sig[0]["day"], "last": all_sig[-1]["day"],
           "data_end": idx["SPY"]["dates"][-1], "indices": IDX, "names": NAMES, "levels": []}
    for mn in MINS:
        sig = [x for x in all_sig if x["score"] >= mn]
        lvl = {"min": mn, "variants": []}
        for v in NAMES:
            ts, held = [], {}
            for x in sig:
                q = prices.get(x["ticker"])
                if not q or held.get(x["ticker"], "") >= x["day"]:
                    continue
                i = idx_on(q, x["day"])
                if i is None:
                    continue
                j = exit_index(q, idx["SPY"], i, v)
                if j is None:
                    continue
                d0, d1 = q["dates"][i], q["dates"][j]
                ts.append({"ret": q["closes"][j] / q["closes"][i] - 1, "days": j - i,
                           "years": max(1 / 252, (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days / 365.25),
                           "idx": {k: ix_ret(idx[k], d0, d1) for k in IDX}})
                held[x["ticker"]] = d1
                b = i + M
                if v in ("N1", "N2") and q["closes"][b] / q["closes"][i] - 1 < -0.10:  # second purchase, same amount
                    db = q["dates"][b]
                    ts.append({"ret": q["closes"][j] / q["closes"][b] - 1, "days": j - b, "added": True,
                               "years": max(1 / 252, (dt.date.fromisoformat(d1) - dt.date.fromisoformat(db)).days / 365.25),
                               "idx": {k: ix_ret(idx[k], db, d1) for k in IDX}})
            s = summarize(ts)
            lvl["variants"].append({"key": v, "name": NAMES[v], **s})
            print(f"ab {mn} {v:2} n {s['n']:4} Ø {s['avg']:+.3f} Median {s['median']:+.3f} Tage {s['avg_days']:4} verlängert {s['extended']:.0%} | p.a. {s['per_year']:+.3f} | "
                  + " ".join(f"{k} {s['vs'][k]['per_year']:+.3f} ({s['vs'][k]['beat']:.0%})" for k in IDX), file=sys.stderr)
        # robustness of the second purchase: return in the month after it, by period
        rows, held = [], {}
        for x in sig:
            q = prices.get(x["ticker"])
            if not q or held.get(x["ticker"], "") >= x["day"]:
                continue
            i = idx_on(q, x["day"])
            if i is None or i + 2 * M >= len(q["closes"]):
                continue
            c, b = q["closes"], i + M
            held[x["ticker"]] = q["dates"][b]
            if c[b] / c[i] - 1 < -0.10:
                r = c[b + M] / c[b] - 1
                rows.append((x["day"], r, r - ix_ret(idx["SPY"], q["dates"][b], q["dates"][b + M])))
        lvl["rebound"] = []
        for lo, hi, name in (("2015", "2020", "2015 bis 2019"), ("2020", "2025", "2020 bis 2024"), ("2025", "2100", "seit 2025"), ("2015", "2100", "gesamt")):
            xs = [r for r in rows if lo <= r[0] < hi]
            if len(xs) >= 2:
                lvl["rebound"].append({"period": name, "n": len(xs), "avg": round(st.mean(r[1] for r in xs), 4), "median": round(st.median(r[1] for r in xs), 4),
                                       "excess": round(st.mean(r[2] for r in xs), 4), "se": round(st.stdev(r[2] for r in xs) / len(xs) ** .5, 4),
                                       "hit": round(sum(r[1] > 0 for r in xs) / len(xs), 3)})
        out["levels"].append(lvl)
    (DATA / "winner_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
