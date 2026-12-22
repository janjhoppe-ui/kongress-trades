#!/usr/bin/env python3
"""Calendar of the week: important economic data and the earnings reports of large companies.

Source: Nasdaq calendar API (economic events and earnings per day, free, no key). Times there are
New York time and are converted to German time. Only events that usually move markets are kept,
graded in two levels. Earnings: companies with at least 20 bn $ market value plus the stocks on the
site's own lists (Kaufkandidaten and the watch list of the news page).
Week: Monday to Sunday of the current week, from Saturday on the following week.
Output: data/calendar.json
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "calendar.json"
S = requests.Session()
S.headers.update({"User-Agent": "KongressTrades/1.0 (private research site)", "Accept": "application/json"})
NY, DE = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")
COUNTRY = {"United States": "USA", "Euro Zone": "Eurozone", "Germany": "Deutschland", "China": "China", "Japan": "Japan", "United Kingdom": "Großbritannien"}

# (level, country set or None for all listed, regex on the event name, German name, why it matters)
EVENTS = [
    (2, {"United States"}, r"^Nonfarm Payrolls$", "Arbeitsmarktbericht, neue Stellen außerhalb der Landwirtschaft", "Wichtigste Zahl zum US Arbeitsmarkt und damit zu den Zinsplänen der Fed."),
    (2, {"United States"}, r"^Unemployment Rate$", "Arbeitslosenquote", "Steigt sie, wächst der Druck auf die Fed, die Zinsen zu senken."),
    (2, {"United States"}, r"^(Core )?CPI \(MoM\)$|^(Core )?CPI \(YoY\)$|^CPI$|^Core CPI$", "Verbraucherpreise (Inflation)", "Zentral für die Zinsentscheide der Fed und für Anleihezinsen."),
    (2, {"United States"}, r"^(Core )?PCE Price Index", "PCE Preisindex", "Das bevorzugte Inflationsmaß der Fed."),
    (2, {"United States"}, r"Fed Interest Rate Decision|FOMC Statement|FOMC Press Conference", "Zinsentscheid der Fed", "Der Leitzins bestimmt die Finanzierungskosten und die Bewertung von Aktien."),
    (2, {"United States"}, r"^FOMC (Meeting )?Minutes", "Protokoll der Fed Sitzung", "Zeigt, wie die Notenbanker über weitere Zinsschritte denken."),
    (2, {"United States"}, r"Fed Chair .* Speaks|Fed Chair Testifies", "Rede des Fed Chefs", "Hinweise auf künftige Zinsschritte bewegen oft den ganzen Markt."),
    (2, {"United States"}, r"^GDP \(QoQ\)$|^GDP$", "Bruttoinlandsprodukt", "Misst das Wachstum der US Wirtschaft."),
    (2, {"United States"}, r"^Retail Sales \(MoM\)$|^Retail Sales$", "Einzelhandelsumsätze", "Der Konsum trägt rund zwei Drittel der US Wirtschaft."),
    (2, {"Euro Zone"}, r"ECB Interest Rate Decision|Deposit Facility Rate|ECB Press Conference|ECB Monetary Policy Statement", "Zinsentscheid der EZB", "Bestimmt die Zinsen im Euroraum und den Euro Kurs."),
    (2, {"Euro Zone"}, r"^CPI \(YoY\)$|^Core CPI \(YoY\)$", "Verbraucherpreise Eurozone", "Grundlage für die Zinsentscheide der EZB."),
    (2, {"Japan"}, r"BoJ Interest Rate Decision", "Zinsentscheid der Bank of Japan", "Bewegt Yen und weltweite Kapitalströme."),
    (2, {"United Kingdom"}, r"BoE Interest Rate Decision", "Zinsentscheid der Bank of England", ""),
    (1, {"United States"}, r"^ISM Manufacturing PMI$", "ISM Index der Industrie", "Frühindikator für die Industrie, über 50 bedeutet Wachstum."),
    (1, {"United States"}, r"^ISM Non-Manufacturing PMI$|^ISM Services PMI$", "ISM Index der Dienstleister", "Frühindikator für den größten Teil der US Wirtschaft."),
    (1, {"United States"}, r"^Initial Jobless Claims$", "Erstanträge auf Arbeitslosenhilfe", "Wöchentlicher Blick auf Entlassungen."),
    (1, {"United States"}, r"^JOLTs Job Openings$|^JOLTS Job Openings$", "Offene Stellen (JOLTS)", ""),
    (1, {"United States"}, r"^ADP Nonfarm Employment Change$", "ADP Arbeitsmarktbericht", "Vorbote des offiziellen Arbeitsmarktberichts."),
    (1, {"United States"}, r"^PPI \(MoM\)$|^Core PPI \(MoM\)$", "Erzeugerpreise", "Frühindikator für die Inflation."),
    (1, {"United States"}, r"Michigan Consumer Sentiment$|^CB Consumer Confidence$", "Verbraucherstimmung", ""),
    (1, {"United States"}, r"^Durable Goods Orders \(MoM\)$", "Aufträge langlebiger Güter", ""),
    (1, {"Germany"}, r"^Ifo Business Climate", "Ifo Geschäftsklima", "Wichtigster Stimmungsindikator der deutschen Wirtschaft."),
    (1, {"Germany"}, r"^ZEW Economic Sentiment", "ZEW Konjunkturerwartungen", ""),
    (1, {"Germany"}, r"^German CPI \(YoY\)$|^CPI \(YoY\)$", "Verbraucherpreise Deutschland", ""),
    (1, {"Germany"}, r"^German GDP \(QoQ\)$|^GDP \(QoQ\)$", "Bruttoinlandsprodukt Deutschland", ""),
    (1, {"Euro Zone"}, r"Lagarde Speaks", "Rede der EZB Präsidentin Lagarde", ""),
    (1, {"Euro Zone"}, r"^GDP \(QoQ\)$", "Bruttoinlandsprodukt Eurozone", ""),
    (1, {"China"}, r"^CPI \(YoY\)$", "Verbraucherpreise China", ""),
    (1, {"China"}, r"^Manufacturing PMI$", "Einkaufsmanagerindex Industrie China", "Offizieller Frühindikator für die zweitgrößte Volkswirtschaft."),
]
EVENTS = [(lv, c, re.compile(rx, re.I), de, why) for lv, c, rx, de, why in EVENTS]
WHY = {de: why for _, _, _, de, why in EVENTS}
LEVEL = {de: lv for lv, _, _, de, _ in EVENTS}

# Fallback when Nasdaq does not answer: the free weekly feed of Forex Factory (economic data) and the
# Yahoo earnings calendar. Forex Factory names its events differently, so they map onto the same German names.
FF_EVENTS = [
    ("USD", r"^Non-Farm Employment Change$", "Arbeitsmarktbericht, neue Stellen außerhalb der Landwirtschaft"),
    ("USD", r"^Unemployment Rate$", "Arbeitslosenquote"),
    ("USD", r"^(Core )?CPI [my]/[my]$", "Verbraucherpreise (Inflation)"),
    ("USD", r"PCE Price Index", "PCE Preisindex"),
    ("USD", r"^Federal Funds Rate$|^FOMC Statement$|^FOMC Press Conference$", "Zinsentscheid der Fed"),
    ("USD", r"^FOMC Meeting Minutes$", "Protokoll der Fed Sitzung"),
    ("USD", r"^Fed Chair .*(Speaks|Testifies)$", "Rede des Fed Chefs"),
    ("USD", r"^(Advance |Prelim |Final )?GDP q/q$", "Bruttoinlandsprodukt"),
    ("USD", r"^Retail Sales m/m$", "Einzelhandelsumsätze"),
    ("EUR", r"^Main Refinancing Rate$|^ECB Press Conference$|^Monetary Policy Statement$", "Zinsentscheid der EZB"),
    ("EUR", r"^(Core )?CPI Flash Estimate y/y$|^(Final )?(Core )?CPI y/y$", "Verbraucherpreise Eurozone"),
    ("JPY", r"^BOJ Policy Rate$", "Zinsentscheid der Bank of Japan"),
    ("GBP", r"^Official Bank Rate$", "Zinsentscheid der Bank of England"),
    ("USD", r"^ISM Manufacturing PMI$", "ISM Index der Industrie"),
    ("USD", r"^ISM Services PMI$", "ISM Index der Dienstleister"),
    ("USD", r"^Unemployment Claims$", "Erstanträge auf Arbeitslosenhilfe"),
    ("USD", r"^JOLTS Job Openings$", "Offene Stellen (JOLTS)"),
    ("USD", r"^ADP Non-Farm Employment Change$", "ADP Arbeitsmarktbericht"),
    ("USD", r"^(Core )?PPI m/m$", "Erzeugerpreise"),
    ("USD", r"UoM Consumer Sentiment$|^CB Consumer Confidence$", "Verbraucherstimmung"),
    ("USD", r"^Durable Goods Orders m/m$", "Aufträge langlebiger Güter"),
    ("EUR", r"^German ifo Business Climate$", "Ifo Geschäftsklima"),
    ("EUR", r"^German ZEW Economic Sentiment$", "ZEW Konjunkturerwartungen"),
    ("EUR", r"^German (Prelim )?CPI m/m$", "Verbraucherpreise Deutschland"),
    ("EUR", r"^German (Prelim |Final )?GDP q/q$", "Bruttoinlandsprodukt Deutschland"),
    ("EUR", r"^ECB President Lagarde Speaks$", "Rede der EZB Präsidentin Lagarde"),
    ("EUR", r"^(Flash |Prelim |Revised )?GDP q/q$", "Bruttoinlandsprodukt Eurozone"),
    ("CNY", r"^CPI y/y$", "Verbraucherpreise China"),
    ("CNY", r"^Manufacturing PMI$", "Einkaufsmanagerindex Industrie China"),
]
FF_EVENTS = [(c, re.compile(rx, re.I), de) for c, rx, de in FF_EVENTS]
FF_COUNTRY = {"USD": "USA", "EUR": "Eurozone", "JPY": "Japan", "GBP": "Großbritannien", "CNY": "China"}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


FAILS = [0]  # consecutive failed requests; Nasdaq sometimes stops answering for hours


class NasdaqDown(Exception):
    pass


def get(path, day):
    for i in range(3):
        try:
            r = S.get(f"https://api.nasdaq.com/api/calendar/{path}", params={"date": day}, timeout=20)
            if r.ok:
                FAILS[0] = 0
                return ((r.json() or {}).get("data") or {}).get("rows") or []
            log("HTTP", r.status_code, path, day)
        except (requests.RequestException, ValueError) as e:
            log("error", path, day, e)
        FAILS[0] += 1
        if FAILS[0] >= 5:  # give up early instead of waiting into the job timeout; a later run retries
            raise NasdaqDown
        time.sleep(3 * (i + 1))
    return None


def ff_week(monday):
    """Economic events of the week from Forex Factory, grouped by German date, or None."""
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=20,
                         headers={"User-Agent": "KongressTrades/1.0 (private research site)"})
        rows = r.json() if r.ok else None
    except (requests.RequestException, ValueError) as e:
        log("Forex Factory", e)
        return None
    if not isinstance(rows, list):
        log("Forex Factory HTTP", r.status_code)
        return None
    out, seen = {}, set()
    for x in rows:
        try:
            t = dt.datetime.fromisoformat(x["date"]).astimezone(DE)
        except (KeyError, ValueError):
            continue
        for c, rx, de in FF_EVENTS:
            if x.get("country") == c and rx.search(x.get("title") or ""):
                name = de
                country = "Deutschland" if (x.get("title") or "").startswith("German") else FF_COUNTRY[c]
                key = (t.date(), de, country)
                if key in seen:
                    break
                seen.add(key)
                out.setdefault(t.date().isoformat(), []).append({
                    "time": t.strftime("%H:%M"), "country": country, "name": name, "original": x.get("title"), "level": LEVEL.get(de, 1),
                    "why": WHY.get(de, ""), "actual": None, "consensus": clean(x.get("forecast")), "previous": clean(x.get("previous"))})
                break
    days = {(monday + dt.timedelta(days=i)).isoformat() for i in range(7)}
    if not out or not (set(out) & days):  # the feed holds another week (it turns over on Sunday)
        log("Forex Factory liefert eine andere Woche")
        return None
    return out


def yahoo_earnings(day, watch):
    """Earnings reports of one day from the Yahoo screener, or None. Needs the cookie and crumb Yahoo hands out."""
    ys = getattr(yahoo_earnings, "session", None)
    try:
        if ys is None:
            ys = requests.Session()
            ys.headers.update({"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"})
            ys.get("https://fc.yahoo.com", timeout=20, allow_redirects=True)
            ys.crumb = ys.get("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=20).text.strip()
            if not re.fullmatch(r"[\w./-]{5,20}", ys.crumb or ""):  # Yahoo answers "Too Many Requests" instead of a crumb
                log("Yahoo ohne Crumb")
                return None
            yahoo_earnings.session = ys
        nxt = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        body = {"sortType": "DESC", "entityIdType": "earnings", "sortField": "intradaymarketcap",
                "includeFields": ["ticker", "companyshortname", "startdatetime", "startdatetimetype", "epsestimate", "intradaymarketcap"],
                "query": {"operator": "and", "operands": [{"operator": "gte", "operands": ["startdatetime", day]},
                                                          {"operator": "lt", "operands": ["startdatetime", nxt]},
                                                          {"operator": "eq", "operands": ["region", "us"]}]},
                "offset": 0, "size": 100}
        r = ys.post("https://query1.finance.yahoo.com/v1/finance/visualization", params={"crumb": ys.crumb, "lang": "en-US", "region": "US"}, json=body, timeout=20)
        if not r.ok or not r.text.lstrip().startswith("{"):
            log("Yahoo Quartalszahlen", day, "HTTP", r.status_code, r.text[:160].replace("\n", " "), "Crumb", len(ys.crumb))
            return None
        doc = r.json()["finance"]["result"][0]["documents"][0]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
        log("Yahoo Quartalszahlen", day, e)
        return None
    cols = [c["id"] for c in doc.get("columns", [])]
    reports = []
    for row in doc.get("rows", []):
        x = dict(zip(cols, row))
        tk = (x.get("ticker") or "").upper()
        c = float(x.get("intradaymarketcap") or 0)
        if c < 20e9 and tk not in watch:
            continue
        when = {"BMO": "vor Börsenbeginn", "AMC": "nach Börsenschluss"}.get(x.get("startdatetimetype"), "Zeit offen")
        eps = x.get("epsestimate")
        reports.append({"ticker": tk, "name": x.get("companyshortname") or tk, "cap": c, "when": when,
                        "eps_forecast": f"${eps:.2f}" if isinstance(eps, (int, float)) else None, "eps_last_year": None,
                        "estimates": None, "quarter": None, "watch": tk in watch})
    reports.sort(key=lambda x: -x["cap"])
    return reports


def fallback(days, watch, old_days):
    """Build the week from Forex Factory and Yahoo; days without data keep what the file had."""
    ff = ff_week(days[0])
    if ff is None:
        return None, len(days)
    out_days, failed = [], 0
    for d in days:
        ds = d.isoformat()
        earn = yahoo_earnings(ds, watch) if d.weekday() < 5 else []
        time.sleep(1.5)
        if earn is None:
            failed += 1
            earn = (old_days.get(ds) or {}).get("earnings", [])
        events = sorted(ff.get(ds, []), key=lambda e: (e["time"] or "99:99", -e["level"]))
        out_days.append({"date": ds, "events": events, "earnings": earn})
        log(f"{ds}: {len(events)} Termine, {len(earn)} Quartalszahlen (Ersatzquellen)")
    return out_days, failed


def clean(x):
    x = (x or "").replace("&nbsp;", "").strip()
    return x or None


def to_de(day, hhmm):
    if not hhmm or not re.match(r"^\d{1,2}:\d{2}$", hhmm):
        return None
    h, m = map(int, hhmm.split(":"))
    t = dt.datetime.fromisoformat(day).replace(hour=h, minute=m, tzinfo=NY).astimezone(DE)
    return t.strftime("%H:%M")


def cap(x):
    try:
        return float(re.sub(r"[^\d.]", "", x or "") or 0)
    except ValueError:
        return 0.0


def main():
    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday()) + (dt.timedelta(days=7) if today.weekday() >= 5 else dt.timedelta())
    if "--if-needed" in sys.argv and OUT.exists():  # scheduled retries stop once this week is complete
        cur = json.loads(OUT.read_text())
        if cur.get("week_start") == monday.isoformat() and not cur.get("failed_days"):
            log("Kalender dieser Woche ist schon vollständig")
            return 0
    days = [monday + dt.timedelta(days=i) for i in range(7)]
    watch = set()
    for f, k in (("signals.json", "buys"),):
        p = DATA / f
        if p.exists():
            watch |= {x["ticker"] for x in json.loads(p.read_text()).get(k, [])[:20]}
    try:
        import news  # noqa: E402  watch list of the news page
        watch |= {t.replace("-", ".") for t in news.WATCH}
    except Exception:  # noqa: BLE001
        pass
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    old_days = {d["date"]: d for d in old.get("days", [])}
    out_days, failed = [], 0
    for d in days:
        ds = d.isoformat()
        try:
            econ = get("economicevents", ds)
            time.sleep(1)
            earn = get("earnings", ds) if d.weekday() < 5 else []
            time.sleep(1)
        except NasdaqDown:
            log("Nasdaq antwortet nicht, weiter mit Forex Factory und Yahoo")
            out_days, failed = fallback(days, watch, old_days)
            if out_days is None:
                log("Auch die Ersatzquellen liefern nichts, der nächste geplante Lauf versucht es erneut")
                return 1
            out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "week_start": monday.isoformat(),
                   "days": out_days, "failed_days": failed, "source": "Forex Factory und Yahoo Finance"}
            OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
            return 0
        if econ is None or earn is None:  # keep what we had for this day
            failed += 1
            if ds in old_days:
                out_days.append(old_days[ds])
            continue
        events, seen = [], set()
        for r in econ:
            name = clean(r.get("eventName")) or ""
            for lv, cs, rx, de, why in EVENTS:
                if r.get("country") in cs and rx.search(name):
                    key = (de, r.get("country"), r.get("gmt"))
                    if key in seen:
                        break
                    seen.add(key)
                    events.append({"time": to_de(ds, r.get("gmt")), "country": COUNTRY.get(r["country"], r["country"]), "name": de, "original": name,
                                   "level": lv, "why": why, "actual": clean(r.get("actual")), "consensus": clean(r.get("consensus")), "previous": clean(r.get("previous"))})
                    break
        events.sort(key=lambda e: (e["time"] or "99:99", -e["level"]))
        reports = []
        for r in earn:
            c = cap(r.get("marketCap"))
            tk = (r.get("symbol") or "").upper()
            if c < 20e9 and tk not in watch:
                continue
            when = {"time-pre-market": "vor Börsenbeginn", "time-after-hours": "nach Börsenschluss"}.get(r.get("time"), "Zeit offen")
            reports.append({"ticker": tk, "name": r.get("name") or tk, "cap": c, "when": when, "eps_forecast": clean(r.get("epsForecast")),
                            "eps_last_year": clean(r.get("lastYearEPS")), "estimates": clean(r.get("noOfEsts")), "quarter": clean(r.get("fiscalQuarterEnding")),
                            "watch": tk in watch})
        reports.sort(key=lambda x: -x["cap"])
        out_days.append({"date": ds, "events": events, "earnings": reports})
        log(f"{ds}: {len(events)} Termine, {len(reports)} Quartalszahlen")
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "week_start": monday.isoformat(), "days": out_days, "failed_days": failed}
    if not out_days:
        return 1
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
