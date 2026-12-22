#!/usr/bin/env python3
"""Institutional portfolios (13F), insider purchases (Form 4) and the President's
periodic transaction reports (OGE Form 278-T).

Sources
  SEC EDGAR   https://www.sec.gov, https://data.sec.gov  (needs a User-Agent with contact,
              set the environment variable SEC_USER_AGENT, e.g. "Name email@example.com")
  OpenFIGI    https://api.openfigi.com  (CUSIP -> ticker, free without key, rate limited)
  OGE         https://extapps2.oge.gov  (scanned PDFs, parsed best effort)

Output: data/institutions.json, data/insiders.json, data/trump.json
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import performance  # noqa: E402  (price history helper)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
UA = os.environ.get("SEC_USER_AGENT") or "KongressTrades research tool admin@kongress-trades.invalid"

sec = requests.Session()
sec.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
web = requests.Session()
web.headers["User-Agent"] = "Mozilla/5.0 (compatible; kongress-trades; personal non-commercial use)"

INVESTORS = [
    ("berkshire", "Berkshire Hathaway", "Warren Buffett · Greg Abel", 1067983),
    ("jpmorgan", "JPMorgan Chase", "Großbank, vor allem Kunden und Indexfonds", 19617),
    ("bridgewater", "Bridgewater Associates", "Ray Dalio (Gründer)", 1350694),
    ("pershing", "Pershing Square", "Bill Ackman", 1336528),
    ("scion", "Scion Asset Management", "Michael Burry", 1649339),
    ("appaloosa", "Appaloosa", "David Tepper", 1656456),
    ("duquesne", "Duquesne Family Office", "Stanley Druckenmiller", 1536411),
    ("baupost", "Baupost Group", "Seth Klarman", 1061768),
    ("thirdpoint", "Third Point", "Dan Loeb", 1040273),
    ("himalaya", "Himalaya Capital", "Li Lu", 1709323),
    ("renaissance", "Renaissance Technologies", "Quantfonds von Jim Simons", 1037389),
]
KEEP_TOP = 150       # largest positions kept per investor
KEEP_MOVES = 40      # largest new buys / full exits kept per investor
INSIDER_MIN_VALUE = 100_000
INSIDER_KEEP_DAYS = 120
INSIDER_BACKFILL_DAYS = 5


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(session, url, **kw):
    for attempt in range(5):
        try:
            r = session.get(url, timeout=90, **kw)
        except requests.RequestException as e:
            log(f"  {e} {url}")
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200:
            return r
        if r.status_code == 404:
            return None
        log(f"  HTTP {r.status_code} {url}")
        time.sleep(2 ** attempt + (5 if r.status_code in (403, 429) else 0))
    return None


_rate_lock = threading.Lock()
_last_call = [0.0]


def sec_get(url):
    with _rate_lock:  # SEC fair access: at most 10 requests per second across all threads
        wait = _last_call[0] + float(os.environ.get("SEC_MIN_INTERVAL", "0.115")) - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
    return get(sec, url)


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


# =========================================================================== 13F
def local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_infotable(xml_bytes):
    """Aggregate a 13F information table by CUSIP and put/call."""
    out = {}
    for _, el in ET.iterparse(io.BytesIO(xml_bytes)):
        if local(el.tag) != "infoTable":
            continue
        f = {}
        for c in el.iter():
            n = local(c.tag)
            if n in ("nameOfIssuer", "titleOfClass", "cusip", "value", "sshPrnamt", "putCall", "sshPrnamtType"):
                f[n] = (c.text or "").strip()
        el.clear()
        key = f.get("cusip", "").upper() + ("|" + f["putCall"] if f.get("putCall") else "")
        if not key:
            continue
        cur = out.setdefault(key, [f.get("nameOfIssuer", ""), f.get("titleOfClass", ""), 0, 0])
        cur[2] += float(f.get("value") or 0)
        cur[3] += float(f.get("sshPrnamt") or 0)
    return out


def fix_units(h):
    """Some managers still report values in thousands of dollars although the SEC switched
    to whole dollars in 2023. Detect that from the implied price per share."""
    prices = sorted(v[2] / v[3] for v in h.values() if v[3] > 0 and v[2] > 0)
    if prices and prices[len(prices) // 2] < 2:
        return {k: [v[0], v[1], v[2] * 1000, v[3]] for k, v in h.items()}
    return h


def thirteenf_notice(cik):
    """True if the newest 13F type filing is a 13F-NT notice (holdings reported by another manager)."""
    r = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    if not r:
        return None
    rec = r.json()["filings"]["recent"]
    for f, p in zip(rec["form"], rec["reportDate"]):
        if f.startswith("13F"):
            return p if f.startswith("13F-NT") else None
    return None


def thirteenf_filings(cik):
    r = sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    if not r:
        return []
    rec = r.json()["filings"]["recent"]
    rows = [dict(form=f, acc=a, filed=d, period=p) for f, a, d, p in
            zip(rec["form"], rec["accessionNumber"], rec["filingDate"], rec["reportDate"]) if f == "13F-HR"]
    by_period = {}
    for row in rows:  # newest first; keep the newest original filing per period
        by_period.setdefault(row["period"], row)
    return sorted(by_period.values(), key=lambda x: x["period"], reverse=True)


def holdings(cik, acc):
    """Parsed holdings for one filing, cached on disk by accession number."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / f"13f_{acc}.json"
    if cf.exists():
        return json.loads(cf.read_text())
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
    idx = sec_get(folder + "/index.json")
    if not idx:
        return None
    xmls = [i["name"] for i in idx.json()["directory"]["item"]
            if i["name"].lower().endswith(".xml") and i["name"] != "primary_doc.xml"]
    data = None
    for name in xmls:
        r = sec_get(f"{folder}/{name}")
        if r and (b"infoTable" in r.content[:20000] or b"informationTable" in r.content[:20000]):
            data = parse_infotable(r.content)
            break
    if data is None:
        return None
    cf.write_text(json.dumps(data, separators=(",", ":")))
    return data


