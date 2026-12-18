#!/usr/bin/env python3
"""Paper portfolio "Momentum Trade Republic", running forward from its start day without real money.

Rules, fixed on the start day and not changed afterwards
  1. Signals are the current positions of the paper model with momentum (data/paper_model.json, live):
     insider purchase of at least 100k $, market value 100 Mio. to 2 Bn. $, price at least 2 $, and the
     price rose by more than 10 % in the month before the filing.
  2. Only stocks that can be traded at Trade Republic are bought. Trade Republic trades on the LS
     Exchange; a stock counts as tradable if it appears in the post trade files of the LS Exchange
     (download area of ls-x.de), collected every day since the start. ISINs are mapped to tickers
     with OpenFIGI. The list itself stays in the gitignored cache and is not published.
  3. Purchase at the close of the trading day after the filing, held 63 trading days (3 months), then
     sold at the close. Equal weights, costs of 0.25 % per purchase and per sale.
  4. On the start day the signals that were already open are taken over at the latest close and kept
     until the end of their original 63 trading days ("Startbestand").
Output: data/tr_momentum.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import statistics as st
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import signals  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
LSX = DATA / "cache" / "lsx"
OUT = DATA / "tr_momentum.json"
HOLD = 63
COST = 0.0025
LSX_FILES = ["lsxposttradeequity", "lsxposttradeequityprevious"]
UA = {"User-Agent": "Mozilla/5.0 (private research, one download per day)"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def tradable():
    """ISINs traded on the LS Exchange, collected over all days since the start, mapped to tickers."""
    LSX.mkdir(parents=True, exist_ok=True)
    f_isin, f_map = LSX / "isins.txt", LSX / "isin_ticker.json"
    isins = set(f_isin.read_text().split()) if f_isin.exists() else set()
    fresh = f_isin.exists() and dt.date.fromtimestamp(f_isin.stat().st_mtime) == dt.date.today()
    for name in ([] if fresh else LSX_FILES):  # at most one download per day
        try:
            r = requests.get(f"https://www.ls-x.de/_rpc/json/.lstc/instrument/list/{name}", headers=UA, timeout=120)
            if r.ok:
                isins |= {row["ISIN"] for row in csv.DictReader(io.StringIO(r.text), delimiter=";") if row.get("ISIN")}
        except requests.RequestException as e:
            log("LS download failed", name, e)
        time.sleep(3)
    f_isin.write_text("\n".join(sorted(isins)))
    mp = json.loads(f_map.read_text()) if f_map.exists() else {}
    todo = [i for i in sorted(isins) if i.startswith("US") and i not in mp]
    for k in range(0, len(todo), 10):
        batch = todo[k:k + 10]
        for _ in range(4):
            try:
                r = requests.post("https://api.openfigi.com/v3/mapping", timeout=30,
                                  json=[{"idType": "ID_ISIN", "idValue": i, "exchCode": "US"} for i in batch])
            except requests.RequestException:
                time.sleep(15)
                continue
            if r.status_code == 429:
                time.sleep(30)
                continue
            if r.ok:
                for i, res in zip(batch, r.json()):
                    d = res.get("data") or []
                    mp[i] = d[0]["ticker"].replace("/", ".") if d else None
            break
        f_map.write_text(json.dumps(mp))
        time.sleep(2.6)
    tk = {t for t in mp.values() if t}
    log(f"Trade Republic list: {len(isins)} ISINs, {len(tk)} US tickers")
    return tk


def trading_days_after(q, day):
    return [k for k, d in enumerate(q["dates"]) if d > day]


def main():
    today = dt.date.today().isoformat()
    pm = json.loads((DATA / "paper_model.json").read_text())
    st_ = json.loads(OUT.read_text()) if OUT.exists() else {
        "name": "Momentum Trade Republic", "start": today, "hold": HOLD, "cost": COST, "positions": [], "closed": [], "nav": [], "bench": {}, "skipped": []}
    tr = tradable()
    try:  # stocks the LS list shows but the app itself does not offer, kept by hand
        tr -= set(json.loads((DATA / "tr_exclude.json").read_text()).get("tickers", {}))
    except (OSError, ValueError):
        pass
    if len(tr) < 300:
        log("Trade Republic list too small, no new purchases today")
        tr = None
    quotes = {}

    def q_of(tk):
        if tk not in quotes:
            quotes[tk] = signals.quote(tk.replace(".", "-"), rng="6mo")
            time.sleep(1.5)
        return quotes[tk]

    known = {(p["ticker"], p["filed"]) for p in st_["positions"] + st_["closed"]}
    held = {p["ticker"] for p in st_["positions"]}
    skipped = []
    # ---------------------------------------------------------------- new purchases
    for x in pm.get("live", []):
        if not x.get("momentum") or not x.get("entry") or (x["ticker"], x["filed"]) in known or x["ticker"] in held:
            continue
        if tr is None:
            continue
        if x["ticker"] not in tr:
            skipped.append({"ticker": x["ticker"], "name": x["name"], "filed": x["filed"]})
            continue
        start_stock = x["entry"] < st_["start"]
        if start_stock and not st_["nav"] == []:
            continue  # only on the very first run older signals are taken over
        q = q_of(x["ticker"])
        if not q:
            continue
        if start_stock:
            entry, px = q["dates"][-1], q["closes"][-1]
            left = x["days_left"]
        else:
            if x["entry"] not in q["dates"]:
                continue
            entry, px = x["entry"], q["closes"][q["dates"].index(x["entry"])]
            left = HOLD
        st_["positions"].append({"ticker": x["ticker"], "name": x["name"], "filed": x["filed"], "entry": entry, "entry_price": px, "left_at_entry": left,
                                 "last_date": entry, "last_price": px, "price": px, "start_stock": start_stock, "mom": x.get("mom"), "roles": x.get("roles", "")})
        held.add(x["ticker"])
        log("kauf", x["ticker"], entry, px, "Startbestand" if start_stock else "")
    # ---------------------------------------------------------------- valuation and sales
    rets, still = [], []
    for p in st_["positions"]:
        q = q_of(p["ticker"])
        if not q:
            still.append(p)
            continue
        after_entry = trading_days_after(q, p["entry"])
        end_k = after_entry[p["left_at_entry"] - 1] if len(after_entry) >= p["left_at_entry"] else None
        new = [k for k in trading_days_after(q, p["last_date"]) if end_k is None or k <= end_k]
        first = p["last_date"] == p["entry"] and p["last_price"] == p["entry_price"] and not p.get("valued")
        r = 0.0
        if new:
            k = new[-1]
            r = q["closes"][k] / p["last_price"] - 1
            p["last_date"], p["last_price"] = q["dates"][k], q["closes"][k]
        if first:
            r -= COST
            p["valued"] = True
        p["price"] = p["last_price"]
        p["ret"] = round(p["last_price"] / p["entry_price"] - 1, 4)
        p["days_left"] = max(0, p["left_at_entry"] - len(after_entry))
        if end_k is not None and p["last_date"] == q["dates"][end_k]:
            r -= COST
            p["exit"], p["exit_price"] = p["last_date"], p["last_price"]
            st_["closed"].append(p)
            log("verkauf", p["ticker"], p["exit"], p["ret"])
        else:
            still.append(p)
        if new or first:
            rets.append(r)
    st_["positions"] = still
    nav = st_["nav"][-1][1] if st_["nav"] else 1.0
    if rets:
        nav *= 1 + st.mean(rets)
    day = max([p["last_date"] for p in st_["positions"] + st_["closed"]] + [st_["nav"][-1][0] if st_["nav"] else today])
    if st_["nav"] and st_["nav"][-1][0] == day:
        st_["nav"][-1] = [day, round(nav, 5)]
    else:
        st_["nav"].append([day, round(nav, 5)])
    for b in ("IWM", "SPY"):
        q = q_of(b)
        if not q:
            continue
        bs = st_["bench"].setdefault(b, {"start_date": q["dates"][-1], "start": q["closes"][-1]})
        bs["date"], bs["price"] = q["dates"][-1], q["closes"][-1]
        bs["ret"] = round(bs["price"] / bs["start"] - 1, 4)
    if tr is not None:
        st_["skipped"] = skipped[:40]
    st_["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    st_["tradable_count"] = len(tr) if tr else st_.get("tradable_count")
    OUT.write_text(json.dumps(st_, ensure_ascii=False, separators=(",", ":")))
    log(f"Depot {nav - 1:+.2%}, {len(st_['positions'])} offen, {len(st_['closed'])} geschlossen, {len(skipped)} nicht handelbar")


if __name__ == "__main__":
    main()
