#!/usr/bin/env python3
"""Test of five model variants that were fixed BEFORE looking at any result (no tuning afterwards).

  A  current model (weights from data/model_weights.json)
  B  A + quality: net income > 0 in the last published fiscal year and positive equity
  C  B + size: market value of at least 300 million $
  D  C + value: the most expensive fifth by book to market of the remaining candidates is dropped
  E  C + insider weight: insider points only count if a purchase raised the insider's holding by
     at least 10 % or a CEO/CFO bought

Every month the 10 highest scoring stocks are held for one month (as in all other tests).
Data: data/cache/research_obs.json (2015 to today) and data/cache/fundamentals.json (SEC XBRL).
The model weights were calibrated on 2025, so the years before 2025 are out of sample.
Output: data/variants.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrate  # noqa: E402
import fundamentals  # noqa: E402
import model  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
TOP_N = 10
MIN_CAP = 300e6
SPLIT = "2025-01-01"
NAMES = {
    "A": "Aktuelles Modell",
    "B": "Plus Qualität (Gewinn, positives Eigenkapital)",
    "C": "Plus Größe (mindestens 300 Mio. $ Börsenwert)",
    "D": "Plus Bewertung (teuerstes Fünftel fällt weg)",
    "E": "Plus Insidergewicht (Bestand +10 % oder CEO/CFO)",
}


def score(o, w, insider_ok=True):
    src = (o["insider"] * w["insider"] if insider_ok else 0) + o["inst"] * w["inst"]
    if src <= 0 or (w["require_above_200"] and not o["above200"]):
        return None
    p = o["parts"]
    tech = sum(p.get(k, 0) * w.get(k, 1.0) for k in ("sma200", "rsi", "macd", "pnf", "extreme"))
    return src + max(-36, min(36, tech))


def run(by_day, w, variant):
    months = []
    for d, rows in by_day.items():
        spy = rows[0]["r1_spy"]
        cand = []
        for o in rows:
            f = o.get("f")
            if variant in "BCDE":
                if not f or f["ni"] is None or f["eq"] is None or f["ni"] <= 0 or f["eq"] <= 0:
                    continue
            if variant in "CDE":
                if not f or not f.get("mcap") or f["mcap"] < MIN_CAP:
                    continue
            ok = True
            if variant == "E":
                ok = o.get("stake", 0) >= 0.10 or o.get("ceo")
            s = score(o, w, ok)
            if s is None:
                continue
            cand.append((s, o))
        if variant == "D" and len(cand) >= 5:
            bms = sorted(o["f"]["eq"] / o["f"]["mcap"] for _, o in cand)
            cut = bms[len(bms) // 5]
            cand = [(s, o) for s, o in cand if o["f"]["eq"] / o["f"]["mcap"] >= cut]
        cand.sort(key=lambda x: -x[0])
        pick = cand[:TOP_N]
        ret = st.mean(o["r1"] for _, o in pick) if len(pick) >= 3 else spy
        months.append({"day": d, "ret": ret, "spy": spy, "n": len(pick)})
    return months


def drawdown(ms, key):
    eq = peak = 1.0
    mdd = 0.0
    for m in ms:
        eq *= 1 + m[key]
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    return round(mdd, 4)


def main():
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    fund = fundamentals.load()
    have = 0
    for o in obs:
        f = fundamentals.at(fund.get(o["ticker"]), o["day"])
        if f and f.get("shares") and o.get("price"):
            f["mcap"] = f["shares"] * o["price"]
        o["f"] = f
        have += bool(f and f["ni"] is not None)
    by_day = defaultdict(list)
    for o in obs:
        by_day[o["day"]].append(o)
    by_day = dict(sorted(by_day.items()))
    w = model.WEIGHTS
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "observations": len(obs),
           "with_fundamentals": have, "first": next(iter(by_day)), "last": list(by_day)[-1], "variants": []}
    for v, name in NAMES.items():
        ms = run(by_day, w, v)
        years = (dt.date.fromisoformat(ms[-1]["day"]) - dt.date.fromisoformat(ms[0]["day"])).days / 365.25 + 1 / 12
        tot = calibrate.stats(ms)
        pre = calibrate.stats([m for m in ms if m["day"] < SPLIT])
        post = calibrate.stats([m for m in ms if m["day"] >= SPLIT])
        per_year = []
        for y in sorted({m["day"][:4] for m in ms}):
            s = calibrate.stats([m for m in ms if m["day"][:4] == y])
            per_year.append({"year": y, "total": s["total"], "spy": s["spy_total"]})
        out["variants"].append({
            "key": v, "name": name, "total": tot, "before_2025": pre, "since_2025": post,
            "cagr": round((1 + tot["total"]) ** (1 / years) - 1, 4), "cagr_spy": round((1 + tot["spy_total"]) ** (1 / years) - 1, 4),
            "max_drawdown": drawdown(ms, "ret"), "max_drawdown_spy": drawdown(ms, "spy"),
            "empty_months": sum(1 for m in ms if m["n"] < 3), "years": per_year,
            "curve": [{"day": c["day"], "values": c["values"]} for c in calibrate.curve(ms, [{"day": m["day"], "ret": m["spy"], "spy": m["spy"]} for m in ms])],
        })
        print(f"{v} {name[:42]:42} total {tot['total']:+.2f} vs {tot['spy_total']:+.2f} | CAGR {out['variants'][-1]['cagr']:+.3f} vs {out['variants'][-1]['cagr_spy']:+.3f}"
              f" | vor 2025 {pre['total']:+.2f} vs {pre['spy_total']:+.2f} | ohne besten {tot['avg_excess_without_best']:+.4f} | MDD {out['variants'][-1]['max_drawdown']:+.2f} | leer {out['variants'][-1]['empty_months']}")
    best = max(out["variants"][1:], key=lambda v: v["before_2025"]["avg_excess"])
    out["best_before_2025"] = best["key"]
    out["any_robust"] = any(v["before_2025"]["total"] > v["before_2025"]["spy_total"] and (v["before_2025"]["avg_excess_without_best"] or 0) > 0
                            for v in out["variants"][1:])
    (DATA / "variants.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print("with fundamentals", have, "of", len(obs), "| best before 2025:", best["key"], "| robust:", out["any_robust"])


if __name__ == "__main__":
    main()