def figi_map(cusips):
    """CUSIP -> ticker via OpenFIGI, cached in data/cusip_map.json."""
    cache = load("cusip_map.json", {})
    todo = [c for c in dict.fromkeys(cusips) if c not in cache]
    log(f"OpenFIGI: {len(todo)} new CUSIPs")
    for i in range(0, len(todo), 10):
        chunk = todo[i:i + 10]
        for attempt in range(4):
            try:
                r = requests.post("https://api.openfigi.com/v3/mapping", timeout=60,
                                  json=[{"idType": "ID_CUSIP", "idValue": c} for c in chunk])
            except requests.RequestException:
                time.sleep(5)
                continue
            if r.status_code == 429:
                time.sleep(30)
                continue
            break
        else:
            break
        if r.status_code != 200:
            log(f"  OpenFIGI HTTP {r.status_code}")
            break
        for c, res in zip(chunk, r.json()):
            ticker = ""
            items = res.get("data") or []
            us = [d for d in items if d.get("exchCode") == "US"] or items
            if us:
                ticker = us[0].get("ticker") or ""
            cache[c] = ticker.replace("/", ".")
        time.sleep(2.6)  # 25 requests per minute without API key
    save("cusip_map.json", cache)
    return cache


def fetch_13f():
    out = []
    all_cusips = []
    prepared = []
    for key, name, manager, cik in INVESTORS:
        filings = thirteenf_filings(cik)
        if not filings:
            log(f"13F {name}: no filings")
            continue
        cur_f = filings[0]
        prev_f = filings[1] if len(filings) > 1 else None
        cur = holdings(cik, cur_f["acc"])
        prev = holdings(cik, prev_f["acc"]) if prev_f else {}
        if cur is None:
            log(f"13F {name}: info table missing")
            continue
        prev = prev or {}
        cur, prev = fix_units(cur), fix_units(prev)
        total = sum(v[2] for v in cur.values())
        rows = []
        for k, (iss, cls_, val, sh) in cur.items():
            p = prev.get(k)
            psh = p[3] if p else 0
            if not p:
                status, chg = "Neu", None
            elif sh > psh * 1.005:
                status, chg = "Aufgestockt", sh / psh - 1 if psh else None
            elif sh < psh * 0.995:
                status, chg = "Reduziert", sh / psh - 1 if psh else None
            else:
                status, chg = "Unverändert", 0.0
            rows.append({"key": k, "cusip": k.split("|")[0], "put_call": k.split("|")[1] if "|" in k else "",
                         "issuer": iss, "class": cls_, "value": val, "shares": sh, "weight": val / total if total else 0,
                         "status": status, "change": chg})
        rows.sort(key=lambda r: -r["value"])
        top = rows[:KEEP_TOP]
        news = [r for r in rows[KEEP_TOP:] if r["status"] == "Neu"][:KEEP_MOVES]
        exits = sorted(([{"key": k, "cusip": k.split("|")[0], "put_call": k.split("|")[1] if "|" in k else "",
                          "issuer": v[0], "class": v[1], "value": v[2], "shares": v[3], "status": "Verkauft"}
                         for k, v in prev.items() if k not in cur]), key=lambda r: -r["value"])[:KEEP_MOVES]
        notice = thirteenf_notice(cik)
        prepared.append((key, name, manager, cik, cur_f, prev_f, total, len(cur), top + news, exits, notice))
        all_cusips += [r["cusip"] for r in top + news + exits]
        log(f"13F {name}: {cur_f['period']} {len(cur)} positions, {total / 1e9:.1f} bn $")
        # keep only the two newest cached filings of this investor
        keep = {cur_f["acc"]} | ({prev_f["acc"]} if prev_f else set())
        for f in filings[2:]:
            if f["acc"] not in keep:
                (CACHE / f"13f_{f['acc']}.json").unlink(missing_ok=True)

    tickers = figi_map(all_cusips)
    # performance of current holdings since the quarter end
    price_cache = {}

    def since(ticker, day):
        if not ticker:
            return None
        sym = performance.yahoo_symbol(ticker)
        if sym not in price_cache:
            price_cache[sym] = performance.history(sym)
            time.sleep(0.1)
        h = price_cache[sym]
        if not h:
            return None
        p0 = performance.price_on(h, day)
        return round(h[1][-1] / p0 - 1, 5) if p0 else None

    for key, name, manager, cik, cur_f, prev_f, total, npos, pos, exits, notice in prepared:
        for r in pos + exits:
            r["ticker"] = tickers.get(r["cusip"], "")
        for r in pos[:60]:
            if not r["put_call"]:
                r["since"] = since(r["ticker"], cur_f["period"])
        priced = [r for r in pos[:60] if r.get("since") is not None]
        w = sum(r["value"] for r in priced)
        port_since = round(sum(r["since"] * r["value"] for r in priced) / w, 5) if w else None
        counts = {s: sum(1 for r in pos if r["status"] == s) for s in ("Neu", "Aufgestockt", "Reduziert")}
        out.append({
            "key": key, "name": name, "manager": manager, "cik": cik,
            "period": cur_f["period"], "filed": cur_f["filed"], "prev_period": prev_f["period"] if prev_f else None,
            "notice_period": notice,
            "value": total, "positions": npos, "since_period": port_since, "priced_weight": (w / total) if total else 0,
            "counts": {**counts, "Verkauft": len(exits)},
            "source": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=13F-HR",
            "holdings": [{k: v for k, v in r.items() if k != "key"} for r in pos],
            "exits": [{k: v for k, v in r.items() if k != "key"} for r in exits],
        })
    return out


