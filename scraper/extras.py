#!/usr/bin/env python3
"""Additional data sets:

  sectors     SIC industry code of every traded company (SEC submissions), mapped to sectors
  committees  committee membership of Congress (unitedstates/congress-legislators); a Congress
              trade is flagged when the member sits on a committee that oversees the sector
  shorts      FINRA consolidated short interest (latest settlement date)
  bafin       directors' dealings of German issuers (BaFin, Art. 19 MAR), last 120 days
  heatmap     net buying per sector by Congress, insiders and the observed investors

Output: data/sectors.json, data/shorts.json, data/bafin.json; Congress trades in
data/trades.json get the fields "sector" and "conflict".
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import institutions as inst  # noqa: E402
import performance  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE = DATA / "cache"
LEG = "https://raw.githubusercontent.com/unitedstates/congress-legislators/gh-pages/"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(name, default=None):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


# =========================================================================== sectors from SIC codes
def sector_of(sic):
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return "Sonstige"
    if s in (1311, 1381, 1382, 1389, 2911, 2990, 5171, 5172) or 4610 <= s <= 4619:
        return "Öl & Gas"
    if 3480 <= s <= 3489 or 3720 <= s <= 3729 or 3760 <= s <= 3769 or s in (3795, 3812):
        return "Rüstung & Luftfahrt"
    if 2830 <= s <= 2836 or 3841 <= s <= 3851 or 8000 <= s <= 8099 or s == 5122:
        return "Gesundheit"
    if 3570 <= s <= 3579 or 3660 <= s <= 3679 or 7370 <= s <= 7379 or s == 3825:
        return "Technologie"
    if 4800 <= s <= 4899 or 2710 <= s <= 2741 or 7810 <= s <= 7841:
        return "Telekom & Medien"
    if 4900 <= s <= 4999:
        return "Versorger"
    if 6000 <= s <= 6499 or 6700 <= s <= 6797 or 6799 <= s <= 6799:
        return "Finanzen"
    if 6500 <= s <= 6599 or s == 6798:
        return "Immobilien"
    if 100 <= s <= 999:
        return "Landwirtschaft"
    if 2000 <= s <= 2199:
        return "Nahrungsmittel"
    if 1000 <= s <= 1499 or 3300 <= s <= 3399:
        return "Rohstoffe & Metalle"
    if 1500 <= s <= 1799 or 3240 <= s <= 3299:
        return "Bau"
    if 3710 <= s <= 3716 or s == 5500:
        return "Automobil"
    if 4000 <= s <= 4799:
        return "Transport"
    if 5000 <= s <= 5999:
        return "Handel & Konsum"
    if 2800 <= s <= 2899:
        return "Chemie"
    if 2000 <= s <= 3999:
        return "Industrie"
    if 7000 <= s <= 8999:
        return "Dienstleistungen"
    return "Sonstige"


def sector_map(tickers):
    """ticker -> {"sic", "sector"} cached in data/cache/sic.json."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / "sic.json"
    cache = json.loads(cf.read_text()) if cf.exists() else {}
    todo = [t for t in dict.fromkeys(tickers) if t and t not in cache]
    if todo:
        r = inst.sec_get("https://www.sec.gov/files/company_tickers.json")
        cik = {v["ticker"].upper(): v["cik_str"] for v in r.json().values()} if r else {}
        log(f"SIC: {len(todo)} new tickers")
        for i, t in enumerate(todo, 1):
            c = cik.get(t) or cik.get(t.replace(".", "-"))
            if not c:
                cache[t] = {"sic": None, "sector": "Sonstige"}
                continue
            sub = inst.sec_get(f"https://data.sec.gov/submissions/CIK{c:010d}.json")
            sic = sub.json().get("sic") if sub else None
            cache[t] = {"sic": sic, "sector": sector_of(sic)}
            if i % 200 == 0:
                log(f"  {i}/{len(todo)}")
                cf.write_text(json.dumps(cache, separators=(",", ":")))
        cf.write_text(json.dumps(cache, separators=(",", ":")))
    return cache


