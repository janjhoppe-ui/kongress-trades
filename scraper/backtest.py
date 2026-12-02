#!/usr/bin/env python3
"""Backtest of the recommendation model (model.py) without the news component.

At the first trading day of every month the score of every stock is computed exactly as the
live page would have done on that day: only filings published before that day and only closing
prices up to that day are used. The forward return over 21 and 63 trading days is then compared
with the S&P 500 ETF (SPY).

Data: SEC insider transaction data sets (Form 3/4/5), all 13F-HR filings of the observed
investors, the Congress trades of data/trades.json and Yahoo Finance closing prices.
Known limits: survivorship bias (delisted tickers have no prices), no costs or taxes, and the
"good track record" bonus for Congress members is left out because it would use future data.
Output: data/backtest.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import statistics as st
import sys
import time
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import institutions as inst  # noqa: E402
import model  # noqa: E402
import signals  # noqa: E402
import ta  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
CACHE = DATA / "cache"
F345_PAGE = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
START = dt.date(2025, 3, 1)
H1, H3 = 21, 63


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ insider history from SEC data sets
def insider_history(first_q="2024q4"):
    r = inst.sec_get(F345_PAGE)
    links = {}
    for href in re.findall(r'href="([^"]+?(\d{4}q\d)_form345\.zip)"', r.text, re.I):
        links[href[1].lower()] = href[0] if href[0].startswith("http") else "https://www.sec.gov" + href[0]
    rows = []
    for q in sorted(k for k in links if k >= first_q):
        z = inst.sec_get(links[q])
        if not z:
            continue
        with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
            def table(name):
                n = next(x for x in zf.namelist() if x.upper().endswith(name))
                return csv.DictReader(io.TextIOWrapper(zf.open(n), "utf-8", errors="replace"), delimiter="\t")
            sub = {r["ACCESSION_NUMBER"]: r for r in table("SUBMISSION.TSV") if r.get("DOCUMENT_TYPE") == "4"}
            owners = defaultdict(list)
            for r in table("REPORTINGOWNER.TSV"):
                if r["ACCESSION_NUMBER"] in sub:
                    owners[r["ACCESSION_NUMBER"]].append(r)
            n = 0
            for r in table("NONDERIV_TRANS.TSV"):
                a = r["ACCESSION_NUMBER"]
                if a not in sub or r.get("TRANS_CODE") != "P":
                    continue
                try:
                    sh, px = float(r.get("TRANS_SHARES") or 0), float(r.get("TRANS_PRICEPERSHARE") or 0)
                except ValueError:
                    continue
                value = sh * px
                if value < inst.INSIDER_MIN_VALUE:
                    continue
                s = sub[a]
                own = owners.get(a, [])
                roles = set()
                for o in own:
                    rel = (o.get("RPTOWNER_RELATIONSHIP") or "").lower()
                    if "director" in rel:
                        roles.add("Direktor")
                    if "officer" in rel:
                        roles.add(o.get("RPTOWNER_TITLE") or "Manager")
                    if "tenpercent" in rel.replace(" ", "") or "10%" in rel:
                        roles.add("Großaktionär >10 %")
                try:
                    date = dt.datetime.strptime(r["TRANS_DATE"][:11], "%d-%b-%Y").date().isoformat()
                    filed = dt.datetime.strptime(s["FILING_DATE"][:11], "%d-%b-%Y").date().isoformat()
                except ValueError:
                    continue
                rows.append({"ticker": (s.get("ISSUERTRADINGSYMBOL") or "").strip().upper(), "issuer": s.get("ISSUERNAME", ""),
                             "owner": " · ".join(o.get("RPTOWNERNAME", "") for o in own), "role": ", ".join(sorted(roles)),
                             "date": date, "filed": filed, "value": value, "price": px, "shares": sh,
                             "owned_after": float(r.get("SHRS_OWND_FOLWNG_TRANS") or 0)})
                n += 1
        log(f"Form 345 {q}: {n} purchases")
    # add the daily Form 4 data of the live site for the current quarter
    live = json.loads((DATA / "insiders.json").read_text())["trades"] if (DATA / "insiders.json").exists() else []
    have = {(r["ticker"], r["date"], r["owner"]) for r in rows}
    rows += [t for t in live if t.get("type", "Kauf") == "Kauf" and (t["ticker"], t["date"], t["owner"]) not in have]
    return [r for r in rows if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", r["ticker"] or "") and r["ticker"] not in ("NONE", "NA")]


# ------------------------------------------------------------------ 13F history of the observed investors
def f13_history(min_period="2024-06-30"):
    events = []  # one entry per filing: (filed, investor, key, period, {ticker: event})
    all_cusips = []
    filings_by_inv = []
    for key, name, _, cik in inst.INVESTORS:
        if key not in model.CONVICTION:
            continue
        fl = [f for f in inst.thirteenf_filings(cik) if f["period"] >= min_period]
        fl.sort(key=lambda f: f["period"])
        hs = []
        for f in fl:
            h = inst.holdings(cik, f["acc"])
            if h is not None:
                hs.append((f, inst.fix_units(h)))
                all_cusips += [k.split("|")[0] for k in h]
        filings_by_inv.append((key, name, hs))
    tickers = inst.figi_map(list(dict.fromkeys(all_cusips)))
    for key, name, hs in filings_by_inv:
        for (pf, prev), (cf, cur) in zip(hs, hs[1:]):
            total = sum(v[2] for v in cur.values()) or 1
            ev = {}
            for k, (iss, _, val, sh) in cur.items():
                if "|" in k:
                    continue
                p = prev.get(k)
                if not p:
                    status, chg = "Neu", None
                elif sh > p[3] * 1.005:
                    status, chg = "Aufgestockt", sh / p[3] - 1 if p[3] else None
                elif sh < p[3] * 0.995:
                    status, chg = "Reduziert", sh / p[3] - 1 if p[3] else None
                else:
                    continue
                tk = tickers.get(k.split("|")[0])
                if tk:
                    ev[tk] = {"status": status, "change": chg, "weight": val / total, "value": val}
            for k, p in prev.items():
                tk = tickers.get(k.split("|")[0])
                if "|" not in k and k not in cur and tk:
                    ev[tk] = {"status": "Verkauft", "change": -1, "weight": 0, "value": p[2]}
            events.append({"filed": cf["filed"], "period": cf["period"], "investor": name, "key": key, "events": ev})
        log(f"13F history {name}: {len(hs)} filings")
    return events


# ------------------------------------------------------------------ scoring at a historical date
def month_starts():
    d, out = START, []
    while d <= dt.date.today():
        out.append(d)
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def scores_at(day, ins_rows, f13, congress):
    iso = day.isoformat()
    cut60 = (day - dt.timedelta(days=60)).isoformat()
    cut90 = (day - dt.timedelta(days=90)).isoformat()
    comp = defaultdict(lambda: {"insider": 0.0, "inst": 0.0, "congress": 0.0})
    by_t = defaultdict(list)
    for r in ins_rows:
        if r["filed"] < iso and r["date"] >= cut60:
            by_t[r["ticker"]].append(r)
    for tk, rows in by_t.items():
        comp[tk]["insider"] = model.insider_points(rows)[0]
    latest = {}  # newest filing per investor published before the day
    for f in f13:
        if f["filed"] < iso and (f["key"] not in latest or f["filed"] > latest[f["key"]]["filed"]):
            latest[f["key"]] = f
    newest_period = max((f["period"] for f in latest.values()), default="")
    ev = defaultdict(list)
    for f in latest.values():
        if newest_period and (dt.date.fromisoformat(newest_period) - dt.date.fromisoformat(f["period"])).days > 100:
            continue
        for tk, e in f["events"].items():
            ev[tk].append({**e, "investor": f["investor"], "key": f["key"], "period": f["period"]})
    for tk, events in ev.items():
        comp[tk]["inst"] = model.inst_points(events)[0]
    cg = defaultdict(lambda: (set(), set()))
    for t in congress:
        if cut90 <= t["filed"] < iso:
            (cg[t["ticker"]][0] if t["type"] == "Kauf" else cg[t["ticker"]][1]).add(t["member"])
    for tk, (b, sl) in cg.items():
        comp[tk]["congress"] = model.congress_points(b, sl)[0]
    return comp


def main():
    t0 = time.time()
    ins_rows = insider_history()
    f13 = f13_history()
    trades = json.loads((DATA / "trades.json").read_text())["trades"]
    congress = [t for t in trades if t.get("ticker") and t.get("filed") and t.get("asset_type") in ("ST", "Stock")
                and t["type"] in ("Kauf", "Verkauf", "Teilverkauf")]
    days = month_starts()
    snaps = {d: scores_at(d, ins_rows, f13, congress) for d in days}
    universe = set()
    for comp in snaps.values():
        for tk, c in comp.items():
            pre = c["insider"] + c["inst"] + c["congress"]
            if pre >= 5 or pre <= -8:
                universe.add(tk)
    log(f"insider rows {len(ins_rows)}, 13F filings {len(f13)}, universe {len(universe)}")
    prices = {}
    for i, tk in enumerate(sorted(universe | {"SPY"}), 1):
        q = signals.quote(tk.replace(".", "-"), rng="5y")
        time.sleep(0.1)
        if q and (q["type"] in ("EQUITY", "") or tk == "SPY"):
            prices[tk] = q
        if i % 200 == 0:
            log(f"  prices {i}/{len(universe)}")
    spy = prices["SPY"]

    def idx_on(q, day):
        iso = day.isoformat()
        for i, d in enumerate(q["dates"]):
            if d >= iso:
                return i
        return None

    obs = []  # one observation per stock and rebalance date
    for day, comp in snaps.items():
        si = idx_on(spy, day)
        if si is None or si < 1:
            continue
        for tk, c in comp.items():
            pre = c["insider"] + c["inst"] + c["congress"]
            if not (pre >= 5 or pre <= -8) or tk not in prices:
                continue
            q = prices[tk]
            i = idx_on(q, day)
            if i is None or i < 60 or q["dates"][i - 1] < (day - dt.timedelta(days=7)).isoformat():
                continue
            closes = q["closes"][:i]  # prices known before the trading day
            if closes[-1] < 2:
                continue
            t = ta.technicals(closes)
            tech, _, flags = model.tech_points(t)
            score = model.combine({**c, "tech": tech})
            p0 = q["closes"][i]
            b0 = spy["closes"][si]
            o = {"day": day.isoformat(), "ticker": tk, "score": round(score, 1), "insider": c["insider"], "inst": c["inst"],
                 "congress": c["congress"], "tech": tech, "flags": {k: v for k, v in flags.items() if k != "parts"},
                 "parts": flags.get("parts", {}), "eligible": model.eligible(flags)}
            for h, key in ((H1, "r1"), (H3, "r3")):
                if i + h < len(q["closes"]) and si + h < len(spy["closes"]):
                    o[key] = q["closes"][i + h] / p0 - 1
                    o[key + "_spy"] = spy["closes"][si + h] / b0 - 1
            obs.append(o)
    log(f"observations: {len(obs)}")
    (CACHE / "bt_obs.json").write_text(json.dumps({"obs": obs, "days": [d.isoformat() for d in days]}, separators=(",", ":")))

    def summary(sel, key="r1"):
        xs = [o for o in sel if key in o]
        if not xs:
            return None
        ex = [o[key] - o[key + "_spy"] for o in xs]
        return {"n": len(xs), "avg": round(st.mean(o[key] for o in xs), 4), "excess": round(st.mean(ex), 4),
                "median_excess": round(st.median(ex), 4), "hit": round(sum(1 for e in ex if e > 0) / len(ex), 3)}

    buckets = [("Starkes Kaufsignal (ab 45)", lambda o: o["score"] >= 45),
               ("Kaufsignal (30 bis 45)", lambda o: 30 <= o["score"] < 45),
               ("Beobachten (18 bis 30)", lambda o: 18 <= o["score"] < 30),
               ("Unter 18 Punkten", lambda o: 0 <= o["score"] < 18),
               ("Vorsicht (unter −12)", lambda o: o["score"] <= -12),
               ("Alle Kandidaten", lambda o: True)]
    tools = [("Insider: mehrere Käufer", lambda o: o["insider"] >= 22),
             ("Insider: ein Käufer", lambda o: 0 < o["insider"] < 22),
             ("Investoren kaufen (13F)", lambda o: o["inst"] > 0),
             ("Investoren verkaufen (13F)", lambda o: o["inst"] < 0),
             ("Kongress kauft netto", lambda o: o["congress"] > 0),
             ("Kongress verkauft netto", lambda o: o["congress"] < 0),
             ("200 Tage Linie: darüber", lambda o: o["flags"].get("sma200") == "buy"),
             ("200 Tage Linie: darunter", lambda o: o["flags"].get("sma200") == "sell"),
             ("RSI unter 30", lambda o: o["flags"].get("rsi") == "buy"),
             ("RSI über 70", lambda o: o["flags"].get("rsi") == "sell"),
             ("MACD positiv", lambda o: o["flags"].get("macd") == "buy"),
             ("MACD negativ", lambda o: o["flags"].get("macd") == "sell"),
             ("Point and Figure Kaufsignal", lambda o: o["flags"].get("pnf") == "buy"),
             ("Point and Figure Verkaufssignal", lambda o: o["flags"].get("pnf") == "sell")]
    res_b = [{"name": n, "m1": summary([o for o in obs if f(o)]), "m3": summary([o for o in obs if f(o)], "r3")} for n, f in buckets]
    res_t = [{"name": n, "m1": summary([o for o in obs if f(o)]), "m3": summary([o for o in obs if f(o)], "r3")} for n, f in tools]

    # monthly rebalanced portfolio: top 10 stocks with at least 30 points, otherwise SPY
    curve, eq, eq_spy, months = [], 1.0, 1.0, []
    for day in days:
        sel = sorted([o for o in obs if o["day"] == day.isoformat() and o["score"] >= 30 and o.get("eligible", True) and "r1" in o], key=lambda o: -o["score"])[:10]
        si = idx_on(spy, day)
        if si is None or si + H1 >= len(spy["closes"]):
            continue
        spy_r = spy["closes"][si + H1] / spy["closes"][si] - 1
        port_r = st.mean(o["r1"] for o in sel) if sel else spy_r
        eq *= 1 + port_r
        eq_spy *= 1 + spy_r
        curve.append({"day": day.isoformat(), "model": round(eq, 4), "spy": round(eq_spy, 4)})
        months.append({"day": day.isoformat(), "n": len(sel), "ret": round(port_r, 4), "spy": round(spy_r, 4),
                       "picks": [o["ticker"] for o in sel]})
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "period": [days[0].isoformat(), curve[-1]["day"] if curve else None], "observations": len(obs),
           "insider_rows": len(ins_rows), "f13_filings": len(f13), "buckets": res_b, "tools": res_t,
           "curve": curve, "months": months, "runtime_s": round(time.time() - t0),
           "weights": model.WEIGHTS, "calibration": json.loads((DATA / "calibration.json").read_text()) if (DATA / "calibration.json").exists() else None}
    (DATA / "backtest.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    log(f"done in {out['runtime_s']} s")


if __name__ == "__main__":
    main()
