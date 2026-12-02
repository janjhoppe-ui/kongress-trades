#!/usr/bin/env python3
"""Live model portfolios (paper trading) started on the first run, rebalanced at the first run of
every calendar month, never adjusted afterwards:

  modell      the 10 highest scoring buy candidates of the current model (data/signals.json)
  investoren  the 10 stocks with the strongest new or enlarged positions of the concentrated
              investors in the latest 13F filings (model.inst_points), nothing else

Each pick is bought at the latest close and held until the next month start; SPY is tracked the
same way. Output: data/paper.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics as st
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model  # noqa: E402
import signals  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "paper.json"
N = 10
NAMES = {"modell": "Aktuelles Modell", "investoren": "Nur große Investoren folgen"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(name, default=None):
    p = DATA / name
    return json.loads(p.read_text()) if p.exists() else default


def picks_model():
    sig = load("signals.json", {"buys": []})
    return [{"ticker": p["ticker"], "name": p["name"], "score": p["score"]} for p in sig.get("buys", [])[:N]]


def picks_investors():
    inst = load("institutions.json", {"investors": []})
    latest = max((i["period"] for i in inst["investors"]), default="")
    fresh = (dt.date.fromisoformat(latest) - dt.timedelta(days=100)).isoformat() if latest else ""
    ev, names = defaultdict(list), {}
    for i in inst["investors"]:
        if i["key"] not in model.CONVICTION or i["period"] < fresh or i.get("notice_period"):
            continue
        for h in i["holdings"] + i["exits"]:
            if h.get("ticker") and not h.get("put_call"):
                ev[h["ticker"]].append({"investor": i["name"], "key": i["key"], "status": h["status"], "change": h.get("change"),
                                        "weight": h.get("weight"), "value": h["value"], "period": i["period"]})
                names[h["ticker"]] = h["issuer"]
    scored = [(model.inst_points(e)[0], sum(x["value"] for x in e), tk) for tk, e in ev.items()]
    scored = [s for s in scored if s[0] > 0]
    scored.sort(reverse=True)
    return [{"ticker": tk, "name": names[tk].title(), "score": round(p, 1)} for p, _, tk in scored[:N]]


def price(tk):
    """Latest price, two attempts."""
    for _ in range(2):
        q = signals.quote(tk.replace(".", "-"), rng="3mo")
        if q:
            return q["price"]
        time.sleep(0.5)
    return None


def main():
    today = dt.date.today()
    month = today.strftime("%Y-%m")
    db = load("paper.json") or {"start": today.isoformat(), "strategies": {}}
    spy = price("SPY")
    for key, fn in (("modell", picks_model), ("investoren", picks_investors)):
        s = db["strategies"].setdefault(key, {"name": NAMES[key], "history": [], "current": None})
        cur = s["current"]
        # value the open positions
        if cur:
            for p in cur["picks"]:
                px = price(p["ticker"])
                time.sleep(0.1)
                if px:
                    p["last"] = px
            rets = [p["last"] / p["entry"] - 1 for p in cur["picks"] if p.get("entry") and p.get("last")]
            cur["ret"] = round(st.mean(rets), 5) if rets else 0.0
            cur["spy_ret"] = round(spy / cur["spy_entry"] - 1, 5) if spy and cur.get("spy_entry") else 0.0
            cur["updated"] = today.isoformat()
        # rebalance at the first run of a new month (or start)
        if not cur or cur["month"] != month:
            if cur:
                s["history"].append({k: cur[k] for k in ("month", "opened", "ret", "spy_ret")} | {"picks": [p["ticker"] for p in cur["picks"]]})
            new = []
            for p in fn():
                px = price(p["ticker"])
                time.sleep(0.1)
                if px:
                    new.append({**p, "entry": px, "last": px})
            s["current"] = {"month": month, "opened": today.isoformat(), "picks": new, "spy_entry": spy, "ret": 0.0, "spy_ret": 0.0,
                            "updated": today.isoformat()}
            log(f"{key}: opened {len(new)} positions for {month}")
        eq = eq_s = 1.0
        for h in s["history"]:
            eq *= 1 + h["ret"]
            eq_s *= 1 + h["spy_ret"]
        eq *= 1 + s["current"]["ret"]
        eq_s *= 1 + s["current"]["spy_ret"]
        s["total"], s["spy_total"] = round(eq - 1, 5), round(eq_s - 1, 5)
    db["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    OUT.write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
