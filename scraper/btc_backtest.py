#!/usr/bin/env python3
"""Backtest of the Bitcoin indicators on the Krypto page.

Every day each indicator gets the same tone as on the page (same thresholds, fixed before this
test). A buy signal is a day on which at least k of the indicators stand on "good". Bought is the
close of the next day (the indicators of a day are only known at its end), held for 30, 90, 180
or 365 days. Compared with buying on every day of the same period.

Indicators with history: MVRV Z score, NUPL, Mayer multiple (Coin Metrics), funding rate (Deribit,
from 2019), hash ribbons (mempool.space), stablecoin supply (DefiLlama), Fear and Greed (from
February 2018). The futures basis has no free history and is left out, so there are 7 indicators.
Output: data/btc_backtest.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import btc_indicators as bi  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "btc_backtest.json"
HOLDS = [30, 90, 180, 365]
NAMES = {"mvrv_z": "MVRV Z Score", "nupl": "NUPL", "mayer": "Mayer Multiple", "funding": "Funding Rate",
         "hash": "Hash Ribbons", "stable": "Stablecoins", "fng": "Fear and Greed"}


def iso(d):
    return d.isoformat()


def series():
    rows = bi.coinmetrics()
    price = {d: p for d, p, _, _ in rows}
    good = {k: {} for k in NAMES}
    # Mayer, MVRV Z, NUPL
    px = [r[1] for r in rows]
    ma = bi.sma(px, 200)
    for i, r in enumerate(rows):
        if ma[i]:
            good["mayer"][r[0]] = px[i] / ma[i] < 0.8
    n, mean, m2 = 0, 0.0, 0.0
    for d, _, mc, m in rows:
        if mc <= 0 or m <= 0 or d < "2011-01-01":
            continue
        n += 1
        delta = mc - mean
        mean += delta / n
        m2 += delta * (mc - mean)
        sd = (m2 / (n - 1)) ** 0.5 if n > 1 else 0
        if sd > 0 and n > 365:
            good["mvrv_z"][d] = (mc - mc / m) / sd < 0
        good["nupl"][d] = 1 - 1 / m < 0.25
    # funding: 7 day average of the daily annualized rate below 0
    hours = []
    start = int(dt.datetime(2018, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
    now = int(time.time() * 1000)
    while start < now:
        end = min(now, start + 30 * 86400 * 1000)
        r = bi.get("https://www.deribit.com/api/v2/public/get_funding_rate_history",
                   {"instrument_name": "BTC-PERPETUAL", "start_timestamp": start, "end_timestamp": end})
        hours += (r or {}).get("result", [])
        start = end
        time.sleep(0.25)
    by_day = {}
    for h in hours:
        by_day.setdefault(bi.day(h["timestamp"] / 1000), []).append(h["interest_1h"])
    daily = sorted((k, st.mean(v) * 24 * 365) for k, v in by_day.items())
    for i in range(6, len(daily)):
        good["funding"][daily[i][0]] = st.mean(x[1] for x in daily[i - 6:i + 1]) < 0
    # hash ribbons: capitulation or at most 45 days after its end
    r = bi.get("https://mempool.space/api/v1/mining/hashrate/all")
    hr = sorted({bi.day(x["timestamp"]): x["avgHashrate"] for x in (r or {}).get("hashrates", []) if x.get("avgHashrate")}.items())
    vals = [v for _, v in hr]
    a30, a60 = bi.sma(vals, 30), bi.sma(vals, 60)
    last_cross, prev_below = None, False
    for i, (d, _) in enumerate(hr):
        if not a60[i]:
            continue
        below = a30[i] < a60[i]
        if prev_below and not below:
            last_cross = dt.date.fromisoformat(d)
        prev_below = below
        good["hash"][d] = below or (last_cross is not None and (dt.date.fromisoformat(d) - last_cross).days <= 45)
    # stablecoins: 30 day growth of at least 0.5 %
    r = bi.get("https://stablecoins.llama.fi/stablecoincharts/all")
    sc = [(bi.day(x["date"]), x["totalCirculatingUSD"].get("peggedUSD", 0)) for x in (r or []) if x.get("totalCirculatingUSD")]
    sc = [x for x in sc if x[1] > 0]
    for i in range(30, len(sc)):
        good["stable"][sc[i][0]] = sc[i][1] / sc[i - 30][1] - 1 >= 0.005
    # fear and greed below 45
    r = bi.get("https://api.alternative.me/fng/", {"limit": 0})
    for x in (r or {}).get("data", []):
        good["fng"][bi.day(x["timestamp"])] = float(x["value"]) < 45
    return price, good


def evaluate(price, good, first, k_values):
    days = sorted(d for d in price if d >= first)
    pdays = sorted(price)
    pos = {d: i for i, d in enumerate(pdays)}

    def fwd(d, h):
        i = pos[d] + 1  # buy at the next close
        j = i + h
        return price[pdays[j]] / price[pdays[i]] - 1 if j < len(pdays) else None

    counts = {}
    for d in days:
        have = [good[k][d] for k in NAMES if d in good[k]]
        if len(have) == len(NAMES):
            counts[d] = sum(have)
    base = {h: [x for x in (fwd(d, h) for d in counts) if x is not None] for h in HOLDS}
    out = {"first": min(counts), "last": max(counts), "days": len(counts), "baseline": {}, "levels": []}
    for h in HOLDS:
        xs = base[h]
        out["baseline"][str(h)] = {"n": len(xs), "avg": round(st.mean(xs), 4), "median": round(st.median(xs), 4), "hit": round(sum(x > 0 for x in xs) / len(xs), 3)}
    for k in k_values:
        sig = sorted(d for d, c in counts.items() if c >= k)
        # episodes: signal days with gaps of at most 14 days belong together
        eps = []
        for d in sig:
            if eps and (dt.date.fromisoformat(d) - dt.date.fromisoformat(eps[-1]["end"])).days <= 14:
                eps[-1]["end"] = d
                eps[-1]["days"] += 1
            else:
                eps.append({"start": d, "end": d, "days": 1})
        for e in eps:
            e["price"] = round(price[e["start"]], 0)
            e["ret"] = {str(h): (round(x, 4) if (x := fwd(e["start"], h)) is not None else None) for h in HOLDS}
        lvl = {"k": k, "signal_days": len(sig), "episodes": eps, "hold": {}}
        for h in HOLDS:
            xs = [x for x in (fwd(d, h) for d in sig) if x is not None]
            ep = [e["ret"][str(h)] for e in eps if e["ret"][str(h)] is not None]
            lvl["hold"][str(h)] = None if not xs else {
                "n": len(xs), "episodes": len(ep), "avg": round(st.mean(xs), 4), "median": round(st.median(xs), 4),
                "hit": round(sum(x > 0 for x in xs) / len(xs), 3), "min": round(min(xs), 4), "max": round(max(xs), 4),
                "excess": round(st.mean(xs) - out["baseline"][str(h)]["avg"], 4)}
        out["levels"].append(lvl)
    return out


def main():
    price, good = series()
    today = dt.date.today()
    k_values = [7, 6, 5, 4, 3]
    res = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "indicators": NAMES, "holds": HOLDS,
           "coverage": {k: [min(v), max(v)] for k, v in good.items() if v},
           "windows": {"5y": evaluate(price, good, iso(today.replace(year=today.year - 5)), k_values),
                       "all": evaluate(price, good, "2018-02-01", k_values)}}
    OUT.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    for w, r in res["windows"].items():
        print(f"== {w}: {r['first']} .. {r['last']} ({r['days']} Tage)")
        print("   Basis  " + "  ".join(f"{h}T {r['baseline'][str(h)]['avg']:+.1%}/{r['baseline'][str(h)]['hit']:.0%}" for h in HOLDS))
        for l in r["levels"]:
            print(f"   >= {l['k']}: {l['signal_days']:4} Tage, {len(l['episodes']):3} Phasen  " + "  ".join(
                f"{h}T " + (f"{x['avg']:+.1%}/{x['hit']:.0%} (n {x['n']}, Ph {x['episodes']})" if (x := l['hold'][str(h)]) else "–") for h in HOLDS))


if __name__ == "__main__":
    main()