# =========================================================================== Form 4
def daily_index(day: dt.date):
    q = (day.month - 1) // 3 + 1
    r = sec_get(f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx")
    if not r:
        return None
    paths = []
    for line in r.text.splitlines():
        if line.startswith("4 ") and line.split()[0] == "4":
            paths.append(line.split()[-1])
    return list(dict.fromkeys(paths))


def txt(el, path):
    x = el.find(path)
    return (x.text or "").strip() if x is not None and x.text else ""


EXERCISE_RX = re.compile(r"exercis\w* (of )?(\w+ ){0,3}(stock )?options?|option exercise", re.I)


def drop_exercises(trades):
    """Remove 'purchases' that are the buy leg of an option exercise: same filing, owner and day as a sale
    at a price far below the sale price (older entries lack the footnote check)."""
    sales = {(t["acc"], t["owner"], t["date"]): t["price"] for t in trades if t.get("type") == "Verkauf"}
    return [t for t in trades if not (t.get("type", "Kauf") == "Kauf" and t["price"] < 0.8 * sales.get((t["acc"], t["owner"], t["date"]), 0))]


def parse_form4(text: str, path: str):
    m = re.search(r"<ownershipDocument>.*?</ownershipDocument>", text, re.S)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(0))
    except ET.ParseError:
        return []
    issuer = txt(doc, "issuer/issuerName")
    ticker = txt(doc, "issuer/issuerTradingSymbol").upper()
    owners, roles = [], set()
    for o in doc.findall("reportingOwner"):
        owners.append(txt(o, "reportingOwnerId/rptOwnerName"))
        rel = o.find("reportingOwnerRelationship")
        if rel is None:
            continue
        if txt(rel, "isDirector") in ("1", "true"):
            roles.add("Direktor")
        if txt(rel, "isOfficer") in ("1", "true"):
            roles.add(txt(rel, "officerTitle") or "Manager")
        if txt(rel, "isTenPercentOwner") in ("1", "true"):
            roles.add("Großaktionär >10 %")
    acc = path.rsplit("/", 1)[-1].replace(".txt", "")
    cik = path.split("/")[2]
    link = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.html"
    out = []
    planned = txt(doc, "aff10b5One") in ("1", "true")
    notes = {f.get("id"): (f.text or "") for f in doc.findall("footnotes/footnote")}
    for t in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = txt(t, "transactionCoding/transactionCode")
        if code not in ("P", "S"):
            continue
        refs = " ".join(notes.get(f.get("id"), "") for f in t.iter("footnoteId"))
        if code == "P" and EXERCISE_RX.search(refs):  # option exercise booked as a purchase, not a buy decision
            continue
        try:
            sh = float(txt(t, "transactionAmounts/transactionShares/value") or 0)
            px = float(txt(t, "transactionAmounts/transactionPricePerShare/value") or 0)
        except ValueError:
            continue
        after = txt(t, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")
        out.append({
            "issuer": issuer, "ticker": ticker, "owner": " · ".join(dict.fromkeys(owners)),
            "role": ", ".join(sorted(roles)), "date": txt(t, "transactionDate/value")[:10],
            "shares": sh, "price": px, "value": round(sh * px, 2),
            "owned_after": float(after) if after.replace(".", "", 1).isdigit() else None,
            "security": txt(t, "securityTitle/value"), "source": link, "acc": acc,
            "type": "Kauf" if code == "P" else "Verkauf", "planned": planned and code == "S",
        })
    return out


def fetch_insiders():
    db = load("insiders.json", {"days": [], "trades": []})
    done = set(db.get("days", []))
    today = dt.date.today()
    days = [today - dt.timedelta(days=i) for i in range(1, 30)]
    if os.environ.get("INSIDER_REFETCH"):  # fetch already processed days again, e.g. after a format change
        done = set()
    days = [d for d in days if d.weekday() < 5 and d.isoformat() not in done]
    # newest days first, a few older ones per run so the history fills up over time
    days = days[:int(os.environ.get("INSIDER_MAX_DAYS", INSIDER_BACKFILL_DAYS))]
    refetch = {d.isoformat() for d in days}
    trades = [t for t in db["trades"] if t.get("filed") not in refetch]
    for day in sorted(days):
        paths = daily_index(day)
        if paths is None:
            log(f"Form 4 {day}: no index (holiday or not yet published)")
            if (today - day).days > 4:
                done.add(day.isoformat())
            continue
        log(f"Form 4 {day}: {len(paths)} filings")
        found = []

        def one(p):
            r = sec_get("https://www.sec.gov/Archives/" + p)
            return parse_form4(r.text, p) if r else []
        with ThreadPoolExecutor(max_workers=10) as pool:
            for i, res in enumerate(pool.map(one, paths), 1):
                found += res
                if i % 250 == 0:
                    log(f"  {i}/{len(paths)}")
        # one filing can list several purchases on the same day: combine them
        agg = {}
        for t in found:
            k = (t["acc"], t["date"], t["security"], t["type"])
            if k in agg:
                a = agg[k]
                a["value"] += t["value"]
                a["shares"] += t["shares"]
                a["price"] = a["value"] / a["shares"] if a["shares"] else a["price"]
                a["owned_after"] = t["owned_after"] or a["owned_after"]
            else:
                agg[k] = dict(t, filed=day.isoformat())
        trades += [t for t in agg.values() if t["value"] >= INSIDER_MIN_VALUE]
        done.add(day.isoformat())
    cutoff = (today - dt.timedelta(days=INSIDER_KEEP_DAYS)).isoformat()
    trades = drop_exercises(trades)
    seen, uniq = set(), []
    for t in sorted(trades, key=lambda t: (t["filed"], t["value"]), reverse=True):
        t.setdefault("type", "Kauf")
        k = (t["acc"], t["date"], t["security"], t["type"])
        if k in seen or t["filed"] < cutoff:
            continue
        seen.add(k)
        uniq.append(t)
    # return since the purchase, from Yahoo Finance closing prices
    # and plausibility checks: listed stock, sane date, price close to the market price
    hist, clean = {}, []
    for t in uniq:
        tk = (t.get("ticker") or "").strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", tk) or tk in ("NONE", "NA", "N/A"):
            continue
        if not t.get("date") or t["date"] < (dt.date.fromisoformat(t["filed"]) - dt.timedelta(days=60)).isoformat():
            continue
        sym = performance.yahoo_symbol(tk)
        if sym not in hist:
            hist[sym] = performance.history(sym)
            time.sleep(0.1)
        h = hist[sym]
        p0 = performance.price_on(h, t["date"]) if h else None
        if p0 and t["price"] > 0 and not (0.2 < t["price"] / p0 < 5):
            continue
        t["since"] = round(h[1][-1] / p0 - 1, 5) if p0 else None
        clean.append(t)
    uniq = clean
    db = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
          "min_value": INSIDER_MIN_VALUE, "days": sorted(d for d in done if d >= cutoff), "trades": uniq}
    save("insiders.json", db)
    log(f"Insider purchases kept: {len(uniq)}")


