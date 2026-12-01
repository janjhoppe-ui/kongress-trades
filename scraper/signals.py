#!/usr/bin/env python3
"""Live recommendations: insider purchases, 13F changes of concentrated investors, Congress trades,
four technical tools (200 day line, RSI, MACD, Point & Figure) and news headlines combined into
one transparent score per stock (see model.py). Output: data/signals.json.
This is a screening tool, not investment advice. The method without news is tested in backtest.py."""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402
import ta  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
s = requests.Session()
s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(name, default=None):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def quote(symbol, rng="2y"):
    for host in ("query1", "query2"):
        try:
            if rng.startswith("since:"):  # daily closes from a start date; range=max would return monthly data
                p0 = int(dt.datetime.fromisoformat(rng[6:]).replace(tzinfo=dt.timezone.utc).timestamp())
                params = {"period1": p0, "period2": int(time.time()), "interval": "1d"}
            else:
                params = {"range": rng, "interval": "1d"}
            r = s.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}", params=params, timeout=30)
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
        q = res["indicators"]["quote"][0].get("close") or []
        pairs = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(), c) for t, c in zip(res.get("timestamp") or [], q) if c]
        if len(pairs) < 60:
            return None
        meta = res["meta"]
        return {"type": meta.get("instrumentType", ""), "name": meta.get("longName") or meta.get("shortName") or "",
                "price": meta.get("regularMarketPrice") or pairs[-1][1],
                "dates": [d for d, _ in pairs], "closes": [c for _, c in pairs]}
    return None


def news(ticker, days=14):
    try:
        r = s.get("https://query1.finance.yahoo.com/v1/finance/search", params={"q": ticker, "newsCount": 12, "quotesCount": 0}, timeout=30)
        items = r.json().get("news", []) if r.ok else []
    except (requests.RequestException, ValueError):
        return []
    cut = time.time() - days * 86400
    out = []
    for n in items:
        if (n.get("providerPublishTime") or 0) < cut:
            continue
        rel = n.get("relatedTickers") or []
        if rel and ticker not in rel and ticker.replace(".", "-") not in rel:
            continue
        out.append({"title": n.get("title", ""), "publisher": n.get("publisher", ""), "link": n.get("link", ""),
                    "time": dt.datetime.fromtimestamp(n["providerPublishTime"], dt.timezone.utc).isoformat(timespec="minutes"),
                    "tone": model.headline_tone(n.get("title", ""))})
    return out


def close_on(q, day):
    for d, c in zip(reversed(q["dates"]), reversed(q["closes"])):
        if d <= day:
            return c
    return None


def market_context():
    m = load("markets.json")
    if not m:
        return None
    out, lines = {}, []
    for x in m["markets"]:
        h = [c for _, c in x["history"]]
        if len(h) < 60:
            continue
        t = ta.technicals(h[-400:] + ([x["price"]] if x["price"] != h[-1] else []))
        out[x["name"]] = {"dist_200": t["price"] / t["sma200"] - 1, "above_200": t["above_200"], "rsi": t["rsi"],
                          "macd": "buy" if t["macd"] and t["macd"]["hist"] > 0 else "sell",
                          "pnf": t["pnf"]["signal"] if t["pnf"] else None, "change_1m": x.get("change_1m")}
    spx = out.get("S&P 500")
    if spx:
        pos = sum([spx["above_200"], spx["macd"] == "buy", spx["pnf"] == "buy"])
        state = "positiv" if pos >= 2 else "negativ"
        lines.append(f"Der S&P 500 liegt {model.apct(spx['dist_200'])} {'über' if spx['above_200'] else 'unter'} seiner 200 Tage Linie, "
                     f"der RSI steht bei {spx['rsi']:.0f}, der MACD zeigt {'aufwärts' if spx['macd'] == 'buy' else 'abwärts'} und "
                     f"Point and Figure meldet {'ein Kaufsignal' if spx['pnf'] == 'buy' else 'ein Verkaufssignal' if spx['pnf'] == 'sell' else 'kein Signal'}. "
                     f"Das technische Gesamtbild des Marktes ist damit {state}.")
        lines.append("Neue Käufe sollten in diesem Umfeld eher klein und gestaffelt erfolgen." if state == "negativ"
                     else "In einem intakten Aufwärtstrend haben Kaufsignale einzelner Aktien Rückenwind.")
    for name in ("Gold", "Bitcoin"):
        x = out.get(name)
        if x:
            lines.append(f"{name} liegt {model.apct(x['dist_200'])} {'über' if x['above_200'] else 'unter'} der 200 Tage Linie.")
    return {"items": out, "text": " ".join(lines)}


