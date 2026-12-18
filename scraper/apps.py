"""Which German broker apps can trade a stock.

Writes data/apps.json with one entry per ticker shown on the Kauftipps page.

Trade Republic is checked directly: it routes all orders to the LS Exchange, so a stock
counts as tradable there when its ISIN appears in the LS Exchange trade files collected in
data/cache/lsx (private cache, never published; only the yes/no result leaves this script).

The other apps are derived from the German venues where the stock is listed (OpenFIGI data
in data/company_info.json and data/ai_biotech.json):
  Scalable Capital   Xetra, gettex (Börse München) or Hannover (EIX)
  finanzen.net zero  gettex (Börse München)
  Smartbroker+       any German exchange, Tradegate, gettex or LS Exchange
  Banken             ING, comdirect, Consorsbank: any German exchange, otherwise via the US exchange
"""
import datetime as dt
import json
import pathlib

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
LSX = DATA / "cache" / "lsx"
NAME2CODE = {"Xetra": "GY", "Frankfurt": "GF", "Tradegate": "TH", "Stuttgart": "GS", "München": "GM",
             "Berlin": "GB", "Düsseldorf": "GD", "Hamburg": "GH", "Hannover": "GI", "Quotrix": "QT", "Deutschland": "GR"}


def load(name, default):
    try:
        return json.loads((DATA / name).read_text())
    except (OSError, ValueError):
        return default


def ls_sets():
    f_isin, f_map = LSX / "isins.txt", LSX / "isin_ticker.json"
    if not f_isin.exists():
        return None, set()
    isins = set(f_isin.read_text().split())
    mp = json.loads(f_map.read_text()) if f_map.exists() else {}
    return isins, {t for i, t in mp.items() if t and i in isins}


def derive(codes, on_ls, foreign_home=False):
    codes = set(codes)
    exch = codes - {"GR"}
    any_de = bool(codes) or bool(on_ls)
    return {
        "tr": True if on_ls else None,  # LS Exchange list: likely, not certain
        "scalable": bool(codes & {"GY", "GM", "GI"}),
        "zero": "GM" in codes,
        "smart": bool(exch) or bool(on_ls),
        "banks": "de" if any_de else ("abroad" if foreign_home else "us"),
    }


def main():
    isins, ls_tickers = ls_sets()
    excl = set(load("tr_exclude.json", {}).get("tickers", {}))
    ci = load("company_info.json", {})
    out = {}

    def on_ls(tk, isin):
        if isins is None:
            return None
        return bool((isin and isin in isins) or tk in ls_tickers)

    for tk, c in ci.items():
        codes = [x.get("code") or NAME2CODE.get(x.get("venue")) for x in c.get("listings") or []]
        out[tk] = derive([x for x in codes if x], on_ls(tk, c.get("isin")))

    for c in load("ai_biotech.json", {}).get("companies", []):
        codes = [NAME2CODE.get(v.get("venue")) for v in c.get("venues_de") or []]
        tr = c.get("trade_republic") is True or bool(on_ls(c["ticker"], c.get("isin")))
        out[c["ticker"]] = derive([x for x in codes if x], tr, foreign_home=c.get("country") not in (None, "USA"))

    sig = load("signals.json", {})
    for key in ("buys", "contra", "warnings"):
        for p in sig.get(key) or []:
            tk = p.get("ticker")
            if tk and tk not in out:
                out[tk] = derive([], on_ls(tk, None))

    for tk in excl & set(out):
        out[tk]["tr"] = False
    doc = {"updated": dt.date.today().isoformat(), "ls_checked": isins is not None, "tickers": out}
    (DATA / "apps.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    n = len(out)
    print(f"apps: {n} tickers, Trade Republic {sum(1 for v in out.values() if v['tr'])}, "
          f"Scalable {sum(1 for v in out.values() if v['scalable'])}, Smartbroker+ {sum(1 for v in out.values() if v['smart'])}")


if __name__ == "__main__":
    main()
