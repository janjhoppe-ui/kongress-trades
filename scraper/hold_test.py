#!/usr/bin/env python3
"""Buy every stock that reaches at least MIN_SCORE points with the CURRENT model weights and hold it
for a fixed period (1, 3, 6 or 12 months). Uses the research observations (data/cache/research_obs.json,
monthly since 2015) and fresh daily prices.

Per signal: return over the holding period compared with SPY over the same days.
As a portfolio: every signal is bought at the month start and sold after the holding period; all
open positions are weighted equally; months without any position are invested in SPY.
A stock that is already held is not bought again until its holding period has ended.
The weights were calibrated on 2025, so everything before 2025 is out of sample.
Output: data/hold_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402
import signals  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
MIN_SCORE = int(__import__("os").environ.get("MIN_SCORE", "40"))
HORIZONS = {1: 21, 3: 63, 6: 126, 12: 252}
SPLIT = "2025-01-01"


def score(o, w):
    src = o["insider"] * w["insider"] + o["inst"] * w["inst"]
    if src <= 0 or (w["require_above_200"] and not o["above200"]):
        return None
    p = o["parts"]
    tech = sum(p.get(k, 0) * w.get(k, 1.0) for k in ("sma200", "rsi", "macd", "pnf", "extreme"))
    lim = 12 * max(1.0, max(w.get(k, 1.0) for k in ("sma200", "rsi", "macd", "pnf")))
    return src + max(-lim, min(lim, tech))


def idx_on(q, day):
    lo, hi = 0, len(q["dates"])
    while lo < hi:
        mid = (lo + hi) // 2
        if q["dates"][mid] < day:
            lo = mid + 1
        else:
            hi = mid
    return lo if lo < len(q["dates"]) else None


def summary(xs):
    if not xs:
        return None
    ex = [x["ret"] - x["spy"] for x in xs]
    return {"n": len(xs), "avg": round(st.mean(x["ret"] for x in xs), 4), "median": round(st.median(x["ret"] for x in xs), 4),
            "avg_spy": round(st.mean(x["spy"] for x in xs), 4), "excess": round(st.mean(ex), 4),
            "median_excess": round(st.median(ex), 4), "hit": round(sum(1 for e in ex if e > 0) / len(ex), 3)}


def main():
    w = model.WEIGHTS
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    sig = sorted(({"day": o["day"], "ticker": o["ticker"], "score": s} for o in obs
                  if (s := score(o, w)) is not None and s >= MIN_SCORE), key=lambda x: x["day"])
    tickers = sorted({x["ticker"] for x in sig})
    print(f"signals >= {MIN_SCORE}: {len(sig)} in {len(tickers)} stocks", file=sys.stderr)
    prices = {}
    for tk in tickers + ["SPY"]:
        q = signals.quote(tk.replace(".", "-"), rng="since:2014-06-01")
        time.sleep(0.1)
        if q:
            prices[tk] = q
    spy = prices["SPY"]
    months = sorted({o["day"] for o in obs})
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "min_score": MIN_SCORE,
           "signals": len(sig), "stocks": len(tickers), "first": months[0], "last": months[-1], "weights": w, "horizons": []}
    for hm, hd in HORIZONS.items():
        trades, held_until = [], {}
        for x in sig:
            q = prices.get(x["ticker"])
            if not q or held_until.get(x["ticker"], "") > x["day"]:
                continue
            i, si = idx_on(q, x["day"]), idx_on(spy, x["day"])
            if i is None or si is None or i + hd >= len(q["closes"]) or si + hd >= len(spy["closes"]):
                continue
            trades.append({"day": x["day"], "ticker": x["ticker"], "score": x["score"], "i": i, "si": si,
                           "ret": q["closes"][i + hd] / q["closes"][i] - 1, "spy": spy["closes"][si + hd] / spy["closes"][si] - 1})
            held_until[x["ticker"]] = q["dates"][i + hd]
        # portfolio in calendar time: month by month, equal weight of all open positions
        curve, eq, eq_s, invested = [], 1.0, 1.0, 0
        for m_i, m in enumerate(months):
            nxt = months[m_i + 1] if m_i + 1 < len(months) else None
            if not nxt:
                break
            s0, s1 = idx_on(spy, m), idx_on(spy, nxt)
            if s0 is None or s1 is None or s1 <= s0:
                continue
            spy_r = spy["closes"][s1] / spy["closes"][s0] - 1
            rets = []
            for t in trades:
                if t["day"] <= m and m < prices[t["ticker"]]["dates"][t["i"] + hd]:
                    q = prices[t["ticker"]]
                    a, b = idx_on(q, m), min(idx_on(q, nxt) or len(q["closes"]) - 1, t["i"] + hd)
                    if a is not None and b > a:
                        rets.append(q["closes"][b] / q["closes"][a] - 1)
            r = st.mean(rets) if rets else spy_r
            invested += bool(rets)
            eq *= 1 + r
            eq_s *= 1 + spy_r
            curve.append({"day": nxt, "values": [round(eq, 4), round(eq_s, 4)]})
        years = (dt.date.fromisoformat(curve[-1]["day"]) - dt.date.fromisoformat(months[0])).days / 365.25 if curve else 1
        best = sorted(trades, key=lambda t: -t["ret"])[:5]
        worst = sorted(trades, key=lambda t: t["ret"])[:5]
        out["horizons"].append({
            "months": hm, "all": summary(trades), "before_2025": summary([t for t in trades if t["day"] < SPLIT]),
            "since_2025": summary([t for t in trades if t["day"] >= SPLIT]),
            "portfolio": {"total": round(eq - 1, 4), "spy_total": round(eq_s - 1, 4),
                          "cagr": round(eq ** (1 / years) - 1, 4), "cagr_spy": round(eq_s ** (1 / years) - 1, 4),
                          "months_invested": invested, "months": len(curve)},
            "curve": curve,
            "best": [{"ticker": t["ticker"], "day": t["day"], "ret": round(t["ret"], 4)} for t in best],
            "worst": [{"ticker": t["ticker"], "day": t["day"], "ret": round(t["ret"], 4)} for t in worst],
        })
        a = out["horizons"][-1]
        print(f"{hm:2} M: n={a['all']['n']:4} avg {a['all']['avg']:+.3f} excess {a['all']['excess']:+.3f} hit {a['all']['hit']:.2f} | "
              f"vor 2025 excess {a['before_2025']['excess'] if a['before_2025'] else None} | Depot {a['portfolio']['total']:+.2f} vs SPY {a['portfolio']['spy_total']:+.2f} "
              f"(investiert {invested}/{len(curve)} Monate)", file=sys.stderr)
    (DATA / ("hold_test.json" if MIN_SCORE == 40 else f"hold_test_{MIN_SCORE}.json")).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
