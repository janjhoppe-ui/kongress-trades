#!/usr/bin/env python3
"""Fetch periodic transaction reports (PTRs) of US Congress members.

Sources (official, public):
  House:  https://disclosures-clerk.house.gov  (yearly XML index + PDF per report)
  Senate: https://efdsearch.senate.gov         (search API + HTML report pages)

The script works incrementally: report IDs already processed are stored in
data/state.json and skipped on later runs. Output is written to data/trades.json.
"""
from __future__ import annotations

import datetime as dt
import html
import io
import json
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pdfplumber
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TRADES_FILE = DATA / "trades.json"
STATE_FILE = DATA / "state.json"
LEGISLATORS_BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/gh-pages/"

HOUSE = "https://disclosures-clerk.house.gov"
SENATE = "https://efdsearch.senate.gov"
START_YEAR = 2025  # first year to collect on an empty state
UA = "Mozilla/5.0 (compatible; congress-trades-tracker; personal non-commercial use)"
PAUSE = 0.3  # seconds between requests, to be polite to the servers

session = requests.Session()
session.headers["User-Agent"] = UA


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, **kw):
    for attempt in range(4):
        try:
            r = session.get(url, timeout=60, **kw)
            if r.status_code == 200:
                return r
            log(f"  HTTP {r.status_code} for {url}")
        except requests.RequestException as e:
            log(f"  error {e} for {url}")
        time.sleep(2 ** attempt)
    return None


def iso(mdy: str) -> str | None:
    try:
        return dt.datetime.strptime(mdy.strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------- amounts
AMOUNT_RANGES = [
    (1, 1000), (1001, 15000), (15001, 50000), (50001, 100000), (100001, 250000),
    (250001, 500000), (500001, 1000000), (1000001, 5000000), (5000001, 25000000),
    (25000001, 50000000),
]


def amount_bounds(text: str):
    nums = [int(n.replace(",", "")) for n in re.findall(r"\$([\d,]+)", text or "")]
    if not nums:
        return None, None
    if "over" in (text or "").lower():
        return nums[0] + 1, None
    if len(nums) == 1:
        return nums[0], nums[0]
    return nums[0], nums[1]


# --------------------------------------------------------------------------- House
TX_LINE = re.compile(
    r"^(?:(?P<owner>SP|JT|DC)\s+)?(?P<asset>.+?)\s+"
    r"(?P<type>P|S \(partial\)|S|E)\s+"
    r"(?P<date>\d{2}/\d{2}/\d{4})\s+(?P<notif>\d{2}/\d{2}/\d{4})\s*"
    r"(?P<amount>(?:Spouse/DC\s+)?Over(?:\s+\$[\d,]+)?|\$[\d,]+(?:\s*-\s*(?:\$[\d,]+)?)?)?\s*(?P<rest>.*)$"
)
STOP_LINE = re.compile(r"^(F\s+S\s*:|S\s+O\s*:|D\s*:|L\s*:|C\s*:|\* For the complete|I\s+P\s+O)")
# table header repeated after a page break; must not end an entry whose amount continues
NOISE_LINE = re.compile(r"^(ID Owner Asset|Type Date Gains|\$200\?$|Filing ID #|Clerk of the House|Name:|Status:|State/District:)")
OWNER = {None: "Selbst", "SP": "Ehepartner", "JT": "Gemeinsam", "DC": "Kind"}
HOUSE_TYPES = {"P": "Kauf", "S": "Verkauf", "S (partial)": "Teilverkauf", "E": "Tausch"}


def parse_house_pdf(content: bytes):
    """Return a list of transactions from an electronically filed House PTR."""
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    text = text.replace("\x00", "")
    lines = [l.strip() for l in text.splitlines()]
    txs, cur = [], None
    for line in lines:
        m = TX_LINE.match(line)
        if m and iso(m["date"]):
            cur = {
                "owner": OWNER.get(m["owner"]),
                "asset": m["asset"].strip(),
                "type": HOUSE_TYPES[m["type"]],
                "date": iso(m["date"]),
                "notified": iso(m["notif"]),
                "amount": (m["amount"] or "").strip(),
            }
            txs.append(cur)
            continue
        if cur is None:
            continue
        pending = cur["amount"].endswith(("-", "Over"))
        if NOISE_LINE.match(line) or not line:
            if pending:
                continue
            cur = None
            continue
        if STOP_LINE.match(line):
            if not pending:
                cur = None
            continue
        # continuation line: rest of the asset name and/or rest of the amount
        amt = re.search(r"\$[\d,]+$", line)
        if pending and amt:
            cur["amount"] += " " + amt.group(0)
            line = line[: amt.start()].strip()
        if line:
            cur["asset"] += " " + line
    for t in txs:
        a = re.sub(r"\s+", " ", t["asset"])
        code = re.search(r"\[([A-Z]{2,3})\]", a)
        t["asset_type"] = code.group(1) if code else ""
        a = re.sub(r"\s*\[[A-Z]{2,3}\]", "", a)
        tick = re.search(r"\(([A-Z][A-Z0-9.\-]{0,6})\)", a)
        t["ticker"] = tick.group(1) if tick else ""
        t["asset"] = a.strip()
        t["amount"] = re.sub(r"\s+", " ", t["amount"]).replace("Spouse/DC ", "")
    return txs


def house_index(year: int):
    r = get(f"{HOUSE}/public_disc/financial-pdfs/{year}FD.zip")
    if not r:
        return []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        xml = z.read(f"{year}FD.xml").decode("utf-8-sig")
    out = []
    for m in ET.fromstring(xml):
        if m.findtext("FilingType") != "P":
            continue
        name = " ".join(x for x in [m.findtext("First"), m.findtext("Last"), m.findtext("Suffix")] if x)
        out.append({
            "id": m.findtext("DocID"),
            "year": year,
            "first": (m.findtext("First") or "").strip(),
            "last": (m.findtext("Last") or "").strip(),
            "name": name.strip(),
            "state_dst": m.findtext("StateDst") or "",
            "filed": iso(m.findtext("FilingDate") or ""),
        })
    return out


def fetch_house(state, years):
    seen = set(state.setdefault("house_seen", []))
    trades, filings = [], []
    for year in years:
        idx = house_index(year)
        new = [f for f in idx if f["id"] not in seen]
        log(f"House {year}: {len(idx)} PTRs, {len(new)} new")
        for i, f in enumerate(new, 1):
            url = f"{HOUSE}/public_disc/ptr-pdfs/{year}/{f['id']}.pdf"
            base = {
                "chamber": "House", "member": f["name"], "first": f["first"], "last": f["last"],
                "state": f["state_dst"][:2], "district": f["state_dst"],
                "filed": f["filed"], "report_id": f["id"], "source": url,
            }
            if not f["id"].startswith("2"):
                # handwritten / scanned paper filing: cannot be parsed reliably
                filings.append({**base, "paper": True})
                seen.add(f["id"])
                continue
            r = get(url)
            time.sleep(PAUSE)
            if not r:
                continue  # retry on next run
            try:
                txs = parse_house_pdf(r.content)
            except Exception as e:  # noqa: BLE001
                log(f"  parse error {f['id']}: {e}")
                txs = []
            if txs:
                trades.extend({**base, **t} for t in txs)
            else:
                filings.append({**base, "paper": False})
            seen.add(f["id"])
            if i % 50 == 0:
                log(f"  {i}/{len(new)}")
    state["house_seen"] = sorted(seen)
    return trades, filings


# --------------------------------------------------------------------------- Senate
SENATE_TYPES = {
    "purchase": "Kauf", "sale (full)": "Verkauf", "sale (partial)": "Teilverkauf",
    "sale": "Verkauf", "exchange": "Tausch",
}
SENATE_OWNER = {"self": "Selbst", "spouse": "Ehepartner", "joint": "Gemeinsam", "child": "Kind",
                "dependent child": "Kind"}


def senate_login():
    """Accept the eFD usage agreement (the repository owner agreed to its terms:
    personal, non-commercial use) and return the CSRF token for the search API."""
    r = get(f"{SENATE}/search/home/")
    if not r:
        raise RuntimeError("Senate eFD not reachable")
    tok = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r.text).group(1)
    session.post(f"{SENATE}/search/home/", data={"prohibition_agreement": "1", "csrfmiddlewaretoken": tok},
                 headers={"Referer": f"{SENATE}/search/home/"}, timeout=60)
    return session.cookies.get("csrftoken")


