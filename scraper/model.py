"""Scoring model shared by the live recommendations (signals.py) and the backtest (backtest.py).
Every function returns points and a list of (weight, sentence) reasons in German."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

TOP_ROLES = re.compile(r"\b(CEO|CFO|COO|Chief|President|Chair)", re.I)
CONVICTION = {  # investor key -> weight; index-like and quant books are left out on purpose
    "berkshire": 1.0, "pershing": 1.0, "appaloosa": 1.0, "duquesne": 1.0, "baupost": 1.0,
    "thirdpoint": 0.9, "himalaya": 1.0, "scion": 0.8, "bridgewater": 0.4,
}
DEFAULT_WEIGHTS = {"insider": 1.0, "inst": 1.0, "congress": 1.0, "sma200": 1.0, "rsi": 1.0, "macd": 1.0,
                   "pnf": 1.0, "extreme": 1.0, "high": 1.0, "news": 1.0, "require_above_200": False}
_wfile = Path(__file__).resolve().parent.parent / "data" / "model_weights.json"
WEIGHTS = {**DEFAULT_WEIGHTS, **(json.loads(_wfile.read_text()).get("weights", {}) if _wfile.exists() else {})}
LIMITS = {"insider": (0, 40), "inst": (-15, 30), "congress": (-15, 20), "tech": (-12, 12), "news": (-6, 4)}


def clamp(v, key):
    lo, hi = LIMITS[key]
    return max(lo, min(hi, v))


def money(n):
    if n >= 1e9:
        return f"{n / 1e9:.1f}".replace(".", ",") + " Mrd. $"
    if n >= 1e6:
        return f"{n / 1e6:.1f}".replace(".", ",") + " Mio. $"
    return f"{round(n / 1e3):,}".replace(",", ".") + " Tsd. $"


def apct(x):
    return f"{abs(x) * 100:.1f} %".replace(".", ",")


def quarter(period):
    y, m = int(period[:4]), int(period[5:7])
    return f"{(m - 1) // 3 + 1}. Quartal {y}"


# ------------------------------------------------------------------ insider purchases (60 days)
def insider_points(rows):
    """rows: purchases of one stock with owner, role, value, date."""
    if not rows:
        return 0, []
    people = {}
    for r in rows:
        w = 0.5 if r.get("role") == "Großaktionär >10 %" else 1.0
        people[r["owner"]] = max(people.get(r["owner"], 0), w)
    n_eff = sum(people.values())
    total = sum(r["value"] for r in rows)
    base = 6 if n_eff < 1 else 10 if n_eff < 1.5 else 22 if n_eff < 2.5 else 30
    bonus = min(6, max(0, math.log10(max(total, 1) / 1e5) * 4))
    top = any(TOP_ROLES.search(r.get("role") or "") for r in rows)
    pts = clamp(base + bonus + (4 if top else 0), "insider")
    first = min(r["date"] for r in rows)
    roles = ", ".join(sorted({r["role"] for r in rows if r.get("role")}))[:80]
    n = len(people)
    txt = (f"{n} Insider {'hat' if n == 1 else 'haben'} seit dem {first[8:10]}.{first[5:7]}. für {money(total)} "
           f"über die Börse gekauft{f' ({roles})' if roles else ''}.")
    return pts, [(pts, txt)]


# ------------------------------------------------------------------ 13F changes of concentrated investors
def inst_points(events):
    """events: dicts with investor, key, status, change, weight, value, period."""
    total, reasons, buyers = 0.0, [], set()
    for e in events:
        w = CONVICTION.get(e["key"], 0)
        if not w:
            continue
        st, ch, wt = e["status"], e.get("change"), e.get("weight") or 0
        if st == "Neu":
            pts, txt = 12 * w, f"{e['investor']} hat die Aktie im {quarter(e['period'])} neu gekauft, Wert {money(e['value'])}."
        elif st == "Aufgestockt" and ch is not None and ch >= 0.2:
            pts, txt = 8 * w, f"{e['investor']} hat die Position im {quarter(e['period'])} um {apct(ch)} aufgestockt."
        elif st == "Aufgestockt":
            pts, txt = 3 * w, f"{e['investor']} hat die Position im {quarter(e['period'])} leicht um {apct(ch or 0)} aufgestockt."
        elif st == "Reduziert" and ch is not None and ch <= -0.25:
            pts, txt = -6 * w, f"{e['investor']} hat die Position im {quarter(e['period'])} um {apct(ch)} verkleinert."
        elif st == "Verkauft":
            pts, txt = -8 * w, f"{e['investor']} hat die Aktie im {quarter(e['period'])} komplett verkauft."
        else:
            continue
        if pts > 0 and wt >= 0.03:
            pts += 3
            txt += f" Sie macht dort {wt * 100:.1f} % des Portfolios aus.".replace(".", ",", 1)
        if pts > 0:
            buyers.add(e["investor"])
        total += pts
        reasons.append((pts, txt))
    if len(buyers) >= 2:
        total += 6
        reasons.append((6, f"{len(buyers)} der beobachteten Investoren kaufen gleichzeitig."))
    return clamp(total, "inst"), reasons


# ------------------------------------------------------------------ Congress (filed in the last 90 days)
def congress_points(buyers, sellers, good=()):
    b, sl = len(buyers), len(set(sellers) - set(buyers))
    good = set(good) & set(buyers)
    pts = clamp(5 * b - 4 * sl + 3 * len(good), "congress")
    reasons = []
    if b:
        who = ", ".join(sorted(buyers)[:3]) + (" und weitere" if b > 3 else "")
        extra = f" Darunter {len(good)} mit überdurchschnittlicher Trefferbilanz." if good else ""
        reasons.append((5 * b, f"{b} Kongressmitglied{'er' if b > 1 else ''} ({who}) {'haben' if b > 1 else 'hat'} in den letzten 90 Tagen gekauft.{extra}"))
    if sl:
        reasons.append((-4 * sl, f"{sl} Kongressmitglied{'er' if sl > 1 else ''} {'haben' if sl > 1 else 'hat'} in den letzten 90 Tagen verkauft."))
    return pts, reasons


# ------------------------------------------------------------------ technical analysis
def tech_points(t, w=None):
    """t: output of ta.technicals(). Four tools: 200 day line, RSI, MACD, Point & Figure.
    Returns the weighted points, reasons, signal flags and the unweighted points per tool (flags["parts"])."""
    w = w or WEIGHTS
    if not t:
        return 0, [], {"parts": {}}
    # Points revised on 2026-12-03 after scraper/tech_test.py: RSI zones gave no edge (above 70 was even
    # better, not worse), MACD only a weak one, the 40 % rise penalty was contradicted, Point and Figure,
    # the 200 day line and nearness to the 52 week high (George & Hwang 2004) were confirmed.
    parts, reasons, flags = {"sma200": 0, "rsi": 0, "macd": 0, "pnf": 0, "extreme": 0, "high": 0}, [], {}
    dist = t["price"] / t["sma200"] - 1
    if t["above_200"]:
        parts["sma200"] = 3 + (1 if t["golden"] else 0)
        reasons.append((0.4, f"200 Tage Linie: Der Kurs liegt {apct(dist)} darüber{', die 50 Tage Linie ebenfalls (Golden Cross)' if t['golden'] else ''}."))
    else:
        parts["sma200"] = -3
        reasons.append((-0.4, f"200 Tage Linie: Der Kurs liegt {apct(dist)} darunter, der langfristige Trend ist negativ."))
    flags["sma200"] = "buy" if t["above_200"] else "sell"
    r = t.get("rsi")
    if r is not None:
        if r < 30:
            reasons.append((0.05, f"RSI bei {r:.0f}: Die Aktie gilt als überverkauft. Im Test brachte das nach Insiderkäufen keinen Vorteil, deshalb gibt es dafür keine Punkte mehr."))
            flags["rsi"] = "neutral"
        elif r > 70:
            reasons.append((0.05, f"RSI bei {r:.0f}: Die Aktie gilt als überkauft. Im Test liefen solche Käufe sogar besser, deshalb gibt es dafür keinen Abzug mehr."))
            flags["rsi"] = "neutral"
        else:
            reasons.append((0.05, f"RSI bei {r:.0f}: neutral."))
            flags["rsi"] = "neutral"
    m = t.get("macd")
    if m:
        if m["hist"] > 0:
            parts["macd"] = 1
            reasons.append((0.15, "MACD: Die MACD Linie liegt über der Signallinie, das Momentum ist positiv."))
            flags["macd"] = "buy"
        else:
            parts["macd"] = -1
            reasons.append((-0.15, "MACD: Die MACD Linie liegt unter der Signallinie, das Momentum ist negativ."))
            flags["macd"] = "sell"
    p = t.get("pnf")
    if p and p["signal"]:
        fresh = p["signal_age"] is not None and p["signal_age"] <= 15
        if p["signal"] == "buy":
            parts["pnf"] = 3
            reasons.append((0.5, f"Point and Figure: {'Frisches ' if fresh else ''}Kaufsignal (Double Top Breakout), die aktuelle Säule ist eine {p['current']} Säule."))
        else:
            parts["pnf"] = -3
            reasons.append((-0.5, f"Point and Figure: {'Frisches ' if fresh else ''}Verkaufssignal (Double Bottom Breakdown), die aktuelle Säule ist eine {p['current']} Säule."))
        flags["pnf"] = p["signal"]
    r3m = t.get("r3m")
    fh = t.get("from_high")
    if fh is not None and fh >= -0.1:
        parts["high"] = 2
        reasons.append((0.3, f"Der Kurs liegt nur {apct(-fh)} unter dem Jahreshoch. Nach George und Hwang 2004 laufen solche Aktien besser, im Test nach Insiderkäufen ebenfalls."))
    if r3m is not None and r3m < -0.3:
        parts["extreme"] = -2
        reasons.append((-0.2, f"Die Aktie hat in drei Monaten {apct(r3m)} verloren, der Abwärtstrend ist noch nicht gebrochen."))
    flags["parts"] = parts
    pts = sum(parts[k] * w.get(k, 1.0) for k in parts)
    lim = 12 * max(1.0, max(w.get(k, 1.0) for k in ("sma200", "rsi", "macd", "pnf")))
    return max(-lim, min(lim, pts)), reasons, flags


def combine(comp, w=None):
    """Weighted total from the unweighted source points (insider, inst, congress, news) plus technical points."""
    w = w or WEIGHTS
    return (comp.get("insider", 0) * w["insider"] + comp.get("inst", 0) * w["inst"] + comp.get("congress", 0) * w["congress"]
            + comp.get("tech", 0) + comp.get("news", 0) * w.get("news", 1.0))


# ------------------------------------------------------------------ news (live only)
POS = re.compile(r"\b(beat|beats|record|raises?|raised|upgrade[sd]?|outperform|buyback|repurchase|approv(al|ed|es)|wins?|"
                 r"contract|surge[sd]?|soar(s|ed)?|jump(s|ed)?|rall(y|ies|ied)|strong|partnership|breakthrough|"
                 r"top pick|upside|bullish|expands?|tops?)\b", re.I)
NEG = re.compile(r"\b(miss(es|ed)?|cuts?|downgrade[sd]?|lawsuit|sues?|sued|probe|investigation|fraud|recall|bankrupt\w*|"
                 r"default|layoffs?|plunge[sd]?|plummet\w*|falls?|fell|slump\w*|warn(s|ing)?|delay(s|ed)?|halt(s|ed)?|"
                 r"offering|dilut\w*|short seller|subpoena|resign\w*|bearish|downside|sell-?off|crash\w*)\b", re.I)
RED = re.compile(r"\b(lawsuit|sued|investigation|probe|fraud|subpoena|bankrupt\w*|default|offering|dilut\w*|short seller)\b", re.I)


def headline_tone(title):
    p, n = len(POS.findall(title)), len(NEG.findall(title))
    return max(-2, min(2, p - n))


def news_points(items):
    """items: dicts with title. Simple lexicon approach in the spirit of Loughran & McDonald (2011)."""
    if not items:
        return 0, []
    tones = [headline_tone(i["title"]) for i in items]
    avg = sum(tones) / len(tones)
    red = [i for i in items if RED.search(i["title"])]
    pts = round(avg * 2) - (3 if red else 0)
    pts = clamp(pts, "news")
    pos, neg = sum(1 for x in tones if x > 0), sum(1 for x in tones if x < 0)
    reasons = [(pts * 0.5 if pts else 0.02,
                f"Nachrichten der letzten 14 Tage: {len(items)} Schlagzeilen, davon {pos} positiv und {neg} negativ.")]
    if red:
        reasons.append((-1, f"Warnhinweis in den Nachrichten: „{red[0]['title'][:110]}“."))
    return pts, reasons


def eligible(flags, w=None):
    """With require_above_200 only stocks above their 200 day line can become buy candidates."""
    w = w or WEIGHTS
    return not w.get("require_above_200") or flags.get("sma200") == "buy"


def rating(score):
    return "Starkes Kaufsignal" if score >= 45 else "Kaufsignal" if score >= 30 else "Beobachten" if score >= 18 else None
