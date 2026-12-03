#!/usr/bin/env python3
"""Insider sales from the quarterly SEC Form 345 data sets, for the short test (scraper/short_test.py).

Keeps open market sales (transaction code S) of at least 250k $ per transaction line. Since 2023 the
data sets carry a flag for sales under a 10b5-1 plan, which is kept as well. Output, gitignored:
data/cache/insider_sales.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import institutions as inst  # noqa: E402
from backtest import F345_PAGE  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "cache" / "insider_sales.json"
MIN = 250_000


def main(first_q="2014q4"):
    r = inst.sec_get(F345_PAGE)
    links = {}
    for href in re.findall(r'href="([^"]+?(\d{4}q\d)_form345\.zip)"', r.text, re.I):
        links[href[1].lower()] = href[0] if href[0].startswith("http") else "https://www.sec.gov" + href[0]
    rows = json.loads(OUT.read_text()) if OUT.exists() else []
    done = {x["q"] for x in rows}
    for q in sorted(k for k in links if k >= first_q):
        if q in done:
            continue
        z = inst.sec_get(links[q])
        if not z:
            print("missing", q, file=sys.stderr)
            continue
        n = 0
        with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
            def table(name):
                f = next(x for x in zf.namelist() if x.upper().endswith(name))
                return csv.DictReader(io.TextIOWrapper(zf.open(f), "utf-8", errors="replace"), delimiter="\t")
            sub = {s["ACCESSION_NUMBER"]: s for s in table("SUBMISSION.TSV") if s.get("DOCUMENT_TYPE") == "4"}
            owners = defaultdict(list)
            for o in table("REPORTINGOWNER.TSV"):
                if o["ACCESSION_NUMBER"] in sub:
                    owners[o["ACCESSION_NUMBER"]].append(o)
            for t in table("NONDERIV_TRANS.TSV"):
                a = t["ACCESSION_NUMBER"]
                if a not in sub or t.get("TRANS_CODE") != "S":
                    continue
                try:
                    sh, px = float(t.get("TRANS_SHARES") or 0), float(t.get("TRANS_PRICEPERSHARE") or 0)
                    date = dt.datetime.strptime(t["TRANS_DATE"][:11], "%d-%b-%Y").date().isoformat()
                    filed = dt.datetime.strptime(sub[a]["FILING_DATE"][:11], "%d-%b-%Y").date().isoformat()
                except ValueError:
                    continue
                if sh * px < MIN:
                    continue
                s = sub[a]
                own = owners.get(a, [])
                rel = " ".join((o.get("RPTOWNER_RELATIONSHIP") or "") + " " + (o.get("RPTOWNER_TITLE") or "") for o in own)
                tk = (s.get("ISSUERTRADINGSYMBOL") or "").strip().upper()
                if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", tk) or tk in ("NONE", "NA"):
                    continue
                plan = (s.get("AFF10B5ONE") or "").strip() in ("1", "true", "True") or "10b5-1" in (t.get("TRANS_FORM_TYPE") or "")
                rows.append({"q": q, "ticker": tk, "owner": " · ".join(o.get("RPTOWNERNAME", "") for o in own), "date": date, "filed": filed,
                             "value": round(sh * px), "price": px, "ceo": bool(re.search(r"\b(CEO|CFO|Chief Executive|Chief Financial)\b", rel, re.I)),
                             "ten": "tenpercent" in rel.lower().replace(" ", ""), "plan": plan, "has_plan_flag": "AFF10B5ONE" in s})
                n += 1
        print(f"{q}: {n} sales", file=sys.stderr, flush=True)
        OUT.write_text(json.dumps(rows, separators=(",", ":")))
        time.sleep(1)
    print(f"{len(rows)} sales", file=sys.stderr)


if __name__ == "__main__":
    main()