# =========================================================================== committees
COMMITTEE_SECTORS = {
    "HSAG": ["Landwirtschaft", "Nahrungsmittel"], "SSAF": ["Landwirtschaft", "Nahrungsmittel"],
    "HSAS": ["Rüstung & Luftfahrt"], "SSAS": ["Rüstung & Luftfahrt"],
    "HSBA": ["Finanzen", "Immobilien"], "SSBK": ["Finanzen", "Immobilien"],
    "HSIF": ["Gesundheit", "Öl & Gas", "Versorger", "Telekom & Medien", "Technologie"],
    "HSPW": ["Transport", "Bau"], "SSEV": ["Bau", "Versorger"],
    "HSSY": ["Technologie", "Rüstung & Luftfahrt"], "HSII": ["Öl & Gas", "Rohstoffe & Metalle"],
    "HSHM": ["Rüstung & Luftfahrt"], "SSGA": ["Rüstung & Luftfahrt"],
    "HLIG": ["Rüstung & Luftfahrt"], "SLIN": ["Rüstung & Luftfahrt"],
    "HSVR": ["Gesundheit"], "SSVA": ["Gesundheit"], "HSWM": ["Gesundheit"], "SSFI": ["Gesundheit"],
    "SSHR": ["Gesundheit"], "SSCM": ["Telekom & Medien", "Technologie", "Transport"],
    "SSEG": ["Öl & Gas", "Versorger", "Rohstoffe & Metalle"],
}
COMMITTEE_DE = {
    "HSAG": "Landwirtschaftsausschuss", "SSAF": "Landwirtschaftsausschuss", "HSAS": "Verteidigungsausschuss",
    "SSAS": "Verteidigungsausschuss", "HSBA": "Finanzdienstleistungsausschuss", "SSBK": "Bankenausschuss",
    "HSIF": "Ausschuss für Energie und Handel", "HSPW": "Verkehrs- und Infrastrukturausschuss",
    "SSEV": "Umwelt- und Bauausschuss", "HSSY": "Ausschuss für Wissenschaft, Raumfahrt und Technologie",
    "HSII": "Ausschuss für natürliche Ressourcen", "HSHM": "Heimatschutzausschuss", "SSGA": "Heimatschutzausschuss",
    "HLIG": "Geheimdienstausschuss", "SLIN": "Geheimdienstausschuss", "HSVR": "Veteranenausschuss",
    "SSVA": "Veteranenausschuss", "HSWM": "Ausschuss für Steuern und Haushalt (Ways and Means)",
    "SSFI": "Finanzausschuss", "SSHR": "Gesundheits- und Bildungsausschuss (HELP)",
    "SSCM": "Handels-, Wissenschafts- und Verkehrsausschuss", "SSEG": "Energieausschuss",
}


def committees():
    mem = requests.get(LEG + "committee-membership-current.json", timeout=60).json()
    by_member = defaultdict(list)
    for cid, people in mem.items():
        if len(cid) != 4 or cid not in COMMITTEE_SECTORS:
            continue
        for p in people:
            if p.get("bioguide"):
                by_member[p["bioguide"]].append({"id": cid, "name": COMMITTEE_DE[cid], "title": p.get("title") or "",
                                                 "sectors": COMMITTEE_SECTORS[cid]})
    return by_member


# =========================================================================== FINRA short interest
def shorts(tickers):
    url = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
    h = {"Accept": "application/json"}
    latest = None  # the API cannot sort by date, so step back day by day until a settlement date has data
    for back in range(0, 45):
        day = (dt.date.today() - dt.timedelta(days=back)).isoformat()
        r = requests.post(url, headers=h, timeout=60, json={
            "limit": 1, "fields": ["symbolCode"],
            "compareFilters": [{"compareType": "EQUAL", "fieldName": "settlementDate", "fieldValue": day}]})
        if r.status_code == 200 and r.text.strip().startswith("["):
            latest = day
            break
    if not latest:
        raise RuntimeError("no FINRA settlement date in the last 45 days")
    want = set(tickers)
    out, offset = {}, 0
    while True:
        r = requests.post(url, headers=h, timeout=90, json={
            "limit": 5000, "offset": offset,
            "compareFilters": [{"compareType": "EQUAL", "fieldName": "settlementDate", "fieldValue": latest}]})
        rows = r.json() if r.status_code == 200 and r.text.strip() else []
        for x in rows:
            t = (x.get("symbolCode") or "").upper()
            if t in want:
                out[t] = {"short": x.get("currentShortPositionQuantity"), "dtc": x.get("daysToCoverQuantity"),
                          "change": (x.get("changePercent") or 0) / 100, "adv": x.get("averageDailyVolumeQuantity")}
        if len(rows) < 5000:
            break
        offset += 5000
        time.sleep(0.5)
    log(f"FINRA short interest {latest}: {len(out)} tickers")
    return {"settlement": latest, "data": out}


