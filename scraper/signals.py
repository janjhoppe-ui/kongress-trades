#!/usr/bin/env python3
"""Combine insider purchases, 13F changes of concentrated investors, Congress trades and the
price trend into one transparent score per stock. Output: data/signals.json.

Weights follow the strength of the published evidence:
  Insider purchases, especially by several insiders at once   up to 40 points
    (Lakonishok & Lee 2001, Cohen, Malloy & Pomorski 2012)
  New or enlarged positions of concentrated investors (13F)   -15 to 30 points
    (Cohen, Polk & Silli 2010; the 45 day reporting delay weakens it)
  Congress trades, net buyers minus sellers                    -15 to 20 points
    (mixed evidence: Ziobrowski et al. 2004 vs. Eggers & Hainmueller 2013)
  Price trend versus the 200 day average                       -10 to 8 points
This is a screening tool, not investment advice, and it is not backtested.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
CONVICTION = {  # investor key -> weight; index-like and quant books are left out on purpose
    "berkshire": 1.0, "pershing": 1.0, "appaloosa": 1.0, "duquesne": 1.0, "baupost": 1.0,
    "thirdpoint": 0.9, "himalaya": 1.0, "scion": 0.8, "bridgewater": 0.4,
}
TOP_ROLES = re.compile(r"\b(CEO|CFO|COO|Chief|President|Chair)", re.I)
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(name, default=None):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def fmt_money(n):
    if n >= 1e9:
        return f"{n / 1e9:.1f}".replace(".", ",") + " Mrd. $"
    if n >= 1e6:
        return f"{n / 1e6:.1f}".replace(".", ",") + " Mio. $"
    return f"{round(n / 1e3):,}".replace(",", ".") + " Tsd. $"


def apct(x):
    return f"{abs(x) * 100:.1f} %".replace(".", ",")


def pct(x):
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x) * 100:.1f} %".replace(".", ",")


def quote(symbol):
    """One year of daily closes plus instrument type from Yahoo Finance."""
    for host in ("query1", "query2"):
        try:
            r = s.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}",
                      params={"range": "1y", "interval": "1d"}, timeout=30)
        except requests.RequestException:
            continue
        if r.status_code == 404:
            return None
        if not r.ok:
            time.sleep(1)
            continue
        res = (r.json().get("chart") or {}).get("result")
        if not res:
            return None
        res = res[0]
        closes = [c for c in res["indicators"]["quote"][0].get("close") or [] if c]
        dates = [dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat()
                 for t, c in zip(res.get("timestamp") or [], res["indicators"]["quote"][0].get("close") or []) if c]
        if len(closes) < 30:
            return None
        meta = res["meta"]
        return {"type": meta.get("instrumentType", ""), "name": meta.get("longName") or meta.get("shortName") or "",
                "price": meta.get("regularMarketPrice") or closes[-1], "closes": closes, "dates": dates}
    return None


def close_on(q, day):
    for d, c in zip(reversed(q["dates"]), reversed(q["closes"])):
        if d <= day:
            return c
    return None


def market_context():
    m = load("markets.json")
    if not m:
        return None
    out, lines = [], []
    for x in m["markets"]:
        h = [c for _, c in x["history"]][-200:]
        if len(h) < 50:
            continue
        sma = sum(h) / len(h)
        above = x["price"] > sma
        out.append({"name": x["name"], "price": x["price"], "above_200": above,
                    "dist_200": x["price"] / sma - 1, "change_1m": x.get("change_1m")})
    by = {o["name"]: o for o in out}
    spx = by.get("S&P 500")
    if spx:
        if spx["above_200"] and (spx["change_1m"] or 0) > -0.03:
            lines.append(f"Der S&P 500 notiert {apct(spx['dist_200'])} über seinem 200 Tage Durchschnitt, der langfristige Aufwärtstrend ist intakt.")
        elif spx["above_200"]:
            lines.append(f"Der S&P 500 liegt noch über seinem 200 Tage Durchschnitt, hat im letzten Monat aber {apct(spx['change_1m'])} verloren. Neue Käufe eher gestaffelt aufbauen.")
        else:
            lines.append(f"Der S&P 500 notiert {apct(spx['dist_200'])} unter seinem 200 Tage Durchschnitt. In solchen Phasen sind Rückschläge häufiger, Einzelkäufe sollten kleiner ausfallen.")
    gold, btc = by.get("Gold"), by.get("Bitcoin")
    if gold:
        lines.append(f"Gold liegt {apct(gold['dist_200'])} {'über' if gold['above_200'] else 'unter'} seinem 200 Tage Durchschnitt.")
    if btc:
        lines.append(f"Bitcoin liegt {apct(btc['dist_200'])} {'über' if btc['above_200'] else 'unter'} seinem 200 Tage Durchschnitt.")
    return {"items": out, "text": " ".join(lines)}


def main():
    today = dt.date.today()
    cands = defaultdict(lambda: {"insider": 0.0, "inst": 0.0, "congress": 0.0, "trend": 0.0,
                                 "reasons": [], "names": [], "first": None, "evidence": []})

    def note_date(c, d):
        if d and (c["first"] is None or d < c["first"]):
            c["first"] = d

    # ------------------------------------------------------------ insider purchases (60 days)
    ins = load("insiders.json", {"trades": []})
    cut60 = (today - dt.timedelta(days=60)).isoformat()
    by_t = defaultdict(list)
    for t in ins["trades"]:
        if t.get("ticker") and t.get("date", "") >= cut60:
            by_t[t["ticker"]].append(t)
    for tk, rows in by_t.items():
        c = cands[tk]
        c["names"].append(rows[0]["issuer"])
        people = {}
        for r in rows:
            w = 0.5 if r["role"] == "Großaktionär >10 %" else 1.0  # funds buying are less informative
            people[r["owner"]] = max(people.get(r["owner"], 0), w)
        n_eff = sum(people.values())
        total = sum(r["value"] for r in rows)
        base = 10 if n_eff < 1.5 else 22 if n_eff < 2.5 else 30
        if n_eff < 1:
            base = 6
        bonus = min(6, max(0, math.log10(total / 1e5) * 4))
        top = any(TOP_ROLES.search(r["role"] or "") for r in rows)
        c["insider"] = min(40, base + bonus + (4 if top else 0))
        roles = ", ".join(sorted({r["role"] for r in rows if r["role"]}))[:80]
        first = min(r["date"] for r in rows)
        c["reasons"].append((c["insider"], f"{len(people)} Insider {'hat' if len(people) == 1 else 'haben'} seit dem {first[8:10]}.{first[5:7]}. "
                            f"für {fmt_money(total)} über die Börse gekauft ({roles})."))
        c["evidence"].append({"kind": "Insider", "text": f"{len(rows)} Käufe, {fmt_money(total)}"})
        for r in rows:
            note_date(c, r.get("filed") or r["date"])

    # ------------------------------------------------------------ 13F of concentrated investors
    inst = load("institutions.json", {"investors": []})
    latest = max((i["period"] for i in inst["investors"]), default="")
    fresh_cut = (dt.date.fromisoformat(latest) - dt.timedelta(days=100)).isoformat() if latest else ""
    buyers = defaultdict(list)
    for inv in inst["investors"]:
        w = CONVICTION.get(inv["key"])
        if not w or inv["period"] < fresh_cut or inv.get("notice_period"):
            continue
        for h in inv["holdings"] + inv["exits"]:
            tk = h.get("ticker")
            if not tk or h.get("put_call"):
                continue
            c = cands[tk]
            st, ch, wt = h["status"], h.get("change"), h.get("weight") or 0
            pts = 0
            if st == "Neu":
                pts = 12 * w
                txt = f"{inv['name']} hat die Aktie im {quarter(inv['period'])} neu gekauft, Wert {fmt_money(h['value'])}."
            elif st == "Aufgestockt" and ch is not None and ch >= 0.2:
                pts = 8 * w
                txt = f"{inv['name']} hat die Position im {quarter(inv['period'])} um {apct(ch)} aufgestockt."
            elif st == "Aufgestockt":
                pts = 3 * w
                txt = f"{inv['name']} hat die Position leicht um {apct(ch or 0)} aufgestockt."
            elif st == "Reduziert" and ch is not None and ch <= -0.25:
                pts = -6 * w
                txt = f"{inv['name']} hat die Position um {apct(ch)} verkleinert."
            elif st == "Verkauft":
                pts = -8 * w
                txt = f"{inv['name']} hat die Aktie im {quarter(inv['period'])} komplett verkauft."
            else:
                continue
            if pts > 0 and wt >= 0.03:
                pts += 3
                txt = txt + f" Sie macht dort {wt * 100:.1f} % des Portfolios aus.".replace(".", ",", 1)
            c["inst"] += pts
            c["reasons"].append((pts, txt))
            c["names"].append(h["issuer"])
            if pts > 0:
                buyers[tk].append(inv["name"])
                note_date(c, inv["filed"])
            c["evidence"].append({"kind": "13F", "text": f"{inv['name']}: {st}"})
    for tk, names in buyers.items():
        if len(set(names)) >= 2:
            cands[tk]["inst"] += 6
            cands[tk]["reasons"].append((6, f"{len(set(names))} der beobachteten Investoren kaufen gleichzeitig."))
    for c in cands.values():
        c["inst"] = max(-15, min(30, c["inst"]))

    # ------------------------------------------------------------ Congress (filed in the last 90 days)
    trades = load("trades.json", {"trades": []})["trades"]
    perf = {m["member"]: m for m in (load("performance.json", {"members": []}) or {"members": []})["members"]}
    cut90 = (today - dt.timedelta(days=90)).isoformat()
    cong = defaultdict(lambda: {"buy": set(), "sell": set(), "good": set(), "vol": 0.0})
    for t in trades:
        if not t.get("ticker") or (t.get("filed") or "") < cut90 or t.get("asset_type") not in ("ST", "Stock"):
            continue
        g = cong[t["ticker"]]
        mid = ((t.get("amount_min") or 0) + (t.get("amount_max") or t.get("amount_min") or 0)) / 2
        if t["type"] == "Kauf":
            g["buy"].add(t["member"])
            g["vol"] += mid
            m = perf.get(t["member"])
            if m and m["ranked"] and m["avg_excess"] > 0:
                g["good"].add(t["member"])
            note_date(cands[t["ticker"]], t["filed"])
        elif t["type"] in ("Verkauf", "Teilverkauf"):
            g["sell"].add(t["member"])
        cands[t["ticker"]]["names"].append(t["asset"])
    for tk, g in cong.items():
        c = cands[tk]
        b, sl = len(g["buy"]), len(g["sell"] - g["buy"])
        c["congress"] = max(-15, min(20, 5 * b - 4 * sl + 3 * len(g["good"])))
        if b:
            who = ", ".join(sorted(g["buy"])[:3]) + (" und weitere" if b > 3 else "")
            extra = f" Darunter {len(g['good'])} mit überdurchschnittlicher Trefferbilanz." if g["good"] else ""
            c["reasons"].append((5 * b, f"{b} Kongressmitglied{'er' if b > 1 else ''} ({who}) {'haben' if b > 1 else 'hat'} in den letzten 90 Tagen gekauft.{extra}"))
        if sl:
            c["reasons"].append((-4 * sl, f"{sl} Kongressmitglied{'er' if sl > 1 else ''} {'haben' if sl > 1 else 'hat'} in den letzten 90 Tagen verkauft."))

    # ------------------------------------------------------------ price trend for promising and weak names
    pre = {tk: c["insider"] + c["inst"] + c["congress"] for tk, c in cands.items()}
    check = [tk for tk, v in sorted(pre.items(), key=lambda kv: -kv[1]) if v >= 12][:220] + \
            [tk for tk, v in sorted(pre.items(), key=lambda kv: kv[1]) if v <= -10][:60]
    log(f"candidates: {len(cands)}, price checks: {len(check)}")
    picks = []
    for tk in dict.fromkeys(check):
        sym = tk.strip().upper().replace(".", "-")
        q = quote(sym)
        time.sleep(0.12)
        if not q or q["type"] not in ("EQUITY", "") or q["price"] < 2:
            continue  # ETFs, funds, penny stocks and unknown symbols are skipped
        c = cands[tk]
        closes = q["closes"]
        sma200 = sum(closes[-200:]) / len(closes[-200:])
        above = q["price"] > sma200
        r3m = q["price"] / closes[-63] - 1 if len(closes) > 63 else None
        trend = 5 if above else -5
        if r3m is not None and r3m > 0.4:
            trend -= 3
            c["reasons"].append((-0.5, f"Die Aktie ist in drei Monaten schon um {apct(r3m)} gestiegen, ein Teil des Signals ist womöglich eingepreist."))
        elif r3m is not None and r3m < -0.3:
            trend -= 3
            c["reasons"].append((-0.6, f"Die Aktie hat in drei Monaten {apct(r3m)} verloren, der Abwärtstrend ist noch nicht gebrochen."))
        if above and (r3m or 0) > 0:
            trend += 3
        c["trend"] = max(-10, min(8, trend))
        c["reasons"].append((0.1 if above else -0.1, f"Der Kurs liegt {apct(q['price'] / sma200 - 1)} {'über' if above else 'unter'} dem 200 Tage Durchschnitt."))
        p0 = close_on(q, c["first"]) if c["first"] else None
        score = round(c["insider"] + c["inst"] + c["congress"] + c["trend"], 1)
        names = [n for n in c["names"] if n]
        picks.append({
            "ticker": tk, "name": q["name"] or (names[0] if names else tk), "score": score,
            "components": {k: round(c[k], 1) for k in ("insider", "inst", "congress", "trend")},
            "reasons": list(dict.fromkeys(t for _, t in sorted(c["reasons"], key=lambda r: -r[0] if score >= 0 else r[0]))), "price": q["price"],
            "change_3m": round(r3m, 4) if r3m is not None else None, "above_200": above,
            "dist_200": round(q["price"] / sma200 - 1, 4), "first_signal": c["first"],
            "since_signal": round(q["price"] / p0 - 1, 4) if p0 else None,
            "spark": [round(x, 2) for x in closes[-130::2]],
        })

    def rating(sc):
        return "Starkes Kaufsignal" if sc >= 45 else "Kaufsignal" if sc >= 30 else "Beobachten" if sc >= 18 else None

    buys = sorted([p for p in picks if rating(p["score"]) and p["components"]["insider"] + p["components"]["inst"] + p["components"]["congress"] > 0],
                  key=lambda p: -p["score"])[:25]
    for p in buys:
        p["rating"] = rating(p["score"])
    warns = sorted([p for p in picks if p["score"] <= -12], key=lambda p: p["score"])[:12]
    for p in warns:
        p["rating"] = "Vorsicht"
    out = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "market": market_context(), "buys": buys, "warnings": warns,
        "inputs": {"insider_since": cut60, "congress_since": cut90, "f13_period": latest,
                   "investors": [i["name"] for i in inst["investors"] if i["key"] in CONVICTION and i["period"] >= fresh_cut and not i.get("notice_period")]},
    }
    (DATA / "signals.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    log(f"buys: {len(buys)}, warnings: {len(warns)}")


def quarter(period):
    d = dt.date.fromisoformat(period)
    return f"{(d.month - 1) // 3 + 1}. Quartal {d.year}"


if __name__ == "__main__":
    main()
