"""
EDGAR · NOISE-AREA LAB — the intraday momentum strategy of Zarattini, Aziz & Barbon, "Beat the Market: An Effective
Intraday Momentum Strategy for S&P500 ETF (SPY)" (2024), rebuilt on 5-minute bars of the last ~2 years.

  docker compose run --rm --no-deps edgar python edgar_noise_lab.py            # $2,700 account
  docker compose run --rm --no-deps edgar python edgar_noise_lab.py 2700

Rules (as close to the paper as 5-minute bars allow):
  · noise area: for every time of day, the average absolute move from the day's open over the last 14 days (σ).
    upper = max(open, yesterday's close) × (1 + σ) · lower = min(open, yesterday's close) × (1 − σ)
  · checked every half hour from 10:00 to 15:30: close above upper → long · below lower → short (long/short versions)
  · trailing exit: long is closed when the price falls below max(upper, VWAP), short when above min(lower, VWAP)
  · everything is closed at 16:00, never held overnight
  · size: fixed 1× (what a cash account can do), or volatility-targeted (2 % daily target, max 4×) as in the paper —
    4× and short selling are only possible with futures in a margin account (e.g. Micro E-mini S&P 500)
EU retail clients cannot buy SPY/QQQ themselves; the lab uses them as the signal and price, the live bot would trade futures.
Costs: 0.02 % per side (futures-like), plus a test with 3× costs.

The columns that answer "does it make money every day?":
  day+ / week+ / month+  share of days / weeks / months that ended in profit
"""
from __future__ import annotations
import os
import pickle
import sys
from datetime import date

import numpy as np
import pandas as pd

import waldemar_short_lab as W
import edgar_daytrade_lab as DL

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 2700.0
COST_SIDE = 0.0002
CACHE = os.path.join(W.STATE_DIR, "edgar_noise_cache.pkl")
SYMBOLS = ["SPY", "QQQ"]
LOOKBACK = 14


def load() -> dict:
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as f:
            c = pickle.load(f)
        if c.get("day") == date.today().isoformat():
            return c["data"]
    if not DL.cfg.POLYGON_KEY:
        sys.exit("POLYGON_API_KEY missing in .env")
    print("downloading 5-minute bars for SPY and QQQ from Polygon (about a minute) …", flush=True)
    data = {}
    for s in SYMBOLS:
        data[s] = DL.fetch(s)
        print(f"  {s}: {len(data[s]):,} bars since {data[s].index[0].date()}", flush=True)
    with open(CACHE, "wb") as f:
        pickle.dump({"day": date.today().isoformat(), "data": data}, f)
    return data


def days_of(df: pd.DataFrame) -> list[dict]:
    out = []
    for d, g in df.groupby(df.index.date):
        if len(g) != 78:                                    # full regular sessions only (no half days, no gaps)
            continue
        tp = (g["high"] + g["low"] + g["close"]) / 3
        out.append(dict(day=d, open=g["open"].values, close=g["close"].values,
                        vwap=((tp * g["volume"]).cumsum() / g["volume"].cumsum()).values))
    return out


DECIDE = [i for i in range(78) if (i + 1) % 6 == 0 and 5 <= i <= 71]     # bars ending 10:00, 10:30, … 15:30