# =========================================================================== BaFin directors' dealings
BAFIN = "https://portal.mvp.bafin.de/database/DealingsInfo/"


def num(s):
    s = (s or "").replace("EUR", "").replace(".", "").replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def de_date(s):
    try:
        return dt.datetime.strptime(s.strip()[:10], "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None


def bafin(days=120):
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; kongress-trades; personal non-commercial use)"
    von = (dt.date.today() - dt.timedelta(days=days)).strftime("%d.%m.%Y")
    bis = dt.date.today().strftime("%d.%m.%Y")
    form = {"emittentIsin": "", "emittentName": "", "meldepflichtigerName": "", "zeitraum": "3",
            "zeitraumVon": von, "zeitraumBis": bis, "emittentButton": "Suche Emittent"}
    s.get(BAFIN, timeout=60)
    s.post(BAFIN + "sucheForm.do", data=form, timeout=90)
    r = s.get(BAFIN + "sucheForm.do", params={**form, "d-4000784-e": "1", "6578706f7274": "1"}, timeout=120)
    raw = r.content.decode("utf-8-sig", errors="replace")
    rows = list(csv.DictReader(io.StringIO(raw), delimiter=";"))
    agg = {}
    for x in rows:
        typ = (x.get("Art des Geschäfts") or "").strip()
        if typ not in ("Kauf", "Verkauf") or "Aktie" not in (x.get("Art des Instruments") or ""):
            continue
        vol = num(x.get("Aggregiertes Volumen"))
        if vol <= 0:
            continue
        k = (x["ISIN"], x["Meldepflichtiger"], x["Datum des Geschäfts"], typ)
        a = agg.setdefault(k, {"issuer": x["Emittent"].strip(), "isin": x["ISIN"].strip(), "owner": x["Meldepflichtiger"].strip(),
                               "role": x["Position / Status"].strip(), "type": typ, "date": de_date(x["Datum des Geschäfts"]),
                               "filed": de_date(x["Mitteilungsdatum"]), "value": 0.0, "price": num(x["Durchschnittspreis"]),
                               "currency": "EUR"})
        a["value"] += vol
    trades = [a for a in agg.values() if a["date"] and a["value"] >= 20000]
    # ISIN -> Xetra ticker via OpenFIGI, then the return since the trade from Yahoo (.DE)
    cache = load("isin_map.json", {})
    todo = [i for i in dict.fromkeys(t["isin"] for t in trades) if i not in cache]
    for i in range(0, len(todo), 10):
        chunk = todo[i:i + 10]
        try:
            rr = requests.post("https://api.openfigi.com/v3/mapping", timeout=60,
                               json=[{"idType": "ID_ISIN", "idValue": c, "exchCode": "GY"} for c in chunk])
        except requests.RequestException:
            break
        if rr.status_code == 429:
            time.sleep(30)
            continue
        for c, res in zip(chunk, rr.json() if rr.ok else []):
            d = (res.get("data") or [{}])[0]
            cache[c] = (d.get("ticker") or "").replace("/", ".")
        time.sleep(2.6)
    save("isin_map.json", cache)
    hist = {}
    for t in trades:
        tk = cache.get(t["isin"])
        t["ticker"] = tk or ""
        if not tk:
            continue
        sym = tk + ".DE"
        if sym not in hist:
            hist[sym] = performance.history(sym)
            time.sleep(0.1)
        h = hist[sym]
        p0 = performance.price_on(h, t["date"]) if h else None
        if p0 and t["price"] > 0 and not (0.2 < t["price"] / p0 < 5):
            p0 = None
        t["since"] = round((h[1][-1] / p0 - 1) * (1 if t["type"] == "Kauf" else -1), 5) if p0 else None
    trades.sort(key=lambda t: (t["filed"] or "", t["value"]), reverse=True)
    log(f"BaFin: {len(rows)} notifications, {len(trades)} share trades")
    return {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "since": von, "trades": trades}


