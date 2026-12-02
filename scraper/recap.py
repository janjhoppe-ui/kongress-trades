#!/usr/bin/env python3
"""Daily recap: what changed on the site with today's update.

Compares the current data files with a snapshot stored at the previous run (inside data/recap.json)
and writes short German sentences. Runs as the last step of the daily workflow.
Output: data/recap.json
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "recap.json"
STATE = DATA / "recap_state.json"  # ids of the reports seen at the previous run, not loaded by the page


def load(name, default=None):
    p = DATA / name
    try:
        return json.loads(p.read_text()) if p.exists() else default
    except ValueError:
        return default


def de(x, d=1):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def money(v, cur="$"):
    if v >= 1e9:
        return f"{de(v / 1e9)} Mrd. {cur}"
    if v >= 1e6:
        return f"{de(v / 1e6)} Mio. {cur}"
    return f"{de(v / 1e3, 0)} Tsd. {cur}"


def pct(x, d=1):
    return ("+" if x > 0 else "−" if x < 0 else "") + de(abs(x) * 100, d) + " %"


def names(xs, n=3):
    xs = list(xs)
    s = ", ".join(xs[:n])
    if len(xs) > n:
        s += f" und {len(xs) - n} weitere"
    elif len(xs) > 1:
        s = ", ".join(xs[:-1]) + " und " + xs[-1]
    return s


def hid(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]


def unseen(rows, key, prev_ids, first_cut):
    """Rows not seen at the previous run; on the very first run the rows filed since first_cut."""
    ids = {hid(*key(x)): x for x in rows}
    if prev_ids is None:
        return [x for x in rows if x.get("filed", "") >= first_cut], list(ids)
    return [x for i, x in ids.items() if i not in prev_ids], list(ids)


def main():
    st_old = json.loads(STATE.read_text()) if STATE.exists() else {}
    st_new = {"date": dt.date.today().isoformat()}
    if st_old.get("date") == st_new["date"]:
        st_old = st_old.get("prev", {})
    first_cut = (dt.date.today() - dt.timedelta(days=3)).isoformat()
    recent = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    old = load("recap.json", {}) or {}
    prev = old.get("snapshot", {})
    rerun = prev.get("date") == dt.date.today().isoformat()
    if rerun:  # a second run on the same day compares with the same base as the first one
        prev = old.get("prev_snapshot", {})
    since = prev.get("date") or (dt.date.today() - dt.timedelta(days=1)).isoformat()
    snap = {"date": dt.date.today().isoformat()}
    items = []

    # markets
    m = load("markets.json")
    if m:
        parts = [f"{x['name']} {pct(x['change_1d'])}" for x in m["markets"] if x.get("change_1d") is not None]
        if parts:
            items.append({"area": "Märkte", "view": "maerkte", "text": "Tagesveränderung: " + ", ".join(parts) + "."})

    # congress
    t = load("trades.json")
    if t:
        rows = [x for x in t["trades"] if x.get("filed", "") >= recent]
        new, st_new["congress"] = unseen(rows, lambda x: (x.get("report_id"), x["asset"], x["date"], x["type"], x.get("amount")), set(st_old["congress"]) if "congress" in st_old else None, first_cut)
        if new:
            mem = sorted({x["member"] for x in new})
            stocks = [x for x in new if x.get("ticker")]
            big = max(stocks, key=lambda x: x.get("amount_max") or x.get("amount_min") or 0, default=None)
            s = f"{len(new)} {'neue Meldung' if len(new) == 1 else 'neue Meldungen'} von {len(mem)} {'Abgeordnetem' if len(mem) == 1 else 'Abgeordneten'} ({names(mem)})."
            if big:
                s += f" Größter Posten ist ein {big['type']} von {big['ticker']} durch {big['member']} über {big['amount']}."
            items.append({"area": "Kongress", "view": "kongress", "text": s})

    # insiders USA
    ins = load("insiders.json")
    if ins:
        rows = [x for x in ins["trades"] if x.get("filed", "") >= recent]
        new, st_new["insider"] = unseen(rows, lambda x: (x.get("acc"), x["owner"], x["date"], x["value"]), set(st_old["insider"]) if "insider" in st_old else None, first_cut)
        # skip implausible rows (more shares bought than held afterwards, usually conversions)
        buys = [x for x in new if (x.get("type") or "Kauf") == "Kauf" and not (x.get("owned_after") and x.get("shares", 0) > x["owned_after"])]
        sells = [x for x in new if x.get("type") == "Verkauf" and not x.get("planned")]
        if buys or sells:
            s = f"{len(buys)} neue Insiderkäufe über zusammen {money(sum(x['value'] for x in buys))}" if buys else "Keine neuen Insiderkäufe"
            s += f" und {len(sells)} ungeplante Verkäufe." if sells else "."
            if buys:
                b = max(buys, key=lambda x: x["value"])
                s += f" Größter Kauf ist {b.get('ticker') or b['issuer']} für {money(b['value'])}."
            items.append({"area": "Insider", "view": "insider", "text": s})

    # BaFin
    ba = load("bafin.json")
    if ba:
        new, st_new["bafin"] = unseen(ba["trades"], lambda x: (x.get("isin"), x["owner"], x["date"], x["value"], x["type"]), set(st_old["bafin"]) if "bafin" in st_old else None, first_cut)
        if new:
            buys = [x for x in new if x["type"] == "Kauf"]
            s = f"{len(new)} {'neue Meldung' if len(new) == 1 else 'neue Meldungen'} bei der BaFin" + (f", davon {len(buys)} {'Kauf' if len(buys) == 1 else 'Käufe'}." if buys else ", nur Verkäufe." if all(x["type"] == "Verkauf" for x in new) else ".")
            if buys:
                b = max(buys, key=lambda x: x["value"])
                s += f" Größter Kauf bei {b['issuer']} über {money(b['value'], '€')}."
            items.append({"area": "Deutschland", "view": "insider", "text": s})

    # investors
    inst = load("institutions.json")
    if inst:
        per = {i["name"]: i["period"] for i in inst["investors"]}
        snap["inv"] = per
        changed = [n for n, p in per.items() if prev.get("inv") and prev["inv"].get(n) and prev["inv"][n] != p]
        if changed:
            items.append({"area": "Investoren", "view": "investoren", "text": f"Neue 13F Meldung von {names(changed)}."})

    # trump
    tr = load("trump.json")
    if tr:
        snap["trump"] = len(tr["reports"])
        if prev.get("trump") is not None and snap["trump"] > prev["trump"]:
            n = sum(len(r["transactions"]) for r in tr["reports"][: snap["trump"] - prev["trump"]])
            items.append({"area": "Trump", "view": "trump", "text": f"Neuer Bericht von Donald Trump mit {n} Transaktionen."})

    # signals
    sig = load("signals.json")
    if sig:
        cur = {p["ticker"]: p for p in sig.get("buys", [])}
        snap["buys"] = list(cur)
        if prev.get("buys") is not None:
            added = [tk for tk in cur if tk not in prev["buys"]]
            dropped = [tk for tk in prev["buys"] if tk not in cur]
            if added or dropped:
                s = ""
                if added:
                    s += f"Neu auf der Liste der Kaufkandidaten: {names(added, 5)}. "
                if dropped:
                    s += f"Nicht mehr dabei: {names(dropped, 5)}."
                items.append({"area": "Kauftipps", "view": "empfehlungen", "text": s.strip()})
        top = sig.get("buys", [])[:1]
        if top:
            items.append({"area": "Kauftipps", "view": "empfehlungen", "text": f"Höchste Bewertung hat {top[0]['ticker']} ({top[0]['name']}) mit {de(top[0]['score'], 0)} Punkten."})

    # bitcoin indicators
    bi = load("btc_indicators.json")
    if bi:
        tones = {k: v["tone"] for k, v in bi["indicators"].items()}
        snap["btc"] = tones
        word = {"good": "günstig", "neutral": "neutral", "warn": "erhöht", "bad": "überhitzt"}
        ch = [f"{bi['indicators'][k]['name']} von {word[prev['btc'][k]]} auf {word[v]}" for k, v in tones.items() if prev.get("btc", {}).get(k) and prev["btc"][k] != v]
        c = bi["count"]
        s = f"{c['good']} von {sum(c.values())} Indikatoren stehen auf günstig, {c['warn'] + c['bad']} auf erhöht oder überhitzt."
        if ch:
            s += " Geändert hat sich " + names(ch, 4) + "."
        items.append({"area": "Krypto", "view": "krypto", "text": s})

    # news themes
    nw = load("news.json")
    if nw:
        for th in nw.get("themes", []):
            fresh = [h for h in th.get("headlines", []) if h["time"][:10] >= since]
            if fresh:
                items.append({"area": "News", "view": "news", "text": f"{th['title']}: {len(fresh)} neue Schlagzeilen, zuletzt „{fresh[0]['title']}“."})

    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "since": since, "items": items, "snapshot": snap, "prev_snapshot": prev,
           "history": old.get("history", []) if rerun or not old.get("items") else ([{"date": old["snapshot"].get("date"), "items": old["items"]}] + old.get("history", []))[:7]}
    st_new["prev"] = {k: v for k, v in st_old.items() if k != "prev"}
    STATE.write_text(json.dumps(st_new, separators=(",", ":")))
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    for i in items:
        print(i["area"], "|", i["text"])


if __name__ == "__main__":
    main()
