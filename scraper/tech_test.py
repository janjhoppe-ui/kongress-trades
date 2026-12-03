#!/usr/bin/env python3
"""The technical tools of this site checked against the literature, on the purchases of the paper model.

The site scores four tools (scraper/model.py, tech_points): 200 day line (+3, +1 for a golden cross,
-3 below), RSI 14 (+2 below 30, -2 above 70), MACD 12/26/9 (+2 histogram above 0, -2 below), Point and
Figure with 2 % boxes and 3 box reversal (+3 buy, -3 sell), and -2 after a rise of more than 40 % or a
fall of more than 30 % in 3 months. Buy candidates must lie above the 200 day line.

All rules were written down before the first run. Indicators use the closes up to the filing day,
the purchase is at the next close, held 3 months, return against the Russell 2000 over the same days.
A rule is confirmed if the difference to the rest has the expected sign in both halves (2015 to 2020,
2021 to 2026) and t of at least 2 overall, contradicted if t is at least 2 in the other direction.

Entry filters (source, expected direction)
  T1  Brock, Lakonishok & LeBaron 1992, Faber 2007: above the 200 day line                    +
  T2  golden cross, 50 day line above 200 day line                                            +
  T3  RSI below 30 (site: oversold, +2)                                                       +
  T4  RSI above 70 (site: overbought, -2)                                                     -
  T5  Appel, MACD histogram above 0                                                           +
  T6  Point and Figure buy signal (Gerth & Niermann 2004 and Anderson & Faff 2008 find little) +
  T7  Point and Figure sell signal                                                             -
  T8  George & Hwang 2004: within 10 % of the 52 week high                                     +
  T9  site rule: more than 40 % up in 3 months                                                 -
  T10 site rule: more than 30 % down in 3 months                                               -
  T11 the site's technical points of at least 6 (strong) against below 0                      +
Exit rules on the same purchases, as portfolios (Han, Yang & Zhou 2013: moving averages work best in
volatile, hard to value stocks)
  X1  sell early at the first close below the 10 day average
  X2  sell early at the first close below the 50 day average
  X3  sell early at the first close below the 200 day line
Output: data/tech_test.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extension_test as ext  # noqa: E402
import fundamentals  # noqa: E402
import model  # noqa: E402
import paper_model as pm  # noqa: E402
import ta  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
HALF = "2021-01-01"
FIVE = "2021-12-01"


def features(q, i):
    xs = q["closes"][max(0, i - 400):i]  # closes up to the filing day
    t = ta.technicals(xs)
    if not t or len(xs) < 200:
        return None
    pts, _, flags = model.tech_points(t)
    hi = max(xs[-252:])
    return {"above": t["above_200"], "golden": t["golden"], "rsi": t["rsi"], "macd": (t["macd"] or {}).get("hist"),
            "pnf": (t["pnf"] or {}).get("signal"), "near_hi": xs[-1] / hi >= 0.9, "r3m": t["r3m"], "pts": sum(flags.get("parts", {}).values()) if flags.get("parts") else pts}


def sma_at(c, k, n):
    return sum(c[k - n + 1:k + 1]) / n if k >= n - 1 else None


def exit_rule(evs, n):
    out = []
    for e in evs:
        c = pm.q_of(e["ticker"])["closes"]
        j = e["j"]
        for k in range(e["i"] + 1, e["j"]):
            m = sma_at(c, k, n)
            if m is not None and c[k] < m:
                j = k
                break
        out.append(dict(e, j=j))
    return out


def curve_stats(daily, lo):
    v, peak, mdd, n = 1.0, 1.0, 0.0, 0
    for d, r, _ in daily:
        if d < lo:
            continue
        v *= 1 + r
        n += 1
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return {"cagr": round(v ** (252 / n) - 1, 4), "max_dd": round(mdd, 4)}


def main():
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= pm.START]
    fund = fundamentals.load()
    iwm = pm.q_of("IWM")
    days = [d for d in pm.q_of("SPY")["dates"] if d >= pm.START]
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "variants": {}}
    for var in ("A", "D"):
        evs = pm.events(var, fund, rows)
        obs = []
        for e in evs:
            q = pm.q_of(e["ticker"])
            i = e["i"]
            if i + 63 >= len(q["closes"]):
                continue
            f = features(q, i)
            if not f:
                continue
            a, b = idx_on(iwm, q["dates"][i]), idx_on(iwm, q["dates"][i + 63])
            f["r3"] = q["closes"][i + 63] / q["closes"][i] - 1 - (iwm["closes"][b] / iwm["closes"][a] - 1)
            f["filed"] = e["filed"]
            obs.append(f)
        H = [
            ("T1", "Brock, Lakonishok und LeBaron 1992", "Über der 200 Tage Linie", "+", lambda x: x["above"]),
            ("T2", "Golden Cross", "50 Tage Linie über der 200 Tage Linie", "+", lambda x: x["golden"]),
            ("T3", "RSI überverkauft", "RSI unter 30", "+", lambda x: x["rsi"] is not None and x["rsi"] < 30),
            ("T4", "RSI überkauft", "RSI über 70", "-", lambda x: x["rsi"] is not None and x["rsi"] > 70),
            ("T5", "Appel, MACD", "MACD über der Signallinie", "+", lambda x: x["macd"] is not None and x["macd"] > 0),
            ("T6", "Point and Figure", "Point and Figure Kaufsignal", "+", lambda x: x["pnf"] == "buy"),
            ("T7", "Point and Figure", "Point and Figure Verkaufssignal", "-", lambda x: x["pnf"] == "sell"),
            ("T8", "George und Hwang 2004", "Höchstens 10 % unter dem Jahreshoch", "+", lambda x: x["near_hi"]),
            ("T9", "Regel der Seite", "In 3 Monaten über 40 % gestiegen", "-", lambda x: x["r3m"] is not None and x["r3m"] > .4),
            ("T10", "Regel der Seite", "In 3 Monaten über 30 % gefallen", "-", lambda x: x["r3m"] is not None and x["r3m"] < -.3),
            ("T11", "Punkte der Seite", "Technische Punkte ab 6", "+", lambda x: x["pts"] >= 6),
        ]
        res = {"events": len(obs), "rules": [], "exits": []}
        for key, src, name, exp, test in H:
            h = {"key": key, "source": src, "name": name, "expect": exp}
            for part, lo, hi in (("all", "", "9999"), ("first_half", "", HALF), ("second_half", HALF, "9999"), ("five", FIVE, "9999")):
                a = [x["r3"] for x in obs if lo <= x["filed"] < hi and test(x)]
                b = [x["r3"] for x in obs if lo <= x["filed"] < hi and not test(x)]
                h[part] = {"n": len(a), "avg": round(st.mean(a), 4) if a else None, "rest": round(st.mean(b), 4) if b else None,
                           "diff": round(st.mean(a) - st.mean(b), 4) if a and b else None, "t": ext.welch(a, b)}
            sign = 1 if exp == "+" else -1
            d = [h[p]["diff"] for p in ("first_half", "second_half")]
            h["confirmed"] = bool(all(v is not None and v * sign > 0 for v in d) and (h["all"]["t"] or 0) * sign >= 2)
            h["contradicted"] = bool((h["all"]["t"] or 0) * sign <= -2)
            res["rules"].append(h)
            a = h["all"]
            print(f"{var} {key:4} {name[:40]:40} n {a['n']:5} Diff {a['diff'] if a['diff'] is not None else 0:+.4f} t {a['t']} | H1 {h['first_half']['diff']} H2 {h['second_half']['diff']} 5J {h['five']['diff']} | "
                  f"{'BESTÄTIGT' if h['confirmed'] else 'WIDERLEGT' if h['contradicted'] else '-'}", file=sys.stderr)
        for key, name, n in (("X0", "3 Monate halten", None), ("X1", "Verkauf unter der 10 Tage Linie", 10), ("X2", "Verkauf unter der 50 Tage Linie", 50), ("X3", "Verkauf unter der 200 Tage Linie", 200)):
            ev2 = evs if n is None else exit_rule(evs, n)
            daily = pm.portfolio(ev2, days)
            x = {"key": key, "name": name, "all": curve_stats(daily, ""), "five": curve_stats(daily, FIVE),
                 "avg_days": round(st.mean(e["j"] - e["i"] for e in ev2), 1)}
            res["exits"].append(x)
            print(f"{var} {key} {name:34} gesamt {x['all']['cagr']:+.3f} MDD {x['all']['max_dd']:+.2f} | 5J {x['five']['cagr']:+.3f} MDD {x['five']['max_dd']:+.2f} | Ø {x['avg_days']} Tage", file=sys.stderr)
        out["variants"][var] = res
    (DATA / "tech_test.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