# =========================================================================== main
def main():
    today = dt.date.today()
    db = load("trades.json")
    ins = load("insiders.json", {"trades": []})
    institutions = load("institutions.json", {"investors": []})
    sig = load("signals.json", {"buys": [], "warnings": []})

    cut_year = (today - dt.timedelta(days=365)).isoformat()
    tickers = {t["ticker"] for t in db["trades"] if t.get("ticker") and (t.get("filed") or "") >= cut_year}
    tickers |= {t["ticker"] for t in ins["trades"] if t.get("ticker")}
    for i in institutions["investors"]:
        tickers |= {h["ticker"] for h in i["holdings"] + i["exits"] if h.get("ticker")}
    tickers |= {p["ticker"] for p in sig["buys"] + sig["warnings"]}
    secs = sector_map(sorted(tickers))

    # committees and conflict flags on Congress trades
    try:
        by_member = committees()
    except Exception as e:  # noqa: BLE001
        log(f"committees failed: {e!r}")
        by_member = {}
    flagged = 0
    for t in db["trades"]:
        sec = secs.get(t.get("ticker") or "", {}).get("sector")
        t["sector"] = sec or ""
        t.pop("conflict", None)
        cs = by_member.get(t.get("bioguide") or "", [])
        hit = [c for c in cs if sec and sec in c["sectors"]]
        if hit and t.get("asset_type") in ("ST", "Stock", "OP", "Stock Option"):
            t["conflict"] = [{"committee": c["name"], "title": c["title"]} for c in hit]
            flagged += 1
    db["committees"] = {k: [{"name": c["name"], "title": c["title"], "sectors": c["sectors"]} for c in v] for k, v in by_member.items()}
    (DATA / "trades.json").write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")))
    log(f"conflict flags: {flagged}")

    # heatmap: net buying per sector
    cut90 = (today - dt.timedelta(days=90)).isoformat()
    cut60 = (today - dt.timedelta(days=60)).isoformat()
    heat = defaultdict(lambda: defaultdict(lambda: {"buy": 0.0, "sell": 0.0, "n_buy": 0, "n_sell": 0}))
    for t in db["trades"]:
        if (t.get("filed") or "") < cut90 or not t.get("sector") or t.get("asset_type") not in ("ST", "Stock"):
            continue
        mid = ((t.get("amount_min") or 0) + (t.get("amount_max") or t.get("amount_min") or 0)) / 2
        side = "buy" if t["type"] == "Kauf" else "sell" if t["type"] in ("Verkauf", "Teilverkauf") else None
        if side:
            heat[t["sector"]]["Kongress"][side] += mid
            heat[t["sector"]]["Kongress"]["n_" + side] += 1
    for t in ins["trades"]:
        sec = secs.get(t.get("ticker") or "", {}).get("sector")
        if not sec or (t.get("date") or "") < cut60 or t.get("planned") or t.get("role") == "Großaktionär >10 %":
            continue  # planned sales and pure financial investors say little about expectations
        side = "sell" if t.get("type") == "Verkauf" else "buy"
        heat[sec]["Insider"][side] += t["value"]
        heat[sec]["Insider"]["n_" + side] += 1
    for i in institutions["investors"]:
        if i["key"] in ("jpmorgan", "renaissance"):
            continue
        for h in i["holdings"] + i["exits"]:
            sec = secs.get(h.get("ticker") or "", {}).get("sector")
            if not sec or h.get("put_call"):
                continue
            ch = h.get("change")
            if h["status"] == "Neu":
                heat[sec]["Investoren"]["buy"] += h["value"]
                heat[sec]["Investoren"]["n_buy"] += 1
            elif h["status"] == "Verkauft":
                heat[sec]["Investoren"]["sell"] += h["value"]
                heat[sec]["Investoren"]["n_sell"] += 1
            elif ch:
                delta = abs(h["value"] - h["value"] / (1 + ch)) if ch > -1 else h["value"]
                side = "buy" if ch > 0 else "sell"
                heat[sec]["Investoren"][side] += delta
                heat[sec]["Investoren"]["n_" + side] += 1
    sectors = sorted(heat, key=lambda s: -sum(v["buy"] + v["sell"] for v in heat[s].values()))
    save("sectors.json", {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                          "windows": {"Kongress": cut90, "Insider": cut60, "Investoren": max((i["period"] for i in institutions["investors"]), default="")},
                          "heat": {s: heat[s] for s in sectors if s != "Sonstige"},
                          "tickers": {t: v["sector"] for t, v in secs.items() if v["sector"] != "Sonstige"}})

    # FINRA short interest for all relevant tickers
    try:
        save("shorts.json", shorts(tickers))
    except Exception as e:  # noqa: BLE001
        log(f"FINRA failed: {e!r}")

    # BaFin directors' dealings
    try:
        save("bafin.json", bafin())
    except Exception as e:  # noqa: BLE001
        log(f"BaFin failed: {e!r}")


if __name__ == "__main__":
    main()