def senate_reports(csrf, since: str):
    out, start = [], 0
    while True:
        r = session.post(
            f"{SENATE}/search/report/data/",
            data={"start": start, "length": 100, "report_types": "[11]", "filer_types": "[]",
                  "submitted_start_date": f"{since} 00:00:00", "submitted_end_date": "",
                  "candidate_state": "", "senator_state": "", "office_id": "",
                  "first_name": "", "last_name": "", "csrfmiddlewaretoken": csrf},
            headers={"Referer": f"{SENATE}/search/", "X-CSRFToken": csrf}, timeout=60)
        r.raise_for_status()
        d = r.json()
        out.extend(d["data"])
        start += 100
        if start >= d["recordsTotal"] or not d["data"]:
            return out
        time.sleep(PAUSE)


def cell_text(c: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()


def parse_senate_ptr(page: str):
    m = re.search(r"<tbody>(.*?)</tbody>", page, re.S)
    if not m:
        return []
    txs = []
    for row in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
        cells = [cell_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 8:
            continue
        _, date, owner, ticker, asset, atype, ttype, amount = cells[:8]
        txs.append({
            "owner": SENATE_OWNER.get(owner.lower(), owner),
            "asset": asset,
            "ticker": "" if ticker in ("--", "") else ticker,
            "asset_type": atype,
            "type": SENATE_TYPES.get(ttype.lower(), ttype),
            "date": iso(date),
            "notified": None,
            "amount": amount,
        })
    return txs


def fetch_senate(state):
    seen = set(state.setdefault("senate_seen", []))
    csrf = senate_login()
    rows = senate_reports(csrf, f"01/01/{START_YEAR}")
    trades, filings = [], []
    new = []
    for first, last, office, link_html, filed in rows:
        link = re.search(r'href="([^"]+)"', link_html).group(1)
        rid = link.rstrip("/").split("/")[-1]
        if rid not in seen:
            new.append((first, last, office, link, rid, filed))
    log(f"Senate: {len(rows)} PTRs, {len(new)} new")
    for i, (first, last, office, link, rid, filed) in enumerate(new, 1):
        url = SENATE + link
        name = re.sub(r"\s*\(.*\)$", "", office)  # "Cruz, Ted (Senator)" -> "Cruz, Ted"
        if "," in name:
            ln, fn = [x.strip() for x in name.split(",", 1)]
            name = f"{fn} {ln}"
        base = {"chamber": "Senate", "member": name, "first": first.strip(), "last": last.strip(),
                "state": "", "district": "", "filed": iso(filed), "report_id": rid, "source": url}
        if "/paper/" in link:
            filings.append({**base, "paper": True})
            seen.add(rid)
            continue
        r = get(url)
        time.sleep(PAUSE)
        if not r:
            continue
        txs = parse_senate_ptr(r.text)
        if txs:
            trades.extend({**base, **t} for t in txs)
        else:
            filings.append({**base, "paper": False})
        seen.add(rid)
        if i % 50 == 0:
            log(f"  {i}/{len(new)}")
    state["senate_seen"] = sorted(seen)
    return trades, filings


# --------------------------------------------------------------------------- legislators
def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def load_legislators():
    """Current members plus former members whose last term ended recently."""
    people = []
    for name in ("legislators-current.json", "legislators-historical.json"):
        r = get(LEGISLATORS_BASE + name)
        if r:
            people += [p for p in r.json() if p["terms"][-1]["end"] >= f"{START_YEAR - 1}"]
    return people


def enrich(items):
    """Add party, state and a canonical name from the public congress-legislators dataset."""
    items = [t for t in items if not t.get("party")]
    if not items:
        return
    by_last = {}
    for p in load_legislators():
        n = p["name"]
        info = {"party": p["terms"][-1].get("party", ""), "state": p["terms"][-1].get("state", ""),
                "chambers": {"Senate" if t["type"] == "sen" else "House" for t in p["terms"] if t["end"] >= f"{START_YEAR - 1}"},
                "bioguide": p["id"]["bioguide"],
                "official": n.get("official_full") or f"{n['first']} {n['last']}",
                "firsts": {norm(n.get("first")), norm(n.get("nickname")), norm(n.get("middle"))} - {""}}
        last = n["last"]
        for key in {norm(last), norm(last.split()[-1]), norm(last.replace("-", " ").split()[-1])}:
            by_last.setdefault(key, []).append(info)
    for t in items:
        words = re.sub(r",?\s+(jr|sr|ii|iii|iv)\.?$", "", t["last"] or "", flags=re.I).split()
        keys = [norm(" ".join(words)), norm(words[-1]) if words else ""]
        if t["chamber"] == "Senate":  # "Cruz, Ted" style member names are reliable too
            keys.append(norm(t["member"].split()[-1]))
        cands = []
        for k in keys:
            cands = [c for c in by_last.get(k, []) if t["chamber"] in c["chambers"]]
            if cands:
                break
        if t["state"] and len(cands) > 1:
            cands = [c for c in cands if c["state"] == t["state"]] or cands
        if len(cands) > 1:
            firsts = {norm(w) for w in (t["first"] + " " + t["member"]).split()}
            cands = [c for c in cands if c["firsts"] & firsts] or cands
        if len({c["bioguide"] for c in cands}) == 1:
            c = cands[0]
            t["party"] = c["party"]
            t["state"] = t["state"] or c["state"]
            t["bioguide"] = c["bioguide"]
            t["member"] = c["official"]


# --------------------------------------------------------------------------- main
def main():
    DATA.mkdir(exist_ok=True)
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    db = json.loads(TRADES_FILE.read_text()) if TRADES_FILE.exists() else {"trades": [], "filings": []}

    this_year = dt.date.today().year
    years = range(START_YEAR, this_year + 1)
    new_trades, new_filings = [], []
    for name, fn in (("House", lambda: fetch_house(state, years)), ("Senate", lambda: fetch_senate(state))):
        try:
            t, f = fn()
            new_trades += t
            new_filings += f
        except Exception as e:  # noqa: BLE001  keep the other chamber's data
            log(f"{name} failed: {e!r}")

    trades = db["trades"] + new_trades
    filings = db["filings"] + new_filings
    enrich(trades + filings)  # only touches entries that have no party yet
    trades.sort(key=lambda t: (t.get("filed") or "", t.get("date") or ""), reverse=True)
    filings.sort(key=lambda t: t.get("filed") or "", reverse=True)
    for i, t in enumerate(trades):
        lo, hi = amount_bounds(t["amount"])
        t["amount_min"], t["amount_max"] = lo, hi

    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "trades": trades, "filings": filings}
    TRADES_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    STATE_FILE.write_text(json.dumps(state, indent=0))
    log(f"New trades: {len(new_trades)}, total: {len(trades)}, unparsed filings: {len(filings)}")


if __name__ == "__main__":
    main()
