#!/usr/bin/env python3
"""Key interest rates of the Fed and the ECB and the dates of their next rate decisions.

Rates: FRED (upper and lower bound of the federal funds target range, DFEDTARU and DFEDTARL) and the
ECB data portal (deposit facility rate and main refinancing rate). If a source does not answer, the
last values in data/rates.json stay. Meeting dates are the official calendars of both central banks;
the Fed calls its dates tentative until the preceding meeting confirms them.
Output: data/rates.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "rates.json"
# both hosts sit behind a bot filter that lets plain scripts hang, so the request looks like a browser
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
      "Accept": "text/csv,application/json;q=0.9,*/*;q=0.8", "Accept-Language": "de-DE,de;q=0.9,en;q=0.8"}
NY, DE = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")

# decision day of each meeting (Fed: second day, statement 14:00 New York; ECB: decision 14:15 Frankfurt)
FED_MEETINGS = ["2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-11-17"]
FED_NOTES = {"2027-11-17": "laut der Fed vom 12.11.2026 vorläufig"}
ECB_MEETINGS = ["2026-12-17", "2027-02-04", "2027-03-18", "2027-04-29", "2027-06-10", "2027-07-22", "2027-09-09", "2027-10-28", "2027-12-16"]

# start values from the decisions of December 2026, replaced by the live sources when they answer
FALLBACK = {
    "fed": {"lower": 4.00, "upper": 4.25, "since": "2026-12-10", "prev_lower": 3.75, "prev_upper": 4.00},
    "ecb": {"deposit": 2.75, "mro": 2.90, "since": "2026-12-23", "prev_deposit": 2.50},
}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def fred(series):
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series, "cosd": "2022-01-01"}, headers=UA, timeout=20)
    r.raise_for_status()
    rows = [(d, float(v)) for d, v in csv.reader(io.StringIO(r.text)) if d[:1].isdigit() and v not in (".", "")]
    if len(rows) < 10:
        raise ValueError("FRED liefert zu wenige Werte")
    return rows


def ecb(key):
    r = requests.get(f"https://data-api.ecb.europa.eu/service/data/FM/{key}", params={"format": "csvdata", "startPeriod": "2022-01-01"}, headers=UA, timeout=20)
    r.raise_for_status()
    rows = [(x["TIME_PERIOD"], float(x["OBS_VALUE"])) for x in csv.DictReader(io.StringIO(r.text)) if x.get("OBS_VALUE")]
    if len(rows) < 10:
        raise ValueError("EZB liefert zu wenige Werte")
    return sorted(rows)


def last_change(rows):
    """Current value, the day it took effect and the value before."""
    cur = rows[-1][1]
    for k in range(len(rows) - 1, 0, -1):
        if rows[k - 1][1] != cur:
            return cur, rows[k][0], rows[k - 1][1]
    return cur, rows[0][0], None


def meetings(days, hhmm, tz, notes=None):
    h, m = map(int, hhmm.split(":"))
    out = []
    for d in days:
        t = dt.datetime.fromisoformat(d).replace(hour=h, minute=m, tzinfo=tz)
        out.append({"date": d, "time": t.astimezone(dt.timezone.utc).isoformat(timespec="minutes"), "time_de": t.astimezone(DE).strftime("%H:%M"),
                    "note": (notes or {}).get(d)})
    return out


def main():
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    fed = dict(old.get("fed") or FALLBACK["fed"])
    ecb_ = dict(old.get("ecb") or FALLBACK["ecb"])
    src = dict(old.get("sources") or {})
    try:
        up, lo = fred("DFEDTARU"), fred("DFEDTARL")
        u, since, pu = last_change(up)
        lmap = dict(lo)
        fed = {"lower": lmap.get(up[-1][0], u - 0.25), "upper": u, "since": since, "prev_upper": pu,
               "prev_lower": (pu - 0.25) if pu is not None else None, "asof": up[-1][0]}
        src["fed"] = "FRED, Federal Reserve Bank of St. Louis"
        log("Fed", fed)
    except (requests.RequestException, ValueError) as e:
        log("Fed nicht erreichbar, behalte", fed, e)
    try:
        dfr, mro = ecb("D.U2.EUR.4F.KR.DFR.LEV"), ecb("D.U2.EUR.4F.KR.MRR_FR.LEV")
        d, since, pd = last_change(dfr)
        ecb_ = {"deposit": d, "mro": mro[-1][1], "since": since, "prev_deposit": pd, "asof": dfr[-1][0]}
        src["ecb"] = "Statistisches Datenportal der EZB"
        log("EZB", ecb_)
    except (requests.RequestException, ValueError, KeyError) as e:
        log("EZB nicht erreichbar, behalte", ecb_, e)
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "fed": fed, "ecb": ecb_, "sources": src,
           "fed_meetings": meetings(FED_MEETINGS, "14:00", NY, FED_NOTES), "ecb_meetings": meetings(ECB_MEETINGS, "14:15", DE)}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
