#!/usr/bin/env python3
"""Does sector rotation add to the model? Tested with the backtest observations (data/cache/bt_obs.json).

For every rebalance day the state of each stock's sector is computed from data known before that
day only: the 1 and 3 month return of the matching SPDR sector ETF relative to SPY and the
Relative Rotation Graph quadrant. Then:
  1. information content: 1 month excess return of all candidate stocks by sector state
  2. variants of the calibrated model (top 10 per month), chosen on the training period and
     checked unchanged on the test period, including a robustness check without the best month
  3. regimes: does the sector filter help when sector returns are far apart (high dispersion)?
Output: data/rotation_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrate  # noqa: E402
import extras  # noqa: E402
import markets  # noqa: E402
import model  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
ETF_OF = {site: sym for sym, _, site in markets.SECTORS}
NAME_OF = {sym: name for sym, name, _ in markets.SECTORS}


def hist(sym):
    res = markets.chart(sym, "5y", "1d")
    return markets.series(res) if res else []


def ret_before(h, day, days):
    """Return over `days` calendar days ending on the last close before `day`."""
    past = [(d, c) for d, c in h if d < day]
    if not past:
        return None
    end_d, end_c = past[-1]
    start = (dt.date.fromisoformat(end_d) - dt.timedelta(days=days)).isoformat()
    base = next((c for d, c in reversed(past) if d <= start), None)
    return end_c / base - 1 if base else None


def state_at(day, etf_h, spy_h):
    out = {}
    for sym, h in etf_h.items():
        r1, r3 = ret_before(h, day, 30), ret_before(h, day, 91)
        s1, s3 = ret_before(spy_h, day, 30), ret_before(spy_h, day, 91)
        past = [(d, c) for d, c in h if d < day]
        spast = [(d, c) for d, c in spy_h if d < day]
        tail = markets.rrg(markets.weekly([d for d, _ in past], [c for _, c in past]),
                           markets.weekly([d for d, _ in spast], [c for _, c in spast]))
        q = markets.quadrant(tail[-1]["x"], tail[-1]["y"]) if tail else None
        out[sym] = {"rel1": None if r1 is None or s1 is None else r1 - s1,
                    "rel3": None if r3 is None or s3 is None else r3 - s3, "quadrant": q}
    rel1 = [v["rel1"] for v in out.values() if v["rel1"] is not None]
    disp = st.pstdev(rel1) if len(rel1) > 2 else None
    return out, disp


def mean_ex(rows):
    ex = [o["r1"] - o["r1_spy"] for o in rows if "r1" in o]
    return {"n": len(ex), "excess": round(st.mean(ex), 4) if ex else None,
            "hit": round(sum(1 for e in ex if e > 0) / len(ex), 3) if ex else None}


def run_variant(by_day, w, days, keep=None, bonus=None):
    """calibrate.run with an extra filter or score bonus per observation."""
    out = []
    for d in days:
        rows = by_day.get(d, [])
        if not rows:
            continue
        spy = rows[0]["r1_spy"]
        cand = []
        for o in rows:
            src = o["insider"] * w["insider"] + o["inst"] * w["inst"] + o["congress"] * w["congress"]
            if src <= 0 or (w["require_above_200"] and o["flags"].get("sma200") != "buy"):
                continue
            if keep and not keep(o):
                continue
            score = src + sum(o["parts"].get(k, 0) * w[k] for k in ("sma200", "rsi", "macd", "pnf", "extreme"))
            if bonus:
                score += bonus(o)
            cand.append((score, o["r1"]))
        cand.sort(key=lambda x: -x[0])
        pick = cand[:calibrate.TOP_N]
        ret = st.mean(r for _, r in pick) if len(pick) >= 3 else spy
        out.append({"day": d, "ret": ret, "spy": spy, "n": len(pick)})
    return out


def main():
    obs = json.loads((DATA / "cache" / "bt_obs.json").read_text())["obs"]
    secs = extras.sector_map(sorted({o["ticker"] for o in obs}))
    etf_h = {sym: hist(sym) for sym, _, _ in markets.SECTORS}
    spy_h = hist("SPY")
    days = sorted({o["day"] for o in obs})
    states, disp = {}, {}
    for d in days:
        states[d], disp[d] = state_at(d, etf_h, spy_h)
    for o in obs:  # attach the sector state known on that day
        etf = ETF_OF.get(secs.get(o["ticker"], {}).get("sector"))
        s = states[o["day"]].get(etf) if etf else None
        o["etf"] = etf
        o["s_rel1"] = s["rel1"] if s else None
        o["s_rel3"] = s["rel3"] if s else None
        o["s_quad"] = s["quadrant"] if s else None
    mapped = [o for o in obs if o["etf"] and "r1" in o]

    # 1. information content over all candidate stocks
    info = []
    for label, f in (("Sektor stärker als der Markt (3 Monate)", lambda o: o["s_rel3"] is not None and o["s_rel3"] > 0),
                     ("Sektor schwächer als der Markt (3 Monate)", lambda o: o["s_rel3"] is not None and o["s_rel3"] <= 0),
                     ("Sektor stärker als der Markt (1 Monat)", lambda o: o["s_rel1"] is not None and o["s_rel1"] > 0),
                     ("Sektor schwächer als der Markt (1 Monat)", lambda o: o["s_rel1"] is not None and o["s_rel1"] <= 0),
                     ("Phase führend", lambda o: o["s_quad"] == "Führend"),
                     ("Phase schwächer werdend", lambda o: o["s_quad"] == "Schwächer werdend"),
                     ("Phase nachlaufend", lambda o: o["s_quad"] == "Nachlaufend"),
                     ("Phase sich erholend", lambda o: o["s_quad"] == "Sich erholend"),
                     ("Insider kaufen gegen den Markt (schwacher Sektor)", lambda o: o["insider"] > 0 and o["s_rel1"] is not None and o["s_rel1"] < 0),
                     ("Insider kaufen mit dem Markt (starker Sektor)", lambda o: o["insider"] > 0 and o["s_rel1"] is not None and o["s_rel1"] > 0)):
        tr = [o for o in mapped if o["day"] < calibrate.SPLIT and f(o)]
        te = [o for o in mapped if o["day"] >= calibrate.SPLIT and f(o)]
        info.append({"name": label, "train": mean_ex(tr), "test": mean_ex(te), "all": mean_ex(tr + te)})

    # 2. model variants, chosen on training data only
    by_day = calibrate.months(obs)
    train = [d for d in by_day if d < calibrate.SPLIT]
    test = [d for d in by_day if d >= calibrate.SPLIT]
    w = {k: model.WEIGHTS[k] for k in calibrate.GRID}
    variants = {
        "Ohne Rotation (aktuelles Modell)": {},
        "Nur Sektoren stärker als der Markt (3 Monate)": {"keep": lambda o: o["s_rel3"] is None or o["s_rel3"] > 0},
        "Nur Sektoren stärker als der Markt (1 Monat)": {"keep": lambda o: o["s_rel1"] is None or o["s_rel1"] > 0},
        "Nur Phasen führend oder sich erholend": {"keep": lambda o: o["s_quad"] in (None, "Führend", "Sich erholend")},
        "Ohne nachlaufende Sektoren": {"keep": lambda o: o["s_quad"] != "Nachlaufend"},
        "Bonus für starke Sektoren": {"bonus": lambda o: 8 if (o["s_rel3"] or 0) > 0 else 0},
        "Bonus für Insiderkäufe gegen den Markt": {"bonus": lambda o: 8 if o["insider"] > 0 and (o["s_rel1"] or 0) < 0 else 0},
    }
    res = []
    for name, v in variants.items():
        tr = run_variant(by_day, w, train, **v)
        te = run_variant(by_day, w, test, **v)
        res.append({"name": name, "train": calibrate.stats(tr), "test": calibrate.stats(te), "_te": te, "_tr": tr})
    base = res[0]
    best = max(res[1:], key=lambda r: r["train"]["avg_excess"])
    helps = best["test"]["avg_excess"] > base["test"]["avg_excess"]
    robust = helps and (best["test"]["avg_excess_without_best"] or 0) > (base["test"]["avg_excess_without_best"] or 0)

    # 3. regimes: months with high and low dispersion between sectors
    allm = {x["day"]: x for x in base["_tr"] + base["_te"]}
    bestm = {x["day"]: x for x in best["_tr"] + best["_te"]}
    med = st.median(v for v in disp.values() if v is not None)
    regimes = []
    for label, f in (("Sektoren laufen stark auseinander", lambda d: disp[d] is not None and disp[d] >= med),
                     ("Sektoren laufen ähnlich", lambda d: disp[d] is not None and disp[d] < med)):
        ds = [d for d in allm if f(d)]
        diff = [bestm[d]["ret"] - allm[d]["ret"] for d in ds]
        regimes.append({"name": label, "months": len(ds), "avg_gain": round(st.mean(diff), 4) if diff else None,
                        "better_months": sum(1 for x in diff if x > 0)})
    monthly = [{"day": d, "base": round(allm[d]["ret"], 4), "rotation": round(bestm[d]["ret"], 4), "spy": round(allm[d]["spy"], 4),
                "dispersion": round(disp[d], 4) if disp[d] is not None else None} for d in sorted(allm)]
    for r in res:
        r.pop("_te"), r.pop("_tr")
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "observations": len(obs), "with_sector": len(mapped), "split": calibrate.SPLIT,
           "info": info, "variants": res, "best_variant": best["name"], "helps": helps, "robust": robust,
           "regimes": regimes, "monthly": monthly}
    (DATA / "rotation_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: out[k] for k in ("with_sector", "best_variant", "helps", "robust", "regimes")}, ensure_ascii=False, indent=1))
    for i in info:
        print(f"{i['name'][:48]:48} train {i['train']}  test {i['test']}")
    for r in res:
        print(f"{r['name'][:48]:48} train {r['train']['avg_excess']:+.4f}  test {r['test']['avg_excess']:+.4f} total {r['test']['total']:+.3f} ohne bester {r['test']['avg_excess_without_best']:+.4f}")


if __name__ == "__main__":
    main()
