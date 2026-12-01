#!/usr/bin/env python3
"""Five year out-of-sample test of the CURRENT model weights (data/model_weights.json).

The weights were calibrated on 2025 only, so the years before are data the model has never seen.
At every month start since START the score is computed with information public before that day
(SEC insider data sets, 13F filings of the observed investors, closing prices). Congress trades
are left out because their weight in the current model is zero. The 10 highest scoring stocks above
their 200 day line are held for one month and compared with SPY.

To keep the run short only the 60 stocks with the strongest insider and investor signals per month
are priced; only from these the model can pick its top 10.
Output: data/backtest_5y.json (observations in data/cache/bt_obs_5y.json)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest as bt  # noqa: E402
import calibrate  # noqa: E402
import model  # noqa: E402
import signals  # noqa: E402
import ta  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
START = dt.date(2021, 12, 1)
PER_MONTH = 60


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def month_starts():
    d, out = START, []
    while d <= dt.date.today():
        out.append(d)
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def main():
    t0 = time.time()
    w = model.WEIGHTS
    ins = bt.insider_history(first_q="2021q3")
    f13 = bt.f13_history(min_period="2021-03-31")
    days = month_starts()
    snaps = {d: bt.scores_at(d, ins, f13, []) for d in days}
    universe = set()
    for comp in snaps.values():
        ranked = sorted(((c["insider"] * w["insider"] + c["inst"] * w["inst"], tk) for tk, c in comp.items()), reverse=True)
        universe |= {tk for v, tk in ranked[:PER_MONTH] if v > 0}
    log(f"insider rows {len(ins)}, 13F filings {len(f13)}, universe {len(universe)}")
    prices = {}
    for i, tk in enumerate(sorted(universe | {"SPY"}), 1):
        q = signals.quote(tk.replace(".", "-"), rng="10y")
        time.sleep(0.1)
        if q and (q["type"] in ("EQUITY", "") or tk == "SPY"):
            prices[tk] = q
        if i % 250 == 0:
            log(f"  prices {i}/{len(universe)}")
    spy = prices["SPY"]

    def idx_on(q, day):
        iso = day.isoformat()
        for i, d in enumerate(q["dates"]):
            if d >= iso:
                return i
        return None

    obs = []
    for day, comp in snaps.items():
        si = idx_on(spy, day)
        if si is None:
            continue
        for tk, c in comp.items():
            if tk not in prices or c["insider"] * w["insider"] + c["inst"] * w["inst"] <= 0:
                continue
            q = prices[tk]
            i = idx_on(q, day)
            if i is None or i < 60 or q["dates"][i - 1] < (day - dt.timedelta(days=7)).isoformat() or q["closes"][i - 1] < 2:
                continue
            t = ta.technicals(q["closes"][:i])
            tech, _, flags = model.tech_points(t)
            o = {"day": day.isoformat(), "ticker": tk, "insider": c["insider"], "inst": c["inst"], "congress": 0,
                 "flags": {k: v for k, v in flags.items() if k != "parts"}, "parts": flags.get("parts", {})}
            if i + bt.H1 < len(q["closes"]) and si + bt.H1 < len(spy["closes"]):
                o["r1"] = q["closes"][i + bt.H1] / q["closes"][i] - 1
                o["r1_spy"] = spy["closes"][si + bt.H1] / spy["closes"][si] - 1
            obs.append(o)
    (DATA / "cache" / "bt_obs_5y.json").write_text(json.dumps({"obs": obs}, separators=(",", ":")))
    by_day = calibrate.months(obs)
    keys = list(calibrate.GRID)
    months = calibrate.run(by_day, {k: w[k] for k in keys}, sorted(by_day))
    total = calibrate.stats(months)
    years = []
    for y in sorted({m["day"][:4] for m in months}):
        ms = [m for m in months if m["day"][:4] == y]
        s_ = calibrate.stats(ms)
        s_["year"] = y
        s_["calibration"] = y == "2025"
        years.append(s_)
    oos = calibrate.stats([m for m in months if m["day"] < "2025-03-01"])
    peak = eq = 1.0
    mdd = 0.0
    peak_s = eq_s = 1.0
    mdd_s = 0.0
    for m in months:
        eq *= 1 + m["ret"]
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
        eq_s *= 1 + m["spy"]
        peak_s = max(peak_s, eq_s)
        mdd_s = min(mdd_s, eq_s / peak_s - 1)
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "start": START.isoformat(),
           "weights": w, "observations": len(obs), "insider_rows": len(ins), "f13_filings": len(f13),
           "universe": len(universe), "total": total, "out_of_sample_before_2025": oos, "years": years,
           "max_drawdown": round(mdd, 4), "max_drawdown_spy": round(mdd_s, 4),
           "curve": calibrate.curve(months, [{"day": m["day"], "ret": m["spy"], "spy": m["spy"]} for m in months]),
           "months": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()} for m in months],
           "runtime_s": round(time.time() - t0)}
    (DATA / "backtest_5y.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(json.dumps({k: out[k] for k in ("total", "out_of_sample_before_2025", "max_drawdown", "max_drawdown_spy")}, indent=1))
    for y in years:
        print(y["year"], f"Modell {y['total']:+.3f}  SPY {y['spy_total']:+.3f}  Monate vorn {y['hit']:.2f}  ohne besten {y['avg_excess_without_best'] or 0:+.4f}")


if __name__ == "__main__":
    main()
