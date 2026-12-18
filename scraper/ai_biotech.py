"""KI Biotech watchlist.

Combines a hand researched qualitative part (scraper/ai_biotech_research.json) with fresh data:
  Kurse         Yahoo chart API, one request per company with a pause of 1.5 s
  Börsenwert    api.nasdaq.com (US listings and ADRs)
  Barmittel     SEC companyfacts (us-gaap or ifrs-full), latest balance sheet
  Geldverbrauch operating cash flow of the last twelve months from the same filings
  Börsenplätze  OpenFIGI mapping by ISIN (German venues)
  Trade Republic  only a yes/unknown flag derived from the local LS Exchange cache, never the list itself
  Insiderkäufe  data/insiders.json, own purchases of at least 100,000 $ in the last 95 days

Score from 0 to 100: research 60 (KI, Daten, Partner, Reife), finances 25, signals 15.
Output: data/ai_biotech.json
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ta  # noqa: E402
from company_info import VENUES, ORDER  # noqa: E402
from institutions import sec_get  # noqa: E402
from paper_model import nasdaq_cap  # noqa: E402

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "data"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
CASH_US = ["CashAndCashEquivalentsAtCarryingValue", "ShortTermInvestments", "MarketableSecuritiesCurrent",
           "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "ShortTermInvestmentsAndMarketableSecurities",
           "MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", "LongTermInvestments",
           "AvailableForSaleSecuritiesDebtSecurities", "MarketableSecurities"]
CUR_PARTS = CASH_US[1:5]
NONCUR_PARTS = CASH_US[5:8]
TOTALS = CASH_US[8:]
CASH_IFRS = ["CashAndCashEquivalents", "CurrentInvestments", "OtherCurrentFinancialAssets"]
OCF = {"us-gaap": "NetCashProvidedByUsedInOperatingActivities", "ifrs-full": "CashFlowsFromUsedInOperatingActivities"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def closes(symbol):
    """Daily closes of the last two years; works for young listings with only a few weeks of history."""
    for host in ("query1", "query2"):
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                             params={"range": "2y", "interval": "1d"}, headers=UA, timeout=30)
        except requests.RequestException:
            continue
        finally:
            time.sleep(1.5)
        if not r.ok:
            continue
        res = ((r.json().get("chart") or {}).get("result") or [None])[0]
        if not res:
            return None
        xs = [c for c in (res["indicators"]["quote"][0].get("close") or []) if c]
        return {"closes": xs, "currency": res["meta"].get("currency"), "date": dt.datetime.fromtimestamp(
            res["meta"].get("regularMarketTime") or time.time(), dt.timezone.utc).date().isoformat()} if xs else None
    return None


_fx = {"USD": 1.0}


def fx(cur):
    if cur not in _fx:
        q = closes(f"{cur}USD=X")
        _fx[cur] = q["closes"][-1] if q else None
    return _fx[cur]


def ciks():
    try:
        d = sec_get("https://www.sec.gov/files/company_tickers.json").json()
        return {v["ticker"]: v["cik_str"] for v in d.values()}
    except Exception as e:  # noqa: BLE001
        log("SEC tickers failed", e)
        return {}


def facts_of(cik):
    try:
        return sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json").json().get("facts", {})
    except Exception as e:  # noqa: BLE001
        log("companyfacts failed", cik, e)
        return {}


def units_of(node):
    for u, rows in (node or {}).get("units", {}).items():
        return u, rows
    return None, []


def cash_and_burn(facts):
    """Latest cash plus short term investments and the operating cash flow of the last twelve months, in USD."""
    for ns, tags in (("us-gaap", CASH_US), ("ifrs-full", CASH_IFRS)):
        g = facts.get(ns) or {}
        if not any(t in g for t in tags):
            continue
        per_end, cur = {}, None
        for t in tags:
            u, rows = units_of(g.get(t))
            if not rows:
                continue
            cur = cur or u
            latest = {}
            for r in rows:
                if u == cur and r.get("form", "").startswith(("10-", "20-", "40-", "6-K")):
                    latest[r["end"]] = r["val"]
            for end, v in latest.items():
                per_end.setdefault(end, {})[t] = v
        if not per_end:
            continue
        end = max(e for e, d in per_end.items() if tags[0] in d) if any(tags[0] in d for d in per_end.values()) else max(per_end)
        d = per_end[end]
        if ns == "us-gaap":  # investments are reported as parts and as totals; take the larger view, never both
            parts = sum(d.get(t, 0) for t in CUR_PARTS) + sum(d.get(t, 0) for t in NONCUR_PARTS)
            cash = d.get(tags[0], 0) + max(parts, max((d.get(t, 0) for t in TOTALS), default=0))
        else:
            cash = sum(d.values())
        # operating cash flow: last full year plus the year to date change
        u, rows = units_of(g.get(OCF[ns]))
        burn = None
        if rows:
            def dur(r):
                return (dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(r["start"])).days if r.get("start") else 0
            fy = [r for r in rows if 350 <= dur(r) <= 380]
            ytd_only = [r for r in rows if 80 <= dur(r) < 350]
            if not fy and ytd_only:  # young listing without a full fiscal year: annualise the longest recent period
                y = max(ytd_only, key=lambda r: (r["end"], dur(r)))
                burn = y["val"] * 365 / dur(y)
            if fy:
                last = max(fy, key=lambda r: r["end"])
                burn = last["val"]
                ytd = [r for r in rows if 80 <= dur(r) < 350 and r["end"] > last["end"]]
                if ytd:
                    cur_ytd = max(ytd, key=lambda r: (r["end"], dur(r)))
                    prev_end = (dt.date.fromisoformat(cur_ytd["end"]) - dt.timedelta(days=365)).isoformat()
                    prev = [r for r in rows if abs(dur(r) - dur(cur_ytd)) < 10 and abs((dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(prev_end)).days) < 10]
                    if prev:
                        burn = last["val"] + cur_ytd["val"] - prev[0]["val"]
        rate = fx(cur) if cur else None
        if not rate:
            return None
        return {"cash": cash * rate, "ocf": burn * rate if burn is not None else None, "asof": end, "currency": cur}
    return None


def shares_out(facts):
    rows = ((facts.get("dei") or {}).get("EntityCommonStockSharesOutstanding") or {}).get("units", {}).get("shares", [])
    if not rows:  # fall back to the weighted share count of the latest quarter, which covers all share classes
        g = facts.get("us-gaap") or {}
        for t in ("CommonStockSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"):
            w = (g.get(t) or {}).get("units", {}).get("shares", [])
            if w:  # latest date, and among equal dates the shortest period (the quarter, not the year to date)
                return max(w, key=lambda r: (r["end"], -len(r.get("start") or ""), r.get("start") or "", r.get("filed", "")))["val"]
        return None
    end = max(r["end"] for r in rows)
    accn = max((r for r in rows if r["end"] == end), key=lambda r: r.get("filed", ""))["accn"]
    return sum(r["val"] for r in rows if r["end"] == end and r["accn"] == accn) or None  # several share classes add up


def figi_map(jobs):
    out = []
    for i in range(0, len(jobs), 10):
        chunk = jobs[i:i + 10]
        res = [{}] * len(chunk)
        for attempt in range(4):
            try:
                r = requests.post("https://api.openfigi.com/v3/mapping", json=chunk, timeout=60)
            except requests.RequestException:
                time.sleep(5)
                continue
            if r.status_code == 429:
                time.sleep(30)
                continue
            if r.ok:
                res = r.json()
            break
        out += res
        time.sleep(2.6)
    return out


def venues(isins):
    """German venues: ISIN to share class FIGI, then all listings of that share class."""
    first = figi_map([{"idType": "ID_ISIN", "idValue": i} for i in isins])
    sc = {}
    for i, d in zip(isins, first):
        for x in d.get("data") or []:
            if x.get("shareClassFIGI"):
                sc[i] = x["shareClassFIGI"]
                break
    keys = list(sc)
    second = figi_map([{"idType": "ID_BB_GLOBAL_SHARE_CLASS_LEVEL", "idValue": sc[i]} for i in keys])
    out = {}
    for i, d in zip(keys, second):
        seen = {}
        for x in (d.get("data") or []) + (first[isins.index(i)].get("data") or []):
            c = x.get("exchCode")
            if c in VENUES and c not in seen:
                seen[c] = x.get("ticker")
            if c == "GR" and "GR" not in seen:  # German composite: listed in Germany, venues not broken down
                seen["GR"] = x.get("ticker")
        out[i] = [{"venue": VENUES[c], "ticker": seen[c]} for c in ORDER if c in seen]
        if not out[i] and "GR" in seen:
            out[i] = [{"venue": "Deutschland", "ticker": seen["GR"]}]
    return out


def tr_isins():
    f = DATA / "cache" / "lsx" / "isins.txt"
    return set(f.read_text().split()) if f.exists() else None


def insider_buys(ticker, today):
    try:
        trades = json.loads((DATA / "insiders.json").read_text()).get("trades", [])
    except (OSError, ValueError):
        return []
    cut = (today - dt.timedelta(days=95)).isoformat()
    return [{"filed": t.get("filed"), "value": t.get("value"), "name": t.get("owner"), "role": t.get("role") or t.get("title")}
            for t in trades if t.get("ticker") == ticker and t.get("type") == "Kauf" and (t.get("value") or 0) >= 1e5 and (t.get("filed") or "") >= cut]


def finance_points(runway, ratio, ocf):
    if ocf is not None and ocf >= 0:
        p_run = 15
    elif runway is None:
        p_run = 5
    else:
        p_run = 15 if runway >= 3 else 12 if runway >= 2 else 7 if runway >= 1 else 2
    p_cash = 4 if ratio is None else 10 if ratio >= 1 else 7 if ratio >= 0.5 else 4 if ratio >= 0.25 else 1
    return p_run, p_cash


def tier(score):
    return "stark" if score >= 70 else "solide" if score >= 55 else "spekulativ" if score >= 40 else "sehr spekulativ"


def main():
    research = json.loads((ROOT / "ai_biotech_research.json").read_text())
    today = dt.date.today()
    cik = ciks()
    trs = tr_isins()
    ven = venues([c["isin"] for c in research["companies"] if c.get("isin")])
    out = []
    for c in research["companies"]:
        log(c["ticker"])
        q = closes(c.get("yahoo") or c["ticker"])
        xs = q["closes"] if q else []
        tech = ta.technicals(xs) if len(xs) >= 60 else None
        cap = nasdaq_cap(c.get("nasdaq") or c["ticker"]) if not c["ticker"].endswith(".HK") else None
        fin = None
        sec_tk = c.get("nasdaq") or c["ticker"]
        facts = facts_of(cik[sec_tk]) if sec_tk in cik else {}
        if facts:
            fin = cash_and_burn(facts)
        if cap is None and facts and xs and not c.get("adr") and q.get("currency"):
            n, rate = shares_out(facts), fx(q["currency"])
            cap = n * xs[-1] * rate if n and rate else None
        if fin and fin["asof"] < (today - dt.timedelta(days=460)).isoformat():  # stale filing, e.g. after a US delisting
            c = {**c, "cash_note": f"Die letzten Finanzdaten bei der SEC stammen vom {dt.date.fromisoformat(fin['asof']).strftime('%d.%m.%Y')} und sind zu alt für die Wertung."}
            fin = None
        ocf = fin["ocf"] if fin else None
        runway = fin["cash"] / -ocf if fin and ocf is not None and ocf < 0 else None
        ratio = fin["cash"] / cap if fin and cap else None
        p_run, p_cash = finance_points(runway, ratio, ocf if fin else None)
        if not fin:
            p_run, p_cash = 5, 4
        sig = {"above_200": bool(tech and len(xs) >= 200 and tech["above_200"]),
               "pnf_buy": bool(tech and len(xs) >= 200 and (tech.get("pnf") or {}).get("signal") == "buy"),
               "insider": insider_buys(c["ticker"], today)}
        p_sig = 5 * sig["above_200"] + 5 * sig["pnf_buy"] + 5 * bool(sig["insider"])
        sc = c["scores"]
        parts = {"ki": sc["ki"], "daten": sc["daten"], "partner": sc["partner"], "reife": sc["reife"],
                 "reichweite": p_run, "barwert": p_cash, "signale": p_sig}
        total = sum(parts.values())
        price = xs[-1] if xs else None
        out.append({**{k: v for k, v in c.items() if k != "scores"}, "parts": parts, "score": total, "tier": tier(total),
                    "price": price, "currency": q["currency"] if q else None, "price_date": q["date"] if q else None,
                    "r1y": price / xs[-252] - 1 if len(xs) >= 252 else (price / xs[0] - 1 if xs else None),
                    "from_high": tech["from_high"] if tech else None, "history_days": len(xs),
                    "cap": cap, "cash": fin["cash"] if fin else None, "ocf": ocf, "cash_asof": fin["asof"] if fin else None,
                    "runway": runway, "cash_ratio": ratio, "signals": sig,
                    "venues_de": ven.get(c.get("isin"), []),
                    "trade_republic": (c.get("isin") in trs) if trs is not None and c.get("isin") in trs else None})
    out.sort(key=lambda x: -x["score"])
    (DATA / "ai_biotech.json").write_text(json.dumps({"updated": today.isoformat(), "stand": research["stand"], "note": research.get("note"),
                                                     "companies": out, "excluded": research.get("excluded", [])}, ensure_ascii=False, separators=(",", ":")))
    log("ok", len(out))


if __name__ == "__main__":
    main()
