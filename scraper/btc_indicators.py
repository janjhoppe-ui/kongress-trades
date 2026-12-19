#!/usr/bin/env python3
"""Bitcoin valuation and sentiment indicators from free sources (no API keys).

  mvrv_z      MVRV Z score: (market cap - realized cap) / standard deviation of the market cap
              (expanding window since 2011). Coin Metrics community API (CapMVRVCur, CapMrktCurUSD).
  nupl        Net unrealized profit or loss = 1 - 1 / MVRV. Coin Metrics.
  mayer       Mayer multiple = price / 200 day average. Coin Metrics PriceUSD.
  funding     Funding rate of the Deribit BTC perpetual, 7 day average, annualized.
  basis       Annualized premium of the nearest Deribit future with at least 30 days to expiry.
  hash        Hash ribbons: 30 day vs 60 day average of the hash rate (mempool.space, blockchain.com).
  stable      Total supply of US dollar stablecoins and its 30 and 90 day change (DefiLlama).
  fng         Crypto Fear and Greed Index (alternative.me).

Every indicator gets a tone: good (historically a calm or cheap phase), neutral, warn, bad
(historically an overheated phase). The thresholds are the commonly used ones and were not fitted.
Output: data/btc_indicators.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
import time
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "btc_indicators.json"
S = requests.Session()
S.headers["User-Agent"] = "KongressTrades/1.0 (private research site)"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, params=None, tries=3):
    for i in range(tries):
        try:
            r = S.get(url, params=params, timeout=60)
            if r.ok:
                return r.json()
            log("HTTP", r.status_code, url)
        except (requests.RequestException, ValueError) as e:
            log("error", url, e)
        time.sleep(3 * (i + 1))
    return None


def day(ts):
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).date().isoformat()


def thin(rows, years=4, step=7):
    """Keep one point per `step` days over the last `years` years, always including the last point."""
    if not rows:
        return []
    cut = (dt.date.fromisoformat(rows[-1][0]) - dt.timedelta(days=int(365.25 * years))).isoformat()
    r = [x for x in rows if x[0] >= cut]
    out = r[::step]
    if out[-1] != r[-1]:
        out.append(r[-1])
    return [[d, round(v, 6)] for d, v in out]


def sma(xs, n):
    out, s = [], 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def tone_by(v, bands):
    """bands: list of (upper limit, tone, label); the last entry has limit None."""
    for lim, tone, label in bands:
        if lim is None or v < lim:
            return tone, label
    return bands[-1][1], bands[-1][2]


# ---------------------------------------------------------------- Coin Metrics
def coinmetrics():
    rows, token = [], None
    params = {"assets": "btc", "metrics": "CapMVRVCur,CapMrktCurUSD,PriceUSD", "frequency": "1d",
              "start_time": "2010-07-18", "page_size": 10000}
    for _ in range(5):
        if token:
            params["next_page_token"] = token
        d = get("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics", params)
        if not d:
            break
        for x in d.get("data", []):
            if x.get("PriceUSD"):
                rows.append((x["time"][:10], float(x["PriceUSD"]), float(x.get("CapMrktCurUSD") or 0), float(x.get("CapMVRVCur") or 0)))
        token = d.get("next_page_token")
        if not token:
            break
    return rows


def valuation(rows):
    out = {}
    # Mayer multiple
    px = [r[1] for r in rows]
    ma = sma(px, 200)
    mayer = [(rows[i][0], px[i] / ma[i]) for i in range(len(rows)) if ma[i]]
    v = mayer[-1][1]
    tone, label = tone_by(v, [(0.8, "good", "günstig"), (1.5, "neutral", "normal"), (2.4, "warn", "erhöht"), (None, "bad", "überhitzt")])
    out["mayer"] = {"name": "Mayer Multiple", "value": round(v, 3), "display": f"{v:.2f}".replace(".", ","), "tone": tone, "label": label,
                    "lines": [0.8, 1.5, 2.4], "history": thin(mayer),
                    "text": "Kurs geteilt durch den Durchschnitt der letzten 200 Tage. Unter 0,8 war Bitcoin historisch günstig, über 2,4 überhitzt."}
    # MVRV Z score and NUPL
    mv = [(d, mc, m) for d, _, mc, m in rows if mc > 0 and m > 0 and d >= "2011-01-01"]
    z, n, mean, m2 = [], 0, 0.0, 0.0
    for d, mc, m in mv:
        n += 1
        delta = mc - mean
        mean += delta / n
        m2 += delta * (mc - mean)
        sd = (m2 / (n - 1)) ** 0.5 if n > 1 else 0
        if sd > 0 and n > 365:
            z.append((d, (mc - mc / m) / sd))
    v = z[-1][1]
    tone, label = tone_by(v, [(0, "good", "günstig"), (3, "neutral", "normal"), (6, "warn", "erhöht"), (None, "bad", "überhitzt")])
    out["mvrv_z"] = {"name": "MVRV Z Score", "value": round(v, 3), "display": f"{v:.2f}".replace(".", ","), "tone": tone, "label": label,
                     "lines": [0, 3, 6], "history": thin(z), "mvrv": round(mv[-1][2], 3),
                     "text": "Abstand zwischen Marktwert und realisiertem Wert, also dem Preis, zu dem jede Münze zuletzt bewegt wurde, in Standardabweichungen. "
                             "Unter 0 lagen bisher die Zyklustiefs, über 6 bis 7 die Zyklushochs."}
    nupl = [(d, 1 - 1 / m) for d, mc, m in mv]
    v = nupl[-1][1]
    tone, label = tone_by(v, [(0, "good", "Kapitulation"), (0.25, "good", "Hoffnung und Angst"), (0.5, "neutral", "Optimismus"),
                              (0.75, "warn", "Gier"), (None, "bad", "Euphorie")])
    out["nupl"] = {"name": "NUPL", "value": round(v, 4), "display": f"{v * 100:.0f} %".replace(".", ","), "tone": tone, "label": label,
                   "lines": [0, 0.25, 0.5, 0.75], "history": thin(nupl), "pct": True,
                   "text": "Anteil des Marktwerts, der aus nicht realisierten Buchgewinnen besteht. Unter null sitzen die Halter im Schnitt auf Verlusten, "
                           "über 75 % herrschte bisher Euphorie."}
    # trend signals as tested in scraper/literature_test.py (time series momentum)
    if len(px) > 366:
        out["_trend"] = {"r365": round(px[-1] / px[-366] - 1, 4), "sma200": round(ma[-1]), "B1": px[-1] > px[-366], "B2": px[-1] > ma[-1]}
    out["_price"] = rows[-1][1]
    out["_asof"] = rows[-1][0]
    return out


# ---------------------------------------------------------------- Deribit
def derivatives():
    out = {}
    now = int(time.time() * 1000)
    hours = []
    start = now - 400 * 86400 * 1000
    while start < now:
        end = min(now, start + 30 * 86400 * 1000)
        d = get("https://www.deribit.com/api/v2/public/get_funding_rate_history",
                {"instrument_name": "BTC-PERPETUAL", "start_timestamp": start, "end_timestamp": end})
        hours += (d or {}).get("result", [])
        start = end
        time.sleep(0.3)
    if hours:
        by_day = {}
        for h in hours:
            by_day.setdefault(day(h["timestamp"] / 1000), []).append(h["interest_1h"])
        daily = sorted((k, st.mean(v) * 24 * 365) for k, v in by_day.items())
        week = [(daily[i][0], st.mean(x[1] for x in daily[max(0, i - 6):i + 1])) for i in range(len(daily))]
        v = week[-1][1]
        tone, label = tone_by(v, [(0, "good", "Pessimismus"), (0.10, "neutral", "normal"), (0.30, "warn", "erhöht"), (None, "bad", "überhitzt")])
        out["funding"] = {"name": "Funding Rate", "value": round(v, 4), "display": f"{v * 100:+.1f}".replace(".", ",") + " % p. a.", "tone": tone, "label": label,
                          "lines": [0, 0.10, 0.30], "history": thin(week, years=1, step=3), "pct": True,
                          "text": "Gebühr, die Käufer mit Hebel an Verkäufer zahlen, Durchschnitt der letzten 7 Tage aufs Jahr gerechnet (Deribit). "
                                  "Negative Werte zeigen Pessimismus, über 30 % ist der Markt stark gehebelt und anfällig für Rücksetzer."}
    d = get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency", {"currency": "BTC", "kind": "future"})
    best = None
    for x in (d or {}).get("result", []):
        name = x.get("instrument_name", "")
        if "PERPETUAL" in name or not x.get("mark_price") or not x.get("estimated_delivery_price"):
            continue
        try:
            exp = dt.datetime.strptime(name.split("-")[1], "%d%b%y").date()
        except ValueError:
            continue
        days = (exp - dt.date.today()).days
        if days >= 30 and (best is None or days < best[0]):
            best = (days, name, x["mark_price"] / x["estimated_delivery_price"] - 1)
    if best:
        days, name, prem = best
        v = prem * 365 / days
        tone, label = tone_by(v, [(0.03, "good", "niedrig"), (0.12, "neutral", "normal"), (0.25, "warn", "erhöht"), (None, "bad", "überhitzt")])
        old = json.loads(OUT.read_text()).get("indicators", {}).get("basis", {}).get("history", []) if OUT.exists() else []
        hist = [h for h in old if h[0] != dt.date.today().isoformat()] + [[dt.date.today().isoformat(), round(v, 5)]]
        out["basis"] = {"name": "Terminaufschlag", "value": round(v, 4), "display": f"{v * 100:+.1f}".replace(".", ",") + " % p. a.", "tone": tone, "label": label,
                        "lines": [0.03, 0.12, 0.25], "history": hist[-400:], "pct": True, "contract": name, "days": days,
                        "text": f"Aufschlag des Terminkontrakts {name} mit {days} Tagen Laufzeit auf den Kassakurs, aufs Jahr gerechnet. "
                                "Über 25 % zahlen Käufer sehr viel für Hebel, unter 3 % ist die Stimmung kühl. Der Verlauf wird ab heute täglich gesammelt."}
    return out


# ---------------------------------------------------------------- hash ribbons
def hash_ribbons():
    d = get("https://mempool.space/api/v1/mining/hashrate/all")
    rows = [(day(x["timestamp"]), x["avgHashrate"]) for x in (d or {}).get("hashrates", []) if x.get("avgHashrate")]
    if len(rows) < 400:
        d = get("https://api.blockchain.info/charts/hash-rate", {"timespan": "all", "format": "json", "sampled": "false"})
        rows = [(day(x["x"]), x["y"]) for x in (d or {}).get("values", []) if x.get("y")]
    if len(rows) < 400:
        return {}
    dedup = {}
    for k, v in rows:
        dedup[k] = v
    rows = sorted(dedup.items())
    hr = [v for _, v in rows]
    a30, a60 = sma(hr, 30), sma(hr, 60)
    ratio = [(rows[i][0], a30[i] / a60[i]) for i in range(len(rows)) if a60[i]]
    below = [r < 1 for _, r in ratio]
    # last capitulation end (cross back above after being below)
    last_cross = None
    for i in range(1, len(below)):
        if below[i - 1] and not below[i]:
            last_cross = ratio[i][0]
    today = dt.date.fromisoformat(ratio[-1][0])
    v = ratio[-1][1]
    if below[-1]:
        start = next((ratio[i][0] for i in range(len(below) - 1, -1, -1) if not below[i]), ratio[0][0])
        tone, label = "good", "Kapitulation der Miner"
        extra = f" Die aktuelle Phase läuft seit {dt.date.fromisoformat(start).strftime('%d.%m.%Y')}."
    elif last_cross and (today - dt.date.fromisoformat(last_cross)).days <= 45:
        tone, label = "good", "Erholung, Kaufsignal"
        extra = f" Die 30 Tage Linie ist am {dt.date.fromisoformat(last_cross).strftime('%d.%m.%Y')} wieder über die 60 Tage Linie gestiegen."
    else:
        tone, label = "neutral", "Miner stabil"
        extra = f" Die letzte Kapitulation endete am {dt.date.fromisoformat(last_cross).strftime('%d.%m.%Y')}." if last_cross else ""
    return {"hash": {"name": "Hash Ribbons", "value": round(v, 4), "display": f"{(v - 1) * 100:+.1f} %".replace(".", ","), "tone": tone, "label": label,
                     "lines": [1], "history": thin(ratio, years=3, step=5), "hashrate_eh": round(hr[-1] / 1e18, 1), "last_cross": last_cross,
                     "text": "Vergleich des 30 Tage Durchschnitts der Hashrate mit dem 60 Tage Durchschnitt. Fällt der kurze darunter, schalten Miner Geräte ab "
                             "und müssen oft Bitcoin verkaufen. Steigt er wieder darüber, endet der Druck, das galt bisher als gutes Kaufsignal." + extra}}


# ---------------------------------------------------------------- stablecoins
def stablecoins():
    d = get("https://stablecoins.llama.fi/stablecoincharts/all")
    rows = [(day(x["date"]), x["totalCirculatingUSD"].get("peggedUSD", 0)) for x in (d or []) if x.get("totalCirculatingUSD")]
    rows = [r for r in rows if r[1] > 0]
    if len(rows) < 120:
        return {}
    v = rows[-1][1]
    c30 = v / rows[-31][1] - 1
    c90 = v / rows[-91][1] - 1
    tone, label = tone_by(c30, [(-0.01, "bad", "Abfluss"), (0.005, "neutral", "seitwärts"), (0.02, "good", "wachsend"), (None, "good", "stark wachsend")])
    return {"stable": {"name": "Stablecoins", "value": round(v / 1e9, 1), "display": f"{v / 1e9:,.0f} Mrd. $".replace(",", "."), "tone": tone, "label": label,
                       "change_30d": round(c30, 4), "change_90d": round(c90, 4), "history": thin([(a, b / 1e9) for a, b in rows], years=3, step=7),
                       "text": "Gesamtmenge der an den US Dollar gekoppelten Stablecoins wie USDT und USDC. Wächst sie, liegt mehr Kaufkraft im Kryptomarkt bereit, "
                               "schrumpft sie, zieht Geld ab. Eingestuft wird die Veränderung der letzten 30 Tage."}}


# ---------------------------------------------------------------- fear and greed
def fear_greed():
    d = get("https://api.alternative.me/fng/", {"limit": 0})
    rows = sorted((day(x["timestamp"]), float(x["value"])) for x in (d or {}).get("data", []))
    if not rows:
        return {}
    v = rows[-1][1]
    tone, label = tone_by(v, [(25, "good", "extreme Angst"), (45, "good", "Angst"), (55, "neutral", "neutral"), (75, "warn", "Gier"), (None, "bad", "extreme Gier")])
    return {"fng": {"name": "Fear and Greed", "value": v, "display": f"{v:.0f} von 100", "tone": tone, "label": label,
                    "lines": [25, 45, 55, 75], "history": thin(rows, years=2, step=3),
                    "text": "Stimmungsindex aus Kursschwankung, Volumen, Social Media und Google Suchen (alternative.me). Er wird meist gegen die Masse gelesen. "
                            "Extreme Angst fiel oft mit günstigen Kursen zusammen, extreme Gier mit Hochs. Von allen Werten hier ist er am schwächsten belegt."}}


def main():
    ind, price, asof, trend = {}, None, None, None
    for name, fn in (("coinmetrics", lambda: valuation(coinmetrics())), ("deribit", derivatives), ("hash", hash_ribbons),
                     ("stable", stablecoins), ("fng", fear_greed)):
        try:
            r = fn()
            price, asof = r.pop("_price", price), r.pop("_asof", asof)
            trend = r.pop("_trend", trend)
            ind.update(r)
            log(name, "ok", list(r))
        except Exception as e:  # keep the other indicators if one source fails
            log(name, "failed", repr(e))
    if OUT.exists():  # keep yesterday's value of a source that failed today
        old = json.loads(OUT.read_text()).get("indicators", {})
        for k, v in old.items():
            ind.setdefault(k, v | {"stale": True})
    order = ["mvrv_z", "nupl", "mayer", "funding", "basis", "hash", "stable", "fng"]
    ind = {k: ind[k] for k in order if k in ind}
    count = {t: sum(1 for v in ind.values() if v["tone"] == t) for t in ("good", "neutral", "warn", "bad")}
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "asof": asof, "price": price, "count": count, "trend": trend, "indicators": ind}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    for k, v in ind.items():
        log(f"{k:8} {v['display']:>16}  {v['tone']:7} {v['label']}")


if __name__ == "__main__":
    main()