# =========================================================================== Trump 278-T
OGE = "https://extapps2.oge.gov"
OGE_INDEX = OGE + "/201/Presiden.nsf/President%20and%20Vice%20President%20Index?OpenView"
DATE_RX = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})\s*[/1lI|]\s*(20\d{2})")
AMOUNT_RX = re.compile(r"(Over\s*\$?[\d.,\s]{5,}|\$\s?[\d.,\s]{3,}\s*-\s*\$?\s?[\d.,\s]{3,})", re.I)
AMOUNT_RANGES = [1000, 15000, 50000, 100000, 250000, 500000, 1000000, 5000000, 25000000, 50000000]


def clean_amount(s):
    nums = [int(re.sub(r"\D", "", n)) for n in re.findall(r"\$?\s?([\d][\d.,\s]*\d)", s)]
    nums = [n for n in nums if n >= 1000]
    if not nums:
        return None, None, s.strip()

    def snap(n, upper):
        # OCR drops or adds digits; snap to the official OGE value categories
        cands = [r + (1 if not upper else 0) for r in AMOUNT_RANGES] if not upper else AMOUNT_RANGES
        return min(cands, key=lambda c: abs(c - n) / c)
    if "over" in s.lower():
        lo = snap(nums[0], True) + 1
        return lo, None, f"über {lo - 1:,} $".replace(",", ".")
    lo = snap(nums[0], False)
    hi = snap(nums[-1], True) if len(nums) > 1 else None
    if hi is not None and hi < lo:
        hi = None
    label = f"${lo:,} - ${hi:,}" if hi else f"${lo:,}"
    return lo, hi, label


