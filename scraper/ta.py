"""Technical analysis tools: moving averages, RSI, MACD and Point & Figure.

All functions take a list of daily closing prices (oldest first) and use only those
prices, so they can be evaluated at any historical date without look-ahead.
"""
from __future__ import annotations

import math


def sma(xs, n):
    return sum(xs[-n:]) / n if len(xs) >= n else None


def ema_series(xs, n):
    k = 2 / (n + 1)
    out, e = [], None
    for x in xs:
        e = x if e is None else x * k + e * (1 - k)
        out.append(e)
    return out


def rsi(xs, n=14):
    """Relative Strength Index after Wilder (1978)."""
    if len(xs) <= n:
        return None
    gains = [max(0, b - a) for a, b in zip(xs, xs[1:])]
    losses = [max(0, a - b) for a, b in zip(xs, xs[1:])]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):
        ag = (ag * (n - 1) + g) / n
        al = (al * (n - 1) + l) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def macd(xs, fast=12, slow=26, signal=9):
    """MACD after Appel: difference of two EMAs and its 9 day EMA as signal line."""
    if len(xs) < slow + signal:
        return None
    line = [a - b for a, b in zip(ema_series(xs, fast), ema_series(xs, slow))]
    sig = ema_series(line, signal)
    return {"macd": line[-1], "signal": sig[-1], "hist": line[-1] - sig[-1], "hist_prev": line[-2] - sig[-2]}


def pnf(xs, box_pct=0.02, reversal=3):
    """Point & Figure on closing prices with a logarithmic box (2 %) and 3 box reversal.

    Returns the columns and the latest classic signal:
      Double Top Buy     an X column rises above the top of the previous X column
      Double Bottom Sell an O column falls below the bottom of the previous O column
    """
    if len(xs) < 30:
        return None
    box = math.log(1 + box_pct)
    lv = [math.floor(math.log(x) / box) for x in xs if x > 0]
    cols = []
    start = lv[0]
    cur = None
    signal, signal_idx = None, None
    for i, b in enumerate(lv[1:], 1):
        if cur is None:
            if b >= start + 1:
                cur = {"d": "X", "lo": start, "hi": b, "i": i}
            elif b <= start - 1:
                cur = {"d": "O", "lo": b, "hi": start, "i": i}
            continue
        if cur["d"] == "X":
            if b > cur["hi"]:
                cur["hi"] = b
            elif b <= cur["hi"] - reversal:
                cols.append(cur)
                cur = {"d": "O", "lo": b, "hi": cur["hi"] - 1, "i": i}
        else:
            if b < cur["lo"]:
                cur["lo"] = b
            elif b >= cur["lo"] + reversal:
                cols.append(cur)
                cur = {"d": "X", "lo": cur["lo"] + 1, "hi": b, "i": i}
        prev_same = next((c for c in reversed(cols) if c["d"] == cur["d"]), None)
        if prev_same:
            if cur["d"] == "X" and cur["hi"] > prev_same["hi"] and signal != "buy":
                signal, signal_idx = "buy", i
            elif cur["d"] == "O" and cur["lo"] < prev_same["lo"] and signal != "sell":
                signal, signal_idx = "sell", i
    if cur:
        cols.append(cur)
    return {"columns": [{"d": c["d"], "lo": c["lo"], "hi": c["hi"]} for c in cols[-28:]],
            "signal": signal, "signal_age": (len(lv) - 1 - signal_idx) if signal_idx is not None else None,
            "box_pct": box_pct, "reversal": reversal, "current": cols[-1]["d"] if cols else None}


def technicals(xs):
    """All indicators for the latest close in xs."""
    if len(xs) < 60:
        return None
    price = xs[-1]
    s200, s50 = sma(xs, min(200, len(xs))), sma(xs, 50)
    r3m = price / xs[-64] - 1 if len(xs) > 64 else None
    return {"price": price, "sma200": s200, "sma50": s50, "above_200": price > s200,
            "golden": s50 is not None and s50 > s200, "r3m": r3m,
            "rsi": rsi(xs), "macd": macd(xs), "pnf": pnf(xs[-260:]), "from_high": price / max(xs[-252:]) - 1}