def sim(days: list[dict], allow_short: bool, voltarget: bool, mult: float = 1.0):
    eq, curve, idx, n_trades = CAPITAL, [], [], 0
    moves, rets = [], []                                     # per-day |close/open − 1| profiles, daily close-to-close returns
    for k, d in enumerate(days):
        o, c, vw = d["open"][0], d["close"], d["vwap"]
        prof = np.abs(c / o - 1)
        if k > LOOKBACK:
            sigma = np.mean(moves[-LOOKBACK:], axis=0)
            prev = days[k - 1]["close"][-1]
            upper, lower = max(o, prev) * (1 + sigma), min(o, prev) * (1 - sigma)
            lev = 1.0
            if voltarget:
                dv = np.std(rets[-LOOKBACK:]) if len(rets) >= LOOKBACK else None
                lev = min(4.0, 0.02 / dv) if dv else 1.0
            pos, entry, day_ret = 0, 0.0, 0.0
            for i in DECIDE:
                px = c[i]
                if pos == 1 and px < max(upper[i], vw[i]):
                    day_ret += (d["open"][i + 1] / entry - 1) - 2 * COST_SIDE * mult; pos = 0; n_trades += 1
                elif pos == -1 and px > min(lower[i], vw[i]):
                    day_ret += (entry / d["open"][i + 1] - 1) - 2 * COST_SIDE * mult; pos = 0; n_trades += 1
                if pos == 0 and i < 71:
                    if px > upper[i]:
                        pos, entry = 1, d["open"][i + 1]
                    elif allow_short and px < lower[i]:
                        pos, entry = -1, d["open"][i + 1]
            if pos == 1:
                day_ret += (c[-1] / entry - 1) - 2 * COST_SIDE * mult; n_trades += 1
            elif pos == -1:
                day_ret += (entry / c[-1] - 1) - 2 * COST_SIDE * mult; n_trades += 1
            eq *= 1 + lev * day_ret
            curve.append(eq); idx.append(pd.Timestamp(d["day"]))
        moves.append(prof)
        if k > 0:
            rets.append(c[-1] / days[k - 1]["close"][-1] - 1)
    return pd.Series(curve, index=idx), n_trades


HDR = f"{'variant':40} {'trd/day':>7} {'year %':>7} {'maxDD':>7} {'worstM':>7} {'day+':>5} {'week+':>6} {'month+':>7} {'1st½':>7} {'2nd½':>7} {'3×cost':>7}"


def row(name, days, **kw):
    eq, n = sim(days, **kw)
    eq3, _ = sim(days, mult=3.0, **kw)
    if len(eq) < 60:
        print(f"{name:40} too little data"); return
    daily = eq.pct_change().dropna()
    traded = daily[daily != 0]
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    end = eq.iloc[-1] / CAPITAL
    ann = end ** (1 / yrs) - 1 if end > 0 else -1.0
    dd = (eq / eq.cummax() - 1).min()
    wk = eq.resample("W").last().pct_change().dropna()
    m = eq.resample("ME").last().pct_change().dropna()
    half = len(eq) // 2
    h1, h2 = eq.iloc[half - 1] / CAPITAL - 1, eq.iloc[-1] / eq.iloc[half] - 1
    ok = h1 > 0 and h2 > 0 and eq3.iloc[-1] > CAPITAL
    print(f"{name:40} {n / len(eq):7.2f} {ann * 100:+6.1f}% {dd * 100:6.1f}% {m.min() * 100:+6.1f}% {(traded > 0).mean() * 100:4.0f}% "
          f"{(wk > 0).mean() * 100:5.0f}% {(m > 0).mean() * 100:6.0f}% {h1 * 100:+6.0f}% {h2 * 100:+6.0f}% {(eq3.iloc[-1] / CAPITAL - 1) * 100:+6.0f}%  {'✓' if ok else ' '}", flush=True)


def main():
    data = load()
    print(f"\nEDGAR · NOISE-AREA LAB (Zarattini/Aziz/Barbon 2024) · ${CAPITAL:,.0f} · costs {COST_SIDE * 100:.2f}% per side")
    print("day+ counts only days on which the bot traded.")
    for s in SYMBOLS:
        days = days_of(data[s])
        bh = pd.Series([d["close"][-1] for d in days], index=[pd.Timestamp(d["day"]) for d in days])
        bh_ann = (bh.iloc[-1] / bh.iloc[LOOKBACK]) ** (365.25 / (bh.index[-1] - bh.index[LOOKBACK]).days) - 1
        print(f"\n{s} · {days[0]['day']} → {days[-1]['day']} · {len(days)} full days · buy & hold {bh_ann * 100:+.1f}%/yr, maxDD {(bh / bh.cummax() - 1).min() * 100:.1f}%")
        print(HDR); print("─" * len(HDR))
        row("long only · 1× (cash account)", days, allow_short=False, voltarget=False)
        row("long only · vol-target ≤4×", days, allow_short=False, voltarget=True)
        row("long + short · 1×", days, allow_short=True, voltarget=False)
        row("long + short · vol-target ≤4× (paper)", days, allow_short=True, voltarget=True)
    print("\nOnly ~2 years (the paper used 2007–2024). A ✓ is a reason for paper trading, not for real money.")


if __name__ == "__main__":
    main()