def parse_278t(text: str):
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^(\d{1,3})\s+(.+)$", line)
        if not m:
            continue
        body = m.group(2)
        d = DATE_RX.search(body)
        a = AMOUNT_RX.search(body)
        if not d or not a:
            continue
        before = body[:d.start()].strip()
        low = before.lower()
        if re.search(r"(p|l|i|1)urch|purc|chas", low):
            typ = "Kauf"
            desc = re.sub(r"\s*\S*(urch|urc|chas)\S*\s*$", "", before, flags=re.I)
        elif re.search(r"\bsa[li1]e|sal[eo]\b", low):
            typ = "Verkauf"
            desc = re.sub(r"\s*\S*sa[l1i]\S*(\s*\(\S+\))?\s*$", "", before, flags=re.I)
        elif re.search(r"exch", low):
            typ = "Tausch"
            desc = re.sub(r"\s*\S*exch\S*\s*$", "", before, flags=re.I)
        else:
            continue
        mo, dy, yr = map(int, d.groups())
        try:
            date = dt.date(yr, mo, dy).isoformat()
        except ValueError:
            date = None
        lo, hi, label = clean_amount(a.group(0))
        desc = re.sub(r"[\ufffd\x00-\x1f]", "", desc)
        out.append({"asset": desc.strip(" -–•"), "type": typ, "date": date,
                    "amount_min": lo, "amount_max": hi, "amount": label})
    return out


