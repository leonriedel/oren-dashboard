"""
EDGAR MOMENTUM · strategy (long-only, daily bars) — the rules of edgar_momentum_lab.py, switched on with EDGAR_STRATEGY=momentum

Universe : swing_config.UNIVERSE_TECH (tech, AI, chips, software, EV, space, quantum, crypto, biotech)
BREAKOUT : buy a new 50/100-day closing high in an uptrend (close > MA50 > MA200), strongest 6-month return first.
           Sell at the next open when the close falls under MA20 / MA50, or under a trailing stop from the highest close.
ROTATION : hold the MAX_OPEN strongest stocks by 6-month return; once a week sell what dropped out of the top MAX_OPEN × KEEP.
           Free slots are filled on any day (a cash account can only buy once the money from a sale is there).
FILTER   : optional — no new buys while QQQ is under its 200-day average.
Safety   : GTC stop at IBKR, MOM_STOP below the signal close.
"""
from __future__ import annotations
from datetime import date

import pandas as pd

import swing_config as cfg
from bounce_strategy import Signal

MIN_DOLLAR_VOL = 20_000_000


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c = d["close"]
    d["ma20"], d["ma50"], d["ma200"] = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(200).mean()
    d["hi"] = c.rolling(cfg.MOM_HIGH).max().shift(1)            # highest close of the N days before today
    d["r126"] = c / c.shift(126) - 1
    d["r63"] = c / c.shift(63) - 1
    d["dvol"] = (c * d["volume"]).rolling(20).mean()
    return d


def facts(df: pd.DataFrame) -> dict | None:
    """Last-day numbers for one stock, or None if there is not enough history."""
    if len(df) < 205:
        return None
    t = enrich(df).iloc[-1]
    rk = "r63" if cfg.MOM_RANK == 63 else "r126"
    if any(pd.isna(t[k]) for k in ("ma200", "ma50", "ma20", rk, "dvol", "hi")):
        return None
    close = float(t["close"])
    liquid = float(t["dvol"]) >= MIN_DOLLAR_VOL and close >= 5
    ma20, ma50, ma200 = float(t["ma20"]), float(t["ma50"]), float(t["ma200"])
    if cfg.MOM_TREND == "fast":                # RODEO: short uptrend, as in edgar_rodeo_lab.py
        strong, up = liquid, liquid and close > ma20 > ma50
    else:
        strong, up = liquid and close > ma200, liquid and close > ma50 > ma200
    return dict(close=close, ma20=ma20, ma50=ma50, ma200=ma200, hi=float(t["hi"]), r=float(t[rk]),
                strong=strong, breakout=up and close > float(t["hi"]))


def ranking(bars: dict) -> list[tuple[str, dict]]:
    """All stocks in a long-term uptrend, strongest 6-month return first."""
    rows = [(s, f) for s, f in ((s, facts(df)) for s, df in bars.items() if s in cfg.UNIVERSE) if f and f["strong"]]
    return sorted(rows, key=lambda r: -r[1]["r"])


def market_ok(qqq: pd.DataFrame | None) -> tuple[bool, str]:
    if not cfg.MOM_FILTER:
        return True, "market filter off"
    if qqq is None or len(qqq) < 200:
        return False, "market filter: no QQQ data — no new buys"
    c, ma = float(qqq["close"].iloc[-1]), float(qqq["close"].rolling(200).mean().iloc[-1])
    return c > ma, f"QQQ {c:.2f} {'>' if c > ma else '≤'} MA200 {ma:.2f}"


def week_of(day: str) -> str:
    y, w, _ = date.fromisoformat(str(day)).isocalendar()
    return f"{y}-{w:02d}"


def is_rebalance(day: str, state: dict) -> bool:
    """Rotation trades once a week: on Friday's close, or at the next run if a week was missed (holiday, offline, first start)."""
    d = date.fromisoformat(str(day))
    this, last = week_of(day), state.get("mom_rebalance_week")
    if last == this:
        return False
    if d.weekday() == 4:
        return True
    prev = week_of(str(date.fromordinal(d.toordinal() - 7)))
    return last != prev                     # the previous week's rebalance never happened → do it now


def _signal(symbol: str, f: dict, why: str, rank: float) -> Signal:
    close = round(f["close"], 2)
    stop = round(close * (1 - cfg.MOM_STOP), 2)
    limit = round(close * (1 + cfg.MOM_GAP_MAX), 2)
    exit_txt = ("weekly: sold when it drops out of the top " + str(cfg.MAX_OPEN * cfg.MOM_KEEP) if cfg.MOM_MODE == "rotation"
                else f"exit when close < MA{cfg.MOM_EXIT[2:]}" if cfg.MOM_EXIT in ("ma20", "ma50")
                else f"exit {cfg.MOM_TRAIL * 100:.0f}% below the highest close")
    return Signal(symbol, close, f["ma50"], 0.0, limit, stop,
                  [why, f"{'3' if cfg.MOM_RANK == 63 else '6'}-month return {f['r'] * 100:+.0f}% · close {close:.2f} · MA20 {f['ma20']:.2f} · MA50 {f['ma50']:.2f}",
                   f"{exit_txt} · emergency stop {stop}"], kind="mom", rank=rank)


def signals(bars: dict, blocked: set) -> list[Signal]:
    ranked = ranking(bars)
    if cfg.MOM_MODE == "rotation":
        return [_signal(s, f, f"rotation: rank {i + 1} of {len(ranked)} by 6-month return", i) for i, (s, f) in enumerate(ranked) if s not in blocked][:cfg.MAX_OPEN]
    return [_signal(s, f, f"breakout: close {f['close']:.2f} above the highest close of the last {cfg.MOM_HIGH} days ({f['hi']:.2f})", i)
            for i, (s, f) in enumerate(ranked) if f["breakout"] and s not in blocked]


def should_exit(symbol: str, df: pd.DataFrame, entry_date: str, bars: dict, rebalance: bool) -> tuple[bool, str]:
    """Called after the close for a position bought by the momentum rules."""
    f = facts(df)
    if f is None:
        return False, "hold (not enough history to judge)"
    if cfg.MOM_MODE == "rotation":
        if not rebalance:
            return False, "hold (rotation checks once a week)"
        keep = [s for s, _ in ranking(bars)][:cfg.MAX_OPEN * cfg.MOM_KEEP]
        if symbol in keep:
            return False, f"hold (rank {keep.index(symbol) + 1}, still in the top {len(keep)})"
        return True, f"dropped out of the top {cfg.MAX_OPEN * cfg.MOM_KEEP} by 6-month return"
    close = f["close"]
    if cfg.MOM_EXIT == "ma20" and close < f["ma20"]:
        return True, f"close {close:.2f} < MA20 {f['ma20']:.2f}"
    if cfg.MOM_EXIT == "ma50" and close < f["ma50"]:
        return True, f"close {close:.2f} < MA50 {f['ma50']:.2f}"
    if cfg.MOM_TRAIL > 0:
        since = df[[str(x) >= str(entry_date) for x in df.index]]
        high = float(since["close"].max()) if len(since) else close
        if close < high * (1 - cfg.MOM_TRAIL):
            return True, f"close {close:.2f} is {(1 - close / high) * 100:.0f}% below its highest close {high:.2f}"
    return False, f"hold (close {close:.2f}, MA50 {f['ma50']:.2f})"
