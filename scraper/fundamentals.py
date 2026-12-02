#!/usr/bin/env python3
"""Fundamental data of US companies from the SEC XBRL frames API (free, all companies per request).

Annual values (calendar aligned fiscal years): net income, gross profit.
Quarter end values: stockholders' equity, total assets, shares outstanding.
Point in time use: an annual value of fiscal year Y counts from April 1 of Y+1, a quarter end value
from 75 days after the quarter end, so a test only uses numbers that were already published.
Known limits: the frames hold the latest reported value, later restatements included; the
ticker mapping uses today's ticker list, so companies that changed their ticker can be missing.
Output: data/cache/fundamentals.json
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import institutions as inst  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "cache" / "fundamentals.json"
FRAMES = "https://data.sec.gov/api/xbrl/frames"
ANNUAL = {"ni": "us-gaap/NetIncomeLoss/USD", "gp": "us-gaap/GrossProfit/USD"}
INSTANT = {"eq": "us-gaap/StockholdersEquity/USD", "assets": "us-gaap/Assets/USD",
           "shares": "dei/EntityCommonStockSharesOutstanding/shares", "shares2": "us-gaap/CommonStockSharesOutstanding/shares"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def build(first_year=2013):
    r = inst.sec_get("https://www.sec.gov/files/company_tickers.json")
    tick = {}
    for v in r.json().values():
        tick.setdefault(v["cik_str"], v["ticker"].upper().replace("-", "."))
    out = {}

    def put(cik, field, key, val):
        t = tick.get(cik)
        if t:
            out.setdefault(t, {}).setdefault(field, {})[key] = val

    last_year = dt.date.today().year - 1
    for y in range(first_year, last_year + 1):
        for f, path in ANNUAL.items():
            res = inst.sec_get(f"{FRAMES}/{path}/CY{y}.json")
            for x in (res.json().get("data", []) if res else []):
                put(x["cik"], f, str(y), x["val"])
        log(f"annual {y}")
    today = dt.date.today()
    for y in range(first_year, today.year + 1):
        for q in range(1, 5):
            if dt.date(y, 3 * q, 1) > today:
                break
            for f, path in INSTANT.items():
                res = inst.sec_get(f"{FRAMES}/{path}/CY{y}Q{q}I.json")
                for x in (res.json().get("data", []) if res else []):
                    put(x["cik"], f, f"{y}Q{q}", x["val"])
        log(f"quarters {y}")
    for v in out.values():  # fall back to the balance sheet share count where the cover page count is missing
        for k, val in (v.pop("shares2", {}) or {}).items():
            v.setdefault("shares", {}).setdefault(k, val)
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    log(f"fundamentals for {len(out)} tickers")
    return out


def load():
    return json.loads(OUT.read_text()) if OUT.exists() else build()


def at(f, day):
    """Fundamentals of one company as they were known on `day` (ISO date)."""
    if not f:
        return None
    d = dt.date.fromisoformat(day)
    y = d.year - 1 if d >= dt.date(d.year, 4, 1) else d.year - 2
    ni = (f.get("ni") or {}).get(str(y))
    gp = (f.get("gp") or {}).get(str(y))
    cutoff = d - dt.timedelta(days=75)
    qkey = None
    for yy in range(cutoff.year, cutoff.year - 2, -1):
        for q in range(4, 0, -1):
            if dt.date(yy, 3 * q, 28) <= cutoff:
                qkey = qkey or f"{yy}Q{q}"
    def latest(field):
        vals = f.get(field) or {}
        keys = sorted(k for k in vals if k <= qkey) if qkey else []
        return vals[keys[-1]] if keys else None
    return {"ni": ni, "gp": gp, "eq": latest("eq"), "assets": latest("assets"), "shares": latest("shares")}


if __name__ == "__main__":
    build()