def sanitize_278t(report):
    """Drop dates the OCR cannot have meant: after the filing date or more than a year before."""
    filed = report.get("filed") or ""
    if len(filed) != 10:
        return report
    lo = (dt.date.fromisoformat(filed) - dt.timedelta(days=400)).isoformat()
    for t in report["transactions"]:
        if t.get("date") and not (lo <= t["date"] <= filed):
            t["date"] = None
    return report


def fetch_trump():
    import pdfplumber
    db = load("trump.json", {"reports": []})
    have = {r["url"] for r in db["reports"]}
    r = get(web, OGE_INDEX)
    if not r:
        log("OGE index not reachable")
        return
    links = re.findall(r"<a href='([^']+\.pdf)'>(?:<img[^>]*>)?([^<]*)</a>", r.text)
    for href, label in links:
        if "Trump" not in href or "278 Transaction" not in label:
            continue
        url = OGE + urllib.parse.quote(href)
        if url in have:
            continue
        m = re.search(r"(\d{2}/\d{2}/\d{4})", label)
        pdf = get(web, url)
        if not pdf:
            continue
        txs = []
        try:
            with pdfplumber.open(io.BytesIO(pdf.content)) as doc:
                for page in doc.pages:
                    txs += parse_278t((page.extract_text() or "").replace("\x00", ""))
        except Exception as e:  # noqa: BLE001
            log(f"  278-T parse error: {e}")
        signed = None
        if m:
            mo, dy, yr = m.group(1).split("/")
            signed = f"{yr}-{mo}-{dy}"
        db["reports"].append(sanitize_278t({"url": url, "filed": signed or label, "transactions": txs}))
        log(f"278-T {label}: {len(txs)} transactions")
    db["reports"].sort(key=lambda r: r["filed"] or "", reverse=True)
    db["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    save("trump.json", db)


# =========================================================================== main
def main():
    DATA.mkdir(exist_ok=True)
    parts = sys.argv[1:] or ["13f", "insider", "trump"]
    if "13f" in parts:
        try:
            inv = fetch_13f()
            if inv:
                save("institutions.json", {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                           "investors": inv})
        except Exception as e:  # noqa: BLE001
            log(f"13F failed: {e!r}")
    if "insider" in parts:
        try:
            fetch_insiders()
        except Exception as e:  # noqa: BLE001
            log(f"Form 4 failed: {e!r}")
    if "trump" in parts:
        try:
            fetch_trump()
        except Exception as e:  # noqa: BLE001
            log(f"278-T failed: {e!r}")


if __name__ == "__main__":
    main()
