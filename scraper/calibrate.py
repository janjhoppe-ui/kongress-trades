#!/usr/bin/env python3
"""Calibrate the model weights with a strict split into a training and a test period.

Uses the observations stored by backtest.py (data/cache/bt_obs.json). For every combination of
weights in the grid, a portfolio of the 10 highest scoring stocks is formed at each month start and
held for one month (21 trading days). The combination with the best average monthly excess return
over SPY in the TRAINING period is then evaluated once, unchanged, in the TEST period.

Output: data/calibration.json. With --apply the weights are written to data/model_weights.json,
but only if they beat the previous weights in the test period.
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
SPLIT = "2026-01-01"  # training: before, test: from this day on
TOP_N = 10
GRID = {
    "insider": [0, 0.5, 1], "inst": [0, 0.5, 1], "congress": [0, 0.5, 1],
    "sma200": [0, 1, 2, 3], "rsi": [0, 1], "macd": [0, 1], "pnf": [0, 1], "extreme": [0, 1],
    "require_above_200": [False, True],
}


def months(obs):
    by = defaultdict(list)
    for o in obs:
        if "r1" in o:
            by[o["day"]].append(o)
    return dict(sorted(by.items()))


def run(by_day, w, days):
    """Monthly returns of the top N portfolio for the given weights; SPY when there are no candidates."""
    out = []
    for d in days:
        rows = by_day.get(d, [])
        if not rows:
            continue
        spy = rows[0]["r1_spy"]
        cand = []
        for o in rows:
            src = o["insider"] * w["insider"] + o["inst"] * w["inst"] + o["congress"] * w["congress"]
            if src <= 0:
                continue
            if w["require_above_200"] and o["flags"].get("sma200") != "buy":
                continue
            score = src + sum(o["parts"].get(k, 0) * w[k] for k in ("sma200", "rsi", "macd", "pnf", "extreme"))
            cand.append((score, o["r1"]))
        cand.sort(key=lambda x: -x[0])
        pick = cand[:TOP_N]
        ret = st.mean(r for _, r in pick) if len(pick) >= 3 else spy
        out.append({"day": d, "ret": ret, "spy": spy, "n": len(pick)})
    return out


def stats(m):
    if not m:
        return None
    cum = cum_spy = 1.0
    for x in m:
        cum *= 1 + x["ret"]
        cum_spy *= 1 + x["spy"]
    ex = [x["ret"] - x["spy"] for x in m]
    rest = sorted(ex)[:-1]  # robustness: drop the single best month
    return {"months": len(m), "total": round(cum - 1, 4), "spy_total": round(cum_spy - 1, 4),
            "avg_excess": round(st.mean(ex), 4), "hit": round(sum(1 for e in ex if e > 0) / len(ex), 3),
            "avg_excess_without_best": round(st.mean(rest), 4) if rest else None,
            "best_month_excess": round(max(ex), 4)}


def curve(*series):
    """Equity curves starting at 1.0; each point is dated at the end of its holding month."""
    first = series[0][0]["day"]
    out, eq = [{"day": first, "values": [1.0] * len(series)}], [1.0] * len(series)
    for rows in zip(*series):
        eq = [e * (1 + r["ret"]) for e, r in zip(eq, rows)]
        d = dt.date.fromisoformat(rows[0]["day"])
        end = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        out.append({"day": end.isoformat(), "values": [round(e, 4) for e in eq]})
    return out


def main():
    obs = json.loads((DATA / "cache" / "bt_obs.json").read_text())["obs"]
    by_day = months(obs)
    train = [d for d in by_day if d < SPLIT]
    test = [d for d in by_day if d >= SPLIT]
    keys = list(GRID)
    results = []
    for combo in itertools.product(*(GRID[k] for k in keys)):
        w = dict(zip(keys, combo))
        if w["insider"] == w["inst"] == w["congress"] == 0:
            continue
        m = run(by_day, w, train)
        results.append((st.mean(x["ret"] - x["spy"] for x in m), w))
    results.sort(key=lambda r: -r[0])
    best = results[0][1]
    old = {k: model.DEFAULT_WEIGHTS[k] for k in keys}
    spy_only = [{"day": x["day"], "ret": x["spy"], "spy": x["spy"]} for x in run(by_day, best, test)]
    best_tr, best_te = run(by_day, best, train), run(by_day, best, test)
    old_tr, old_te = run(by_day, old, train), run(by_day, old, test)
    top = []
    for ex_tr, w in results[:20]:
        top.append({"weights": w, "train_excess": round(ex_tr, 4), "test_excess": stats(run(by_day, w, test))["avg_excess"]})
    beats_old = stats(best_te)["avg_excess"] > stats(old_te)["avg_excess"]
    beats_spy = stats(best_te)["total"] > stats(best_te)["spy_total"]
    robust = beats_spy and (stats(best_te)["avg_excess_without_best"] or 0) > 0
    out = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "train": [train[0], train[-1]], "test": [test[0], test[-1]], "combinations": len(results), "top_n": TOP_N,
        "best_weights": best, "old_weights": old,
        "train_result": {"new": stats(best_tr), "old": stats(old_tr)},
        "test_result": {"new": stats(best_te), "old": stats(old_te)},
        "test_curve": curve(best_te, old_te, spy_only), "curve_labels": ["Neu kalibriert", "Bisheriges Modell", "S&P 500"],
        "top_configs": top, "top_configs_test_median": round(st.median(t["test_excess"] for t in top), 4),
        "beats_old": beats_old, "beats_spy": beats_spy, "robust": robust,
    }
    (DATA / "calibration.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: out[k] for k in ("best_weights", "test_result", "top_configs_test_median", "beats_old", "beats_spy", "robust")}, indent=1))
    if "--apply" in sys.argv and beats_old:
        (DATA / "model_weights.json").write_text(json.dumps({"weights": {**model.DEFAULT_WEIGHTS, **best},
                                                             "calibrated": out["updated"], "train": out["train"], "test": out["test"]}, indent=1))
        print("weights applied")


if __name__ == "__main__":
    main()
