#!/usr/bin/env python3
"""What if losses are sat out? Compared with a fixed holding period.

Signals: every month a stock reaches at least MIN points with the current model weights
(data/cache/research_obs.json, monthly since 2015). Bought at the first close of the month.

  fest        sold after exactly H trading days, whatever the result
  aussitzen   after H trading days a winner is sold; a loser is kept until the first close at or
              above the purchase price; if that never happens it is still open at the end of the
              data and is valued at the last close

A stock is not bought again while it is held. For each trade the S&P 500 (SPY) is measured over
exactly the same days. Because positions are held for very different lengths of time, the fair
yardstick is the return per year of tied up capital: exp(sum ln(1 + r) / sum of years held) - 1,
for the strategy and for SPY over the same days.

Known bias in favour of sitting out: stocks that were delisted after a bankruptcy usually have no
price history at Yahoo and are missing from the research data.
Output: data/hold_profit_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402
import signals  # noqa: E402
from hold_test import idx_on, score  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE = DATA / "cache" / "prices"
MINS = [40, 45]
HOLDS = {3: 63, 6: 126, 12: 252}


def prices_for(tickers):
    """Daily closes since mid 2014, cached on disk for a day so that repeated runs do not hit Yahoo again."""
    CACHE.mkdir(parents=True, exist_ok=True)
    out, fetched = {}, 0
    for tk in tickers:
        f = CACHE / f"{tk}.json"
        if f.exists() and time.time() - f.stat().st_mtime < 86400:
            q = json.loads(f.read_text())
        else:
            q = signals.quote(tk.replace(".", "-"), rng="since:2014-06-01")
            fetched += 1
            time.sleep(0.6)
            if q:
                f.write_text(json.dumps({"dates": q["dates"], "closes": q["closes"]}))
        if q:
            out[tk] = q
    print(f"prices: {len(out)} of {len(tickers)} ({fetched} fetched)", file=sys.stderr)
    return out


def trade(q, spy, i, hold, mode):
    """Returns (exit index or None if still open, return, trading days held, spy return, calendar years)."""
    n = len(q["closes"])
    if i + hold >= n:
        return None
    entry = q["closes"][i]
    j = i + hold
    if mode == "aussitzen" and q["closes"][j] < entry:
        while j < n - 1 and q["closes"][j] < entry:
            j += 1
    open_ = mode == "aussitzen" and q["closes"][j] < entry
    d0, d1 = q["dates"][i], q["dates"][j]
    s0, s1 = idx_on(spy, d0), idx_on(spy, d1)
    if s1 is None:
        s1 = len(spy["closes"]) - 1
    years = max(1 / 252, (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days / 365.25)
    return {"exit": d1, "ret": q["closes"][j] / entry - 1, "days": j - i, "spy": spy["closes"][s1] / spy["closes"][s0] - 1, "years": years, "open": open_}


def summarize(ts):
    if not ts:
        return None
    yrs = sum(t["years"] for t in ts)
    per_year = math.exp(sum(math.log(1 + t["ret"]) for t in ts) / yrs) - 1
    per_year_spy = math.exp(sum(math.log(1 + t["spy"]) for t in ts) / yrs) - 1
    op = [t for t in ts if t["open"]]
    return {"n": len(ts), "avg": round(st.mean(t["ret"] for t in ts), 4), "median": round(st.median(t["ret"] for t in ts), 4),
            "avg_spy": round(st.mean(t["spy"] for t in ts), 4), "hit": round(sum(t["ret"] > 0 for t in ts) / len(ts), 3),
            "beat_spy": round(sum(t["ret"] > t["spy"] for t in ts) / len(ts), 3),
            "avg_days": round(st.mean(t["days"] for t in ts)), "max_days": max(t["days"] for t in ts),
            "per_year": round(per_year, 4), "per_year_spy": round(per_year_spy, 4),
            "open": len(op), "open_avg": round(st.mean(t["ret"] for t in op), 4) if op else None,
            "worst": round(min(t["ret"] for t in ts), 4), "best": round(max(t["ret"] for t in ts), 4)}


def main():
    w = model.WEIGHTS
    obs = json.loads((DATA / "cache" / "research_obs.json").read_text())["obs"]
    all_sig = sorted(({"day": o["day"], "ticker": o["ticker"], "score": s} for o in obs if (s := score(o, w)) is not None), key=lambda x: x["day"])
    prices = prices_for(sorted({x["ticker"] for x in all_sig if x["score"] >= min(MINS)} | {"SPY"}))
    spy = prices["SPY"]
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "first": all_sig[0]["day"], "last": all_sig[-1]["day"],
           "data_end": spy["dates"][-1], "levels": []}
    for mn in MINS:
        sig = [x for x in all_sig if x["score"] >= mn]
        lvl = {"min": mn, "signals": len(sig), "holds": []}
        for hm, hd in HOLDS.items():
            res = {}
            for mode in ("fest", "aussitzen"):
                ts, held = [], {}
                for x in sig:
                    q = prices.get(x["ticker"])
                    if not q or held.get(x["ticker"], "") >= x["day"]:
                        continue
                    i = idx_on(q, x["day"])
                    if i is None:
                        continue
                    t = trade(q, spy, i, hd, mode)
                    if not t:
                        continue
                    t |= {"ticker": x["ticker"], "day": x["day"]}
                    ts.append(t)
                    held[x["ticker"]] = t["exit"]
                res[mode] = summarize(ts)
                if mode == "aussitzen":
                    longest = sorted(ts, key=lambda t: -t["days"])[:5]
                    res["longest"] = [{"ticker": t["ticker"], "day": t["day"], "days": t["days"], "ret": round(t["ret"], 4), "open": t["open"]} for t in longest]
            lvl["holds"].append({"months": hm, **res})
            f, a = res["fest"], res["aussitzen"]
            print(f"ab {mn} | {hm:2} M | fest n {f['n']:4} Ø {f['avg']:+.3f} im Plus {f['hit']:.0%} p.a. {f['per_year']:+.3f} (SPY {f['per_year_spy']:+.3f}) | "
                  f"aussitzen n {a['n']:4} Ø {a['avg']:+.3f} im Plus {a['hit']:.0%} Tage Ø {a['avg_days']} max {a['max_days']} offen {a['open']} ({a['open_avg']}) "
                  f"p.a. {a['per_year']:+.3f} (SPY {a['per_year_spy']:+.3f})", file=sys.stderr)
        out["levels"].append(lvl)
    (DATA / "hold_profit_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