def main():
    today = dt.date.today()
    cands = defaultdict(lambda: {"insider": 0.0, "inst": 0.0, "congress": 0.0, "tech": 0.0, "news": 0.0,
                                 "reasons": [], "names": [], "first": None})

    def note(c, d):
        if d and (c["first"] is None or d < c["first"]):
            c["first"] = d

    # insider purchases of the last 60 days
    ins = load("insiders.json", {"trades": []})
    cut60 = (today - dt.timedelta(days=60)).isoformat()
    by_t = defaultdict(list)
    for t in ins["trades"]:
        if t.get("ticker") and t.get("type", "Kauf") == "Kauf" and t.get("date", "") >= cut60:
            by_t[t["ticker"]].append(t)
    for tk, rows in by_t.items():
        c = cands[tk]
        c["insider"], r = model.insider_points(rows)
        c["reasons"] += r
        c["names"].append(rows[0]["issuer"])
        for x in rows:
            note(c, x.get("filed") or x["date"])

    # 13F changes in the latest fresh filings
    inst = load("institutions.json", {"investors": []})
    latest = max((i["period"] for i in inst["investors"]), default="")
    fresh = (dt.date.fromisoformat(latest) - dt.timedelta(days=100)).isoformat() if latest else ""
    ev = defaultdict(list)
    used = []
    for inv in inst["investors"]:
        if inv["key"] not in model.CONVICTION or inv["period"] < fresh or inv.get("notice_period"):
            continue
        used.append(inv["name"])
        for h in inv["holdings"] + inv["exits"]:
            if h.get("ticker") and not h.get("put_call"):
                ev[h["ticker"]].append({"investor": inv["name"], "key": inv["key"], "status": h["status"], "change": h.get("change"),
                                        "weight": h.get("weight"), "value": h["value"], "period": inv["period"], "filed": inv["filed"]})
                cands[h["ticker"]]["names"].append(h["issuer"])
    for tk, events in ev.items():
        c = cands[tk]
        c["inst"], r = model.inst_points(events)
        c["reasons"] += r
        if c["inst"] > 0:
            note(c, min(e["filed"] for e in events))

    # Congress trades filed in the last 90 days
    trades = load("trades.json", {"trades": []})["trades"]
    perf = {m["member"]: m for m in (load("performance.json") or {"members": []})["members"]}
    cut90 = (today - dt.timedelta(days=90)).isoformat()
    cong = defaultdict(lambda: {"buy": set(), "sell": set(), "good": set()})
    for t in trades:
        if not t.get("ticker") or (t.get("filed") or "") < cut90 or t.get("asset_type") not in ("ST", "Stock"):
            continue
        g = cong[t["ticker"]]
        if t["type"] == "Kauf":
            g["buy"].add(t["member"])
            m = perf.get(t["member"])
            if m and m["ranked"] and m["avg_excess"] > 0:
                g["good"].add(t["member"])
            note(cands[t["ticker"]], t["filed"])
        elif t["type"] in ("Verkauf", "Teilverkauf"):
            g["sell"].add(t["member"])
    for tk, g in cong.items():
        c = cands[tk]
        c["congress"], r = model.congress_points(g["buy"], g["sell"], g["good"])
        c["reasons"] += r

    # prices and technical analysis for promising and weak names
    pre = {tk: c["insider"] + c["inst"] + c["congress"] for tk, c in cands.items()}
    check = [tk for tk, v in sorted(pre.items(), key=lambda kv: -kv[1]) if v >= 10][:240] + \
            [tk for tk, v in sorted(pre.items(), key=lambda kv: kv[1]) if v <= -8][:60]
    log(f"candidates: {len(cands)}, price checks: {len(check)}")
    rows = []
    for tk in dict.fromkeys(check):
        q = quote(tk.strip().upper().replace(".", "-"))
        time.sleep(0.12)
        if not q or q["type"] not in ("EQUITY", "") or q["price"] < 2:
            continue
        c = cands[tk]
        closes = q["closes"] + ([q["price"]] if abs(q["price"] - q["closes"][-1]) > 1e-9 else [])
        t = ta.technicals(closes)
        c["tech"], r, flags = model.tech_points(t)
        c["reasons"] += r
        rows.append((tk, q, t, flags, closes))

    # news for the strongest and weakest candidates
    ranked = sorted(rows, key=lambda x: -(pre[x[0]] + cands[x[0]]["tech"]))
    with_news = {x[0] for x in ranked[:45]} | {x[0] for x in ranked[-15:]}
    shorts = (load("shorts.json") or {}).get("data", {})
    # sector strength from the hourly sector rotation: is the stock's sector weaker than the market?
    sec_of = (load("sectors.json") or {}).get("tickers", {})
    try:
        sic = json.loads((DATA / "cache" / "sic.json").read_text())
    except (OSError, ValueError):
        sic = {}
    rot = {x["sector"]: x for x in ((load("markets.json") or {}).get("rotation") or {}).get("sectors", [])}

    def sector_state(tk):
        sec = sec_of.get(tk) or (sic.get(tk) or {}).get("sector")
        r = rot.get(sec)
        return sec, (r["name"] if r else None), (r["rel"].get("1m") if r else None)
    picks = []
    for tk, q, t, flags, closes in rows:
        c = cands[tk]
        items = news(tk) if tk in with_news else []
        if tk in with_news:
            time.sleep(0.15)
        c["news"], r = model.news_points(items)
        c["reasons"] += r
        si = shorts.get(tk)
        if si and si.get("dtc") is not None and (si["dtc"] >= 8 or si.get("change", 0) >= 0.25):
            dtc = f"{si['dtc']:.1f}".replace(".", ",")
            txt = f"Leerverkäufer sind stark engagiert. Es bräuchte {dtc} Handelstage, um alle Leerverkaufspositionen einzudecken."
            if si.get("change", 0) >= 0.25:
                txt += f" Die Position ist zuletzt um {model.apct(si['change'])} gestiegen."
            c["reasons"].append((-0.15, txt))
        score = round(model.combine(c), 1)
        p0 = close_on(q, c["first"]) if c["first"] else None
        names = [n for n in c["names"] if n]
        reasons = sorted(c["reasons"], key=lambda x: -x[0] if score >= 0 else x[0])
        picks.append({
            "ticker": tk, "name": q["name"] or (names[0] if names else tk), "score": score,
            "components": {k: round(c[k] * (model.WEIGHTS.get(k, 1.0) if k != "tech" else 1.0), 1) for k in ("insider", "inst", "congress", "tech", "news")},
            "eligible": model.eligible(flags),
            "reasons": list(dict.fromkeys(x[1] for x in reasons)), "price": t["price"],
            "change_3m": round(t["r3m"], 4) if t["r3m"] is not None else None, "above_200": t["above_200"],
            "dist_200": round(t["price"] / t["sma200"] - 1, 4), "first_signal": c["first"],
            "since_signal": round(t["price"] / p0 - 1, 4) if p0 else None,
            "tech": {"rsi": round(t["rsi"], 1) if t["rsi"] is not None else None,
                     "macd_hist": round(t["macd"]["hist"], 4) if t["macd"] else None, "flags": flags, "pnf": t["pnf"]},
            "news": items[:6], "short": shorts.get(tk),
            "sector": sector_state(tk)[0], "sector_etf": sector_state(tk)[1], "sector_rel1m": sector_state(tk)[2],
            "contra": bool(c["insider"] > 0 and sector_state(tk)[2] is not None and sector_state(tk)[2] < 0),
            "spark": [round(x, 2) for x in closes[-130::2]],
        })

    buys = sorted([p for p in picks if model.rating(p["score"]) and p["eligible"] and
                   p["components"]["insider"] + p["components"]["inst"] + p["components"]["congress"] > 0],
                  key=lambda p: -p["score"])[:25]
    for p in buys:
        p["rating"] = model.rating(p["score"])
    warns = sorted([p for p in picks if p["score"] <= -12], key=lambda p: p["score"])[:12]
    for p in warns:
        p["rating"] = "Vorsicht"
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "market": market_context(),
           "buys": buys, "warnings": warns,
           "contra": sorted([p for p in picks if p["contra"]], key=lambda p: (-p["components"]["insider"], -p["score"]))[:25],
           "inputs": {"insider_since": cut60, "congress_since": cut90, "f13_period": latest, "investors": used}}
    (DATA / "signals.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    log(f"buys: {len(buys)}, warnings: {len(warns)}")


if __name__ == "__main__":
    main()
