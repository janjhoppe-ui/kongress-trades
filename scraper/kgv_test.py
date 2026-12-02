#!/usr/bin/env python3
"""Does the price earnings ratio (KGV) help the model? Variants fixed BEFORE looking at any result:

  A   current model
  K1  A + only profitable companies with a KGV of at most 25
  K2  A + only profitable companies with a KGV of at most 15 (value)
  K3  A + KGV as points: among the candidates of the month the cheapest fifth by earnings yield
      gets +10 points, companies with a loss or the most expensive fifth get -10 points
  K4  A + profitable, positive equity, at least 300 Mio. $ market value and a KGV of at most 25

KGV = market value (shares outstanding x price on the day before) / net income of the last fiscal
year that was already published (point in time, see fundamentals.at). Every month the 10 highest
scoring stocks are held for one month, as in all other tests. Without data for the KGV a stock is
left out in K1, K2 and K4 and gets 0 points in K3.
Output: data/kgv_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrate  # noqa: E402
import fundamentals  # noqa: E402
import model  # noqa: E402
from variants import drawdown, score  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
TOP_N = 10
SPLIT = "2025-01-01"
NAMES = {
    "A": "Aktuelles Modell",
    "K1": "Nur KGV bis 25",
    "K2": "Nur KGV bis 15",
    "K3": "KGV als Punkte (günstigstes Fünftel +10, teuerstes und Verlust −10)",
    "K4": "KGV bis 25, Qualität und Mindestgröße",
}


def kgv(o):
    f = o.get("f")
    if not f or not f.get("ni") or not f.get("shares") or not o.get("price"):
        return None
    return f["shares"] * o["price"] / f["ni"]  # negative = loss


def run(by_day, w, v):
    months = []
    for d, rows in by_day.items():
        spy = rows[0]["r1_spy"]
        cand = []
        for o in rows:
            s = score(o, w)
            if s is None:
                continue
            k = o["kgv"]
            if v in ("K1", "K2", "K4") and (k is None or k <= 0 or k > (15 if v == "K2" else 25)):
                continue
            if v == "K4":
                f = o["f"]
                if not f.get("eq") or f["eq"] <= 0 or f["shares"] * o["price"] < 300e6:
                    continue
            cand.append([s, o])
        if v == "K3" and cand:
            ey = sorted(1 / c[1]["kgv"] for c in cand if c[1]["kgv"] and c[1]["kgv"] > 0)
            if len(ey) >= 5:
                hi_cut, lo_cut = ey[-(len(ey) // 5) or -1], ey[len(ey) // 5]
                for c in cand:
                    k = c[1]["kgv"]
                    if k is None:
                        continue
                    if k <= 0 or 1 / k < lo_cut:
                        c[0] -= 10
                    elif 1 / k >= hi_cut:
                        c[0] += 10
        cand.sort(key=lambda x: -x[0])
        pick = cand[:TOP_N]
        ret = sum(o["r1"] for _, o in pick) / len(pick) if len(pick) >= 3 else spy
        months.append({"day": d, "ret": ret, "spy": spy, "n": len(pick)})
    return months


def main():
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    fund = fundamentals.load()
    have = 0
    for o in obs:
        o["f"] = fundamentals.at(fund.get(o["ticker"]), o["day"])
        o["kgv"] = kgv(o)
        have += o["kgv"] is not None
    by_day = defaultdict(list)
    for o in obs:
        by_day[o["day"]].append(o)
    by_day = dict(sorted(by_day.items()))
    w = model.WEIGHTS
    scored = [o for o in obs if score(o, w) is not None]
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "observations": len(obs), "with_kgv": have,
           "candidates": len(scored), "candidates_with_kgv": sum(o["kgv"] is not None for o in scored),
           "candidates_profitable": sum(o["kgv"] is not None and o["kgv"] > 0 for o in scored),
           "first": next(iter(by_day)), "last": list(by_day)[-1], "variants": []}
    for v, name in NAMES.items():
        ms = run(by_day, w, v)
        years = (dt.date.fromisoformat(ms[-1]["day"]) - dt.date.fromisoformat(ms[0]["day"])).days / 365.25 + 1 / 12
        tot = calibrate.stats(ms)
        pre = calibrate.stats([m for m in ms if m["day"] < SPLIT])
        post = calibrate.stats([m for m in ms if m["day"] >= SPLIT])
        out["variants"].append({
            "key": v, "name": name, "total": tot, "before_2025": pre, "since_2025": post,
            "cagr": round((1 + tot["total"]) ** (1 / years) - 1, 4), "cagr_spy": round((1 + tot["spy_total"]) ** (1 / years) - 1, 4),
            "max_drawdown": drawdown(ms, "ret"), "max_drawdown_spy": drawdown(ms, "spy"),
            "empty_months": sum(1 for m in ms if m["n"] < 3),
            "invested": (lambda inv: {"months": len(inv), "avg_excess": round(sum(m["ret"] - m["spy"] for m in inv) / len(inv), 4) if inv else None,
                                      "beat": round(sum(m["ret"] > m["spy"] for m in inv) / len(inv), 3) if inv else None})([m for m in ms if m["n"] >= 3]),
            "curve": [{"day": c["day"], "values": c["values"]} for c in calibrate.curve(ms, [{"day": m["day"], "ret": m["spy"], "spy": m["spy"]} for m in ms])],
        })
        x = out["variants"][-1]
        print(f"{v:3} {name[:44]:44} gesamt {tot['total']:+.2f} vs {tot['spy_total']:+.2f} | p.a. {x['cagr']:+.3f} vs {x['cagr_spy']:+.3f} | "
              f"vor 2025 {pre['total']:+.2f} vs {pre['spy_total']:+.2f} | ohne besten {tot['avg_excess_without_best']:+.4f} | MDD {x['max_drawdown']:+.2f} | leer {x['empty_months']}")
    out["any_robust"] = any(v["before_2025"]["total"] > v["before_2025"]["spy_total"] and (v["before_2025"]["avg_excess_without_best"] or 0) > 0
                            for v in out["variants"][1:])
    (DATA / "kgv_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print("KGV vorhanden", have, "von", len(obs), "| Kandidaten", out["candidates"], "mit KGV", out["candidates_with_kgv"], "profitabel", out["candidates_profitable"],
          "| robust:", out["any_robust"])


if __name__ == "__main__":
    main()
