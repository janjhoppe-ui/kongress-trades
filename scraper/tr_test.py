#!/usr/bin/env python3
"""Paper model of the last five years, only with stocks that can be traded at Trade Republic.

Trade Republic trades on the LS Exchange (Lang & Schwarz). Which US stocks are tradable there is taken
from the post trade file of the LS Exchange (download area of ls-x.de, all equity trades of the last
trading day), mapped from ISIN to ticker with OpenFIGI. The list is kept for private use in the
gitignored folder data/cache/lsx and is not published. Limits: a stock that is tradable but was not
traded on that day is missing, and the list shows today's offer, not the offer of earlier years.
Output: printed only, no file for the site.
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fundamentals  # noqa: E402
import leverage_test as lt  # noqa: E402
import paper_model as pm  # noqa: E402
from hold_test import idx_on  # noqa: E402
from research import mark_opportunistic  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
LO = "2021-12-01"


def cagr(curve, lo, hi="9999"):
    xs = [v for d, v in curve if lo <= d < hi]
    v0 = next((v for d, v in reversed(curve) if d < lo), 1.0)
    return (xs[-1] / v0) ** (252 / len(xs)) - 1 if xs and xs[-1] > 0 and v0 > 0 else -1.0


def mdd(curve, lo):
    p, m = None, 0.0
    for d, v in curve:
        if d >= lo:
            p = v if p is None else max(p, v)
            m = min(m, v / p - 1) if p > 0 else -1
    return m


def main():
    tr = {t for t in json.loads((DATA / "cache" / "lsx" / "isin_ticker.json").read_text()).values() if t}
    rows = json.loads((DATA / "cache" / "insider_rows.json").read_text())
    mark_opportunistic(rows)
    rows = [r for r in rows if r["filed"] >= pm.START]
    fund = fundamentals.load()
    days = [d for d in pm.q_of("SPY")["dates"] if d >= pm.START]
    iwm = pm.q_of("IWM")
    ib = dict(zip(iwm["dates"], iwm["closes"]))
    sb = dict(zip(pm.q_of("SPY")["dates"], pm.q_of("SPY")["closes"]))
    bench = {}
    for name, b in (("Russell 2000", ib), ("S&P 500", sb)):
        s, prev = [], None
        for d in days:
            x = b.get(d)
            s.append((d, (x / prev - 1) if x and prev else 0.0))
            prev = x or prev
        bench[name] = lt.lever(s, 1)[0]
    print(f"Trade Republic Liste: {len(tr)} US Kürzel")
    for v in ("A", "D"):
        evs_all = [e for e in pm.events(v, fund, rows) if e["filed"] >= LO]
        evs = [e for e in evs_all if e["ticker"] in tr]
        daily = [(d, r) for d, r, _ in pm.portfolio(evs, days)]
        n_open = [n for d, _, n in pm.portfolio(evs, days) if d >= LO]
        raw, ex = [], []
        for e in evs:
            q = pm.q_of(e["ticker"])
            if e["j"] - e["i"] < pm.HOLD:
                continue
            r = q["closes"][e["j"]] / q["closes"][e["i"]] - 1
            a, b = idx_on(iwm, q["dates"][e["i"]]), idx_on(iwm, q["dates"][e["j"]])
            raw.append(r)
            ex.append(r - (iwm["closes"][b] / iwm["closes"][a] - 1))
        print(f"\n{pm.VARIANTS[v][0]}: {len(evs)} von {len(evs_all)} Käufen bei Trade Republic handelbar ({len(evs) / len(evs_all):.0%}), Ø {st.mean(n_open):.1f} offene Positionen")
        print(f"  je Aktie 3 Monate: höher {sum(x > 0 for x in raw) / len(raw):.0%}, besser als Russell 2000 {sum(x > 0 for x in ex) / len(ex):.0%}, über +20 % {sum(x > .2 for x in raw) / len(raw):.0%}, unter -20 % {sum(x < -.2 for x in raw) / len(raw):.0%}, Ø {st.mean(raw):+.1%}, Median {st.median(raw):+.1%}")
        for L in (1, 2):
            c, _ = lt.lever(daily, L)
            yrs = " ".join(f"{y} {cagr(c, y + '-01-01', str(int(y) + 1) + '-01-01'):+.1%}" for y in ("2022", "2023", "2024", "2025", "2026"))
            print(f"  Hebel {L}: pro Jahr {cagr(c, LO):+.1%}, größter Verlust {mdd(c, LO):+.0%} | {yrs}")
    for name, c in bench.items():
        yrs = " ".join(f"{y} {cagr(c, y + '-01-01', str(int(y) + 1) + '-01-01'):+.1%}" for y in ("2022", "2023", "2024", "2025", "2026"))
        print(f"{name}: pro Jahr {cagr(c, LO):+.1%}, größter Verlust {mdd(c, LO):+.0%} | {yrs}")


if __name__ == "__main__":
    main()
