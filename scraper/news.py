#!/usr/bin/env python3
"""News page: headlines that can move stocks, themes with a forecast from past cases, and the
typical reaction per kind of headline measured on the site's own archive.

  feed       Yahoo Finance headlines of the last 3 days for large US stocks, the theme stocks and
             the top buy candidates. Each headline gets categories by keyword and a tone.
  archive    data/news_archive.json keeps every headline for a year. Once a headline is five
             trading days old, the stock's return over 1 and 5 trading days after it, minus the
             S&P 500, is stored. From that the typical reaction per category is computed.
  themes     data/themes.json is maintained by hand. For every theme the returns of the past
             comparison cases (analogs) are recomputed from Yahoo prices, plus current headlines.
Output: data/news.json, data/news_archive.json
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics as st
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "news.json"
ARCHIVE = DATA / "news_archive.json"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (KongressTrades research site)"
WATCH = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "BRK-B", "JPM", "LLY", "V", "WMT", "XOM",
         "UNH", "NFLX", "DIS", "AMD", "PLTR", "COST", "BA", "INTC", "NKE", "PFE", "MRNA", "COIN", "MSTR", "SMCI", "ORCL", "CRM"]
CATS = [  # order = priority for the main category
    ("Übernahme", r"\b(merg\w*|acqui\w*|takeover|buyout|to buy\b|deal to buy|bid for|tie-up|spin-?off)\b"),
    ("Zahlen", r"\b(earnings|quarter\w*|Q[1-4]\b|results|revenue|EPS|profit|beats?|miss(es|ed)?|sales)\b"),
    ("Prognose", r"\b(guidance|outlook|forecasts?|expects?|projects?|raises?|cuts?)\b"),
    ("Zulassung", r"\b(FDA|approv\w*|clinical|trial|phase [123I]+|drug)\b"),
    ("Recht", r"\b(lawsuit|sues?|sued|probe|investigat\w*|antitrust|DOJ|FTC|SEC\b|fined?|settle\w*|court|recall)\b"),
    ("Film und Medien", r"\b(box office|movie|film|premiere|streaming|subscribers|Disney\+|opening weekend)\b"),
    ("Analysten", r"\b(upgrade\w*|downgrade\w*|price target|rating|initiat\w*|overweight|underweight|outperform)\b"),
    ("Kapital", r"\b(buyback|repurchase|dividend|split|offering|IPO|stake|shares sale)\b"),
    ("Personal", r"\b(CEO|CFO|chief executive|resign\w*|steps? down|appoint\w*|hires?|succession)\b"),
    ("Politik und Zölle", r"\b(tariff\w*|Trump|White House|Congress|tax\w*|sanction\w*|export ban|China)\b"),
    ("Produkt", r"\b(launch\w*|unveil\w*|releases?|new model|rollout|robotaxi|chip|AI model)\b"),
]
CATS = [(n, re.compile(p, re.I)) for n, p in CATS]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, params=None):
    for i in range(3):
        try:
            r = S.get(url, params=params, timeout=30)
            if r.status_code == 429:
                time.sleep(10 * (i + 1))
                continue
            return r.json() if r.ok else None
        except (requests.RequestException, ValueError):
            time.sleep(3)
    return None


def search(q, n=10):
    d = get("https://query1.finance.yahoo.com/v1/finance/search", {"q": q, "newsCount": n, "quotesCount": 0})
    time.sleep(0.4)
    return (d or {}).get("news", [])


def chart(ticker, start="2014-01-01"):
    p1 = int(dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc).timestamp())
    d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}", {"period1": p1, "period2": int(time.time()), "interval": "1d"})
    time.sleep(0.3)
    try:
        r = d["chart"]["result"][0]
        closes = r["indicators"].get("adjclose", [{}])[0].get("adjclose") or r["indicators"]["quote"][0]["close"]
        rows = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat(), c) for t, c in zip(r["timestamp"], closes) if c]
        return rows
    except (TypeError, KeyError, IndexError):
        return []


def categories(title):
    return [n for n, rx in CATS if rx.search(title)]


def fwd(rows, day, k):
    """Return from the last close before `day` to k trading days later (counting `day` itself as day 1)."""
    dates = [d for d, _ in rows]
    i = next((j for j in range(len(dates) - 1, -1, -1) if dates[j] < day), None)
    if i is None or i + k >= len(rows):
        return None
    return rows[i + k][1] / rows[i][1] - 1


def pre(rows, day, k):
    dates = [d for d, _ in rows]
    i = next((j for j in range(len(dates) - 1, -1, -1) if dates[j] < day), None)
    if i is None or i - k < 0:
        return None
    return rows[i][1] / rows[i - k][1] - 1


# ---------------------------------------------------------------- themes
def themes(spy):
    cfg = json.loads((DATA / "themes.json").read_text())
    out, cache = [], {}
    for t in cfg["themes"]:
        res = []
        for a in t["analogs"]:
            rows = cache.setdefault(a["ticker"], chart(a["ticker"]))
            if not rows:
                log("no prices for", a["ticker"])
                continue
            r = {"label": a["label"], "ticker": a["ticker"], "date": a["date"], "pre": pre(rows, a["date"], 20), "ret": {}, "excess": {}}
            for name, k in t["windows"]:
                x, b = fwd(rows, a["date"], k), fwd(spy, a["date"], k)
                r["ret"][name] = None if x is None else round(x, 4)
                r["excess"][name] = None if x is None or b is None else round(x - b, 4)
            r["pre"] = None if r["pre"] is None else round(r["pre"], 4)
            res.append(r)
        stats = {}
        for name, _ in t["windows"]:
            xs = [r["ret"][name] for r in res if r["ret"][name] is not None]
            ex = [r["excess"][name] for r in res if r["excess"][name] is not None]
            if xs:
                stats[name] = {"n": len(xs), "avg": round(st.mean(xs), 4), "median": round(st.median(xs), 4), "hit": round(sum(x > 0 for x in xs) / len(xs), 3),
                               "min": round(min(xs), 4), "max": round(max(xs), 4), "excess": round(st.mean(ex), 4) if ex else None}
        rows = cache.setdefault(t["ticker"], chart(t["ticker"], "2025-01-01"))
        now = None
        if rows:
            now = {"price": round(rows[-1][1], 2), "day": rows[-1][0], "change_1d": round(rows[-1][1] / rows[-2][1] - 1, 4),
                   "change_1m": round(rows[-1][1] / rows[-22][1] - 1, 4) if len(rows) > 22 else None}
        rx = re.compile(t.get("match", "."), re.I)
        heads = []
        for n in search(t["query"], 12):
            if not rx.search(n.get("title", "")):
                continue
            heads.append({"title": n["title"], "publisher": n.get("publisher", ""), "link": n.get("link", ""),
                          "time": dt.datetime.fromtimestamp(n["providerPublishTime"], dt.timezone.utc).isoformat(timespec="minutes"),
                          "tone": model.headline_tone(n["title"])})
        heads.sort(key=lambda h: h["time"], reverse=True)
        days_to = (dt.date.fromisoformat(t["event_date"]) - dt.date.today()).days if t.get("event_date") else None
        out.append({k: t[k] for k in ("id", "title", "ticker", "event_date", "status", "summary", "scenarios", "analog_label", "base", "windows")}
                   | {"analogs": res, "stats": stats, "now": now, "headlines": heads[:6], "days_to": days_to})
        log(f"theme {t['id']}: {len(res)} analogs, {len(heads)} headlines")
    return out


# ---------------------------------------------------------------- feed and archive
def feed(extra):
    items, seen = [], set()
    cut = time.time() - 3 * 86400
    for tk in extra:
        for n in search(tk, 10):
            if n.get("uuid") in seen or (n.get("providerPublishTime") or 0) < cut:
                continue
            rel = [r.replace("-", ".") for r in (n.get("relatedTickers") or [])]
            t0 = tk.replace("-", ".")
            if rel and t0 not in rel:
                continue
            seen.add(n.get("uuid"))
            title = n.get("title", "")
            items.append({"id": n.get("uuid"), "ticker": t0, "tickers": rel[:4] or [t0], "title": title, "publisher": n.get("publisher", ""),
                          "link": n.get("link", ""), "time": dt.datetime.fromtimestamp(n["providerPublishTime"], dt.timezone.utc).isoformat(timespec="minutes"),
                          "cats": categories(title), "tone": model.headline_tone(title)})
    items.sort(key=lambda x: x["time"], reverse=True)
    return items


def update_archive(items, spy):
    arc = json.loads(ARCHIVE.read_text()) if ARCHIVE.exists() else {"items": []}
    have = {x["id"] for x in arc["items"]}
    for it in items:
        if it["id"] and it["id"] not in have:
            arc["items"].append({"id": it["id"], "t": it["ticker"], "d": it["time"][:10], "h": int(it["time"][11:13]), "c": it["cats"], "tone": it["tone"]})
    cut = (dt.date.today() - dt.timedelta(days=400)).isoformat()
    arc["items"] = [x for x in arc["items"] if x["d"] >= cut]
    # measure the reaction of headlines that are old enough
    todo = [x for x in arc["items"] if "r5" not in x and (dt.date.today() - dt.date.fromisoformat(x["d"])).days >= 9]
    prices = {}
    for tk in sorted({x["t"] for x in todo}):
        prices[tk] = chart(tk.replace(".", "-"), (dt.date.today() - dt.timedelta(days=420)).isoformat())
    for x in todo:
        rows = prices.get(x["t"])
        if not rows:
            continue
        # headlines after the US close (21 UTC) count for the next trading day
        day = x["d"] if x["h"] < 21 else (dt.date.fromisoformat(x["d"]) + dt.timedelta(days=1)).isoformat()
        r1, r5, b1, b5 = fwd(rows, day, 1), fwd(rows, day, 5), fwd(spy, day, 1), fwd(spy, day, 5)
        if None in (r1, r5, b1, b5):
            continue
        x["r1"], x["r5"] = round(r1 - b1, 4), round(r5 - b5, 4)
    ARCHIVE.write_text(json.dumps(arc, ensure_ascii=False, separators=(",", ":")))
    done = [x for x in arc["items"] if "r5" in x]
    stats = []
    for name, _ in CATS + [("Ohne Kategorie", None)]:
        xs = [x for x in done if (name in x["c"] if _ is not None else not x["c"])]
        if not xs:
            continue
        r1, r5 = [x["r1"] for x in xs], [x["r5"] for x in xs]
        pos = [x["r5"] for x in xs if x["tone"] > 0]
        neg = [x["r5"] for x in xs if x["tone"] < 0]
        stats.append({"cat": name, "n": len(xs), "r1": round(st.mean(r1), 4), "r5": round(st.mean(r5), 4), "abs5": round(st.mean(abs(v) for v in r5), 4),
                      "hit5": round(sum(v > 0 for v in r5) / len(r5), 3), "pos5": round(st.mean(pos), 4) if len(pos) >= 5 else None,
                      "neg5": round(st.mean(neg), 4) if len(neg) >= 5 else None, "n_pos": len(pos), "n_neg": len(neg)})
    return {"items": len(arc["items"]), "measured": len(done), "since": min((x["d"] for x in arc["items"]), default=None), "categories": stats}


def main():
    spy = chart("SPY", "2014-01-01")
    sig = json.loads((DATA / "signals.json").read_text()) if (DATA / "signals.json").exists() else {}
    cfg = json.loads((DATA / "themes.json").read_text())
    tickers = list(dict.fromkeys(WATCH + [t["ticker"] for t in cfg["themes"]] + [p["ticker"] for p in sig.get("buys", [])[:10]]))
    th = themes(spy)
    items = feed(tickers)
    arc = update_archive(items, spy)
    # the theme search often finds little, so the stock's own headlines that match the theme are added
    for t, c in zip(th, cfg["themes"]):
        rx = re.compile(c.get("match", "."), re.I)
        have = {h["title"] for h in t["headlines"]}
        t["headlines"] += [{k: it[k] for k in ("title", "publisher", "link", "time", "tone")} for it in items
                           if it["ticker"] == t["ticker"] and rx.search(it["title"]) and it["title"] not in have]
        t["headlines"] = sorted(t["headlines"], key=lambda h: h["time"], reverse=True)[:6]
    by_cat = {c["cat"]: c for c in arc["categories"]}
    for it in items:
        c = by_cat.get(it["cats"][0] if it["cats"] else "Ohne Kategorie")
        if c and c["n"] >= 20:
            it["typical"] = {"n": c["n"], "abs5": c["abs5"], "r5": c["r5"],
                             "dir5": c["pos5"] if it["tone"] > 0 else c["neg5"] if it["tone"] < 0 else None}
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "themes": th, "items": items[:150],
           "archive": arc, "tickers": len(tickers)}
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    log(f"news: {len(items)} headlines from {len(tickers)} stocks, archive {arc['items']} ({arc['measured']} measured)")


if __name__ == "__main__":
    main()
