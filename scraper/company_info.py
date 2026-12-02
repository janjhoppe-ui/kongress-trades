#!/usr/bin/env python3
"""Company information for the stocks on the recommendations page:
  description   German Wikipedia summary, English Wikipedia as fallback, else the SEC industry
  listings      German trading venues and the local ticker (OpenFIGI, all listings of the share class)
  isin          derived from the CUSIP where it is known from 13F filings
Cached in data/company_info.json; descriptions are refreshed after 60 days.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))

DATA = Path(__file__).resolve().parent.parent / "data"
WIKI_UA = {"User-Agent": "KongressTrades/1.0 (private research site; contact via GitHub repository)"}
VENUES = {  # Bloomberg exchange codes of German venues
    "GY": "Xetra", "GF": "Frankfurt", "TH": "Tradegate", "GS": "Stuttgart", "GM": "München",
    "GB": "Berlin", "GD": "Düsseldorf", "GH": "Hamburg", "GI": "Hannover", "QT": "Quotrix",
}
ORDER = list(VENUES)
COMPANY_WORDS = re.compile(r"(Unternehmen|Konzern|Anbieter|Hersteller|Gesellschaft|Bank|Versicherer|Holding|Firma|Betreiber|"
                           r"Entwickler|Dienstleister|Produzent|Investmentgesellschaft|REIT|Trust|company|corporation|manufacturer|"
                           r"provider|developer|operator|bank|insurer|producer|holding|firm|trust)", re.I)
STOP = {"inc", "corp", "corporation", "co", "ltd", "plc", "the", "class", "a", "b", "holdings", "group", "company", "sa", "nv", "se", "ag", "lp", "llc"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def tokens(name):
    return [t for t in re.findall(r"[a-z0-9]+", name.lower()) if t not in STOP and len(t) > 1]


def wget(url, params=None):
    """GET with a pause between calls and patient retries when Wikipedia asks to slow down (HTTP 429)."""
    for attempt in range(5):
        time.sleep(1.2)
        try:
            r = requests.get(url, headers=WIKI_UA, params=params, timeout=20)
        except requests.RequestException:
            continue
        if r.status_code == 429:
            time.sleep(15 * (attempt + 1))
            continue
        try:
            return r.json()
        except ValueError:
            return None
    return None


def wiki(lang, name):
    """Summary of the best matching article that looks like a company and shares the name's main word."""
    q = (" ".join(tokens(name)) or name) + (" Unternehmen" if lang == "de" else " company")
    res = wget(f"https://{lang}.wikipedia.org/w/api.php", {"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 4})
    hits = (res or {}).get("query", {}).get("search", [])
    main = tokens(name)[:1]
    for h in hits:
        title = h["title"]
        if main and main[0] not in title.lower():
            continue
        s = wget(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{requests.utils.quote(title.replace(' ', '_'))}")
        if not s:
            continue
        text = (s.get("extract") or "").strip()
        if s.get("type") == "disambiguation" or not text:
            continue
        if not COMPANY_WORDS.search((s.get("description") or "") + " " + text[:300]):
            continue
        # keep the first two sentences
        sent = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", text)
        return {"text": " ".join(sent[:2])[:420], "short": s.get("description") or "", "source": f"Wikipedia ({lang})"}
    return None


def isin_from_cusip(cusip):
    """US ISIN = 'US' + CUSIP + check digit (Luhn on the digit expansion)."""
    if not cusip or len(cusip) != 9:
        return None
    s = "".join(str(int(c, 36)) for c in "US" + cusip.upper())
    digits = [int(c) for c in s][::-1]
    total = 0
    for i, d in enumerate(digits):
        if i % 2 == 0:
            d *= 2
            d = d // 10 + d % 10
        total += d
    return f"US{cusip.upper()}{(10 - total % 10) % 10}"


def figi(jobs):
    out = []
    for i in range(0, len(jobs), 10):
        chunk = jobs[i:i + 10]
        for attempt in range(4):
            try:
                r = requests.post("https://api.openfigi.com/v3/mapping", json=chunk, timeout=60)
            except requests.RequestException:
                time.sleep(5)
                continue
            if r.status_code == 429:
                time.sleep(30)
                continue
            break
        out += r.json() if r.ok else [{}] * len(chunk)
        time.sleep(2.6)
    return out


def main():
    sig = json.loads((DATA / "signals.json").read_text())
    picks = {p["ticker"]: p["name"] for p in sig.get("buys", []) + sig.get("contra", []) + sig.get("warnings", [])}
    cf = DATA / "company_info.json"
    cache = json.loads(cf.read_text()) if cf.exists() else {}
    today = dt.date.today()
    todo = [t for t in picks if t not in cache or cache[t].get("checked", "") < (today - dt.timedelta(days=60)).isoformat()]
    log(f"company info: {len(picks)} stocks, {len(todo)} to update")
    if todo:
        # German listings: share class FIGI of the US listing, then all listings of that share class
        first = figi([{"idType": "TICKER", "idValue": t.replace(".", "/"), "exchCode": "US"} for t in todo])
        sc = {t: ((r.get("data") or [{}])[0]).get("shareClassFIGI") for t, r in zip(todo, first)}
        valid = [t for t in todo if sc.get(t)]
        allr = figi([{"idType": "ID_BB_GLOBAL_SHARE_CLASS_LEVEL", "idValue": sc[t]} for t in valid])
        listings = {}
        for t, r in zip(valid, allr):
            seen = {}
            for d in r.get("data") or []:
                c = d.get("exchCode")
                if c in VENUES and c not in seen:
                    seen[c] = d.get("ticker") or ""
            listings[t] = [{"venue": VENUES[c], "code": c, "ticker": seen[c]} for c in ORDER if c in seen]
        cusips = {}
        for c, tk in json.loads((DATA / "cusip_map.json").read_text()).items():
            cusips.setdefault(tk, c)
        sics = {}
        sic_file = DATA / "cache" / "sic.json"
        if sic_file.exists():
            sics = json.loads(sic_file.read_text())
        for t in todo:
            name = picks[t]
            desc = wiki("de", name) or wiki("en", name)
            if not desc:
                sic = (sics.get(t) or {}).get("sector")
                desc = {"text": f"Branche laut SEC: {sic}." if sic and sic != "Sonstige" else "", "short": "", "source": "SEC"} if sic else None
            lst = listings.get(t, [])
            gy = next((x["ticker"] for x in lst if x["code"] == "GY"), None) or next((x["ticker"] for x in lst), None)
            cache[t] = {"name": name, "description": desc, "listings": lst, "de_ticker": gy,
                        "isin": isin_from_cusip(cusips.get(t)),
                        # without a Wikipedia text, try again after a week
                        "checked": (today if desc and desc.get("source", "").startswith("Wikipedia") else today - dt.timedelta(days=53)).isoformat()}
            log(f"  {t}: {len(lst)} German venues, description {'yes' if desc and desc.get('text') else 'no'}")
            cf.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")))  # save after every stock
    cf.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
