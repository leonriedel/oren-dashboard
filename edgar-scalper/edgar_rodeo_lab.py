"""
EDGAR · RODEO LAB — the most aggressive set-ups that can still be tested honestly. What do they really do?

  docker compose run --rm --no-deps edgar python edgar_rodeo_lab.py            # $3,000 account
  docker compose run --rm --no-deps edgar python edgar_rodeo_lab.py 3000

  R · CONCENTRATED BREAKOUT  only 1–3 positions, the fastest risers (3-month return) of ~140 tech/niche stocks,
                             buy a new 20/50-day closing high in a short uptrend (close > MA20 > MA50),
                             sell 10 / 15 / 25 % below the highest close since entry. Hard stop −20 %.
  L · LEVERAGED TREND        3× Nasdaq 100, 3× gold, 3× silver (simulated from QQQ / GLD / SLV, daily reset, 1 %/yr fee):
                             hold the strongest of the three while its underlying is above its 20/50-day average, else cash.
                             (Such 3× products are listed in Europe; the lab only simulates them.)
  X · MIX                    half leveraged trend, half concentrated breakout.

Orders at the next open, 0.3 % per round trip. No borrowing: the 3× comes from the product, the account itself is cash.
The stock list is picked with today's knowledge, so returns are too high — trust the RISK columns:
  maxDD     the deepest fall from a high
  worstM    the worst calendar month
  12M<−50%  share of all 12-month stretches that ended with more than half the money gone
  ruin      lowest point as a share of the starting money
"""
from __future__ import annotations
import os
import pickle
import sys
from collections import defaultdict
from datetime import date

import numpy as np
import pandas as pd

import waldemar_short_lab as W
import edgar_momentum_lab as M

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 3000.0
COMM = 0.003
HARD_STOP = 0.20
LEV_FEE = 0.01
START = "2011-01-01"
CACHE = os.path.join(W.STATE_DIR, "edgar_rodeo_cache.pkl")
MIN_DOLLAR_VOL = 20_000_000
LEV_ASSETS = {"QQQ": "3× Nasdaq", "GLD": "3× gold", "SLV": "3× silver"}


def load() -> dict:
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as f:
            c = pickle.load(f)
        if c.get("day") == date.today().isoformat():
            return c["data"]
    import yfinance as yf
    tickers = sorted(set(M.TECH + ["SPY", "QQQ", "GLD", "SLV"]))
    print(f"downloading {len(tickers)} tickers from Yahoo since {START} (takes a minute) …", flush=True)
    data = {}
    for k in range(0, len(tickers), 60):
        chunk = tickers[k:k + 60]
        raw = yf.download(chunk, start=START, auto_adjust=True, group_by="ticker", progress=False, threads=True)
        for t in chunk:
            try:
                df = raw[t].rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
                if len(df) > 300:
                    df.index = pd.to_datetime(df.index).tz_localize(None)
                    data[t] = df
            except Exception:
                pass
    print(f"  got {len(data)} tickers", flush=True)
    with open(CACHE, "wb") as f:
        pickle.dump({"day": date.today().isoformat(), "data": data}, f)
    return data


# ─── R · concentrated breakout ───
def prep(df: pd.DataFrame) -> dict:
    c = df["close"]
    ma20, ma50 = c.rolling(20).mean(), c.rolling(50).mean()
    r63 = c / c.shift(63) - 1
    liquid = (c * df["volume"]).rolling(20).mean() >= MIN_DOLLAR_VOL
    up = (c > ma20) & (ma20 > ma50) & liquid & (c >= 5)
    return dict(ix={d: i for i, d in enumerate(df.index)}, index=df.index, open=df["open"].values, low=df["low"].values,
                close=c.values, r63=r63.values,
                bo20=(up & (c > c.rolling(20).max().shift(1))).fillna(False).values,
                bo50=(up & (c > c.rolling(50).max().shift(1))).fillna(False).values)


def by_day(P: dict, key: str) -> dict:
    out = defaultdict(list)
    for s, a in P.items():
        for i in np.nonzero(a[key])[0]:
            r = a["r63"][i]
            if not np.isnan(r):
                out[a["index"][i]].append((-r, s))
    return {d: [s for _, s in sorted(v)] for d, v in out.items()}


def sim_breakout(P, dates, cands, slots, trail, capital=CAPITAL, mult=1.0):
    per = 1.0 / slots
    realized = 0.0
    pos, trades, curve = {}, [], []
    for k, day in enumerate(dates[:-1]):
        nxt = dates[k + 1]
        for s in list(pos):
            a, p = P[s], pos[s]
            i = a["ix"].get(day)
            if i is None:
                continue
            if a["low"][i] <= p["stop"]:
                px = min(a["open"][i], p["stop"])
                realized += p["notional"] * ((px - p["entry"]) / p["entry"] - COMM * mult); trades.append(px / p["entry"] - 1); pos.pop(s); continue
            px = a["close"][i]
            p["last"], p["high"] = px, max(p["high"], px)
            j = a["ix"].get(nxt)
            if j is not None and px < p["high"] * (1 - trail):
                out = a["open"][j]
                realized += p["notional"] * ((out - p["entry"]) / p["entry"] - COMM * mult); trades.append(out / p["entry"] - 1); pos.pop(s)
        equity = capital + realized + sum(p["notional"] * (p["last"] / p["entry"] - 1) for p in pos.values())
        curve.append(equity)
        free = slots - len(pos)
        if free > 0 and equity > 0:
            for s in [x for x in cands.get(day, []) if x not in pos][:free]:
                a = P[s]
                j = a["ix"].get(nxt)
                if j is None:
                    continue
                cash = equity - sum(p["notional"] for p in pos.values())
                notional = min(equity * per, cash)
                if notional < equity * per * 0.5:
                    break
                e = a["open"][j]
                pos[s] = {"entry": e, "notional": notional, "stop": e * (1 - HARD_STOP), "last": e, "high": e}
    return pd.Series(curve, index=dates[:len(curve)]), trades


# ─── L · leveraged trend ───
def lev_series(close: pd.Series) -> pd.Series:
    r = close.pct_change().fillna(0)
    return (1 + (3 * r - LEV_FEE / 252)).clip(lower=0).cumprod()


def sim_lev(raw, dates, ma, capital=CAPITAL, mult=1.0):
    under = {k: raw[k]["close"].reindex(dates).ffill() for k in LEV_ASSETS}
    lev = {k: lev_series(v) for k, v in under.items()}
    trend = {k: v > v.rolling(ma).mean() for k, v in under.items()}
    mom = {k: v / v.shift(63) - 1 for k, v in under.items()}
    eq, hold, trades, curve = capital, None, [], []
    for k, day in enumerate(dates):
        if k > 0 and hold:
            eq *= lev[hold].iloc[k] / lev[hold].iloc[k - 1]
        curve.append(eq)
        ok = [a for a in LEV_ASSETS if bool(trend[a].iloc[k]) and not np.isnan(mom[a].iloc[k])]
        want = max(ok, key=lambda a: mom[a].iloc[k]) if ok else None
        if want != hold:
            eq *= 1 - COMM * mult / 2 * ((hold is not None) + (want is not None))
            if hold:
                trades.append(0)
            hold = want
    return pd.Series(curve, index=dates)


# ─── report ───
def stats(eq: pd.Series) -> dict:
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    end = eq.iloc[-1] / eq.iloc[0]
    cagr = end ** (1 / yrs) - 1 if end > 0 else -1.0
    dd = float((eq / eq.cummax() - 1).min())
    m = eq.resample("ME").last().pct_change().dropna()
    r12 = (eq / eq.shift(252) - 1).dropna()
    half = len(eq) // 2
    return dict(cagr=cagr, dd=dd, worst=float(m.min()) if len(m) else 0.0, mpos=float((m > 0).mean()) if len(m) else 0.0,
                p50=float((r12 < -0.5).mean()) if len(r12) else 0.0, best12=float(r12.max()) if len(r12) else 0.0,
                ruin=float(eq.min() / eq.iloc[0]), h1=eq.iloc[half - 1] / eq.iloc[0] - 1, h2=eq.iloc[-1] / eq.iloc[half] - 1, end=end)


HDR = f"{'variant':44} {'trd/mo':>6} {'CAGR':>7} {'maxDD':>7} {'worstM':>7} {'mo+':>5} {'12M<−50%':>9} {'best12M':>8} {'ruin':>6} {'1st½':>7} {'2nd½':>7} {'2×cost':>7}"


def row(name, eq, eq2, trades_n=None):
    s, s2 = stats(eq), stats(eq2)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    tpm = f"{trades_n / (yrs * 12):6.1f}" if trades_n is not None else f"{'':>6}"
    ok = s["h1"] > 0 and s["h2"] > 0 and s2["end"] > 1
    print(f"{name:44} {tpm} {s['cagr'] * 100:+6.1f}% {s['dd'] * 100:6.1f}% {s['worst'] * 100:+6.1f}% {s['mpos'] * 100:4.0f}% "
          f"{s['p50'] * 100:8.0f}% {s['best12'] * 100:+7.0f}% {s['ruin'] * 100:5.0f}% {s['h1'] * 100:+6.0f}% {s['h2'] * 100:+6.0f}% {(s2['end'] - 1) * 100:+6.0f}%  {'✓' if ok else ' '}", flush=True)
    return dict(name=name, eq=eq, ok=ok, **s)


def main():
    raw = load()
    spy = raw["SPY"]
    dates = [d for d in spy.index if d >= spy.index[0] + pd.Timedelta(days=300)]
    dates = pd.DatetimeIndex(dates)
    P = {s: prep(raw[s]) for s in M.TECH if s in raw}
    B20, B50 = by_day(P, "bo20"), by_day(P, "bo50")
    print(f"\nEDGAR · RODEO LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]} · ${CAPITAL:,.0f} · {len(P)} stocks")
    print(HDR); print("─" * len(HDR))
    res = []
    for name, k in (("S&P 500 (hold)", "SPY"), ("Nasdaq 100 (hold)", "QQQ")):
        eq = raw[k]["close"].reindex(dates).ffill(); eq = eq / eq.iloc[0] * CAPITAL
        res.append(row(name, eq, eq))
    q3 = lev_series(raw["QQQ"]["close"].reindex(dates).ffill()) * CAPITAL
    res.append(row("3× Nasdaq (hold, no rules)", q3, q3))

    print("\nR · CONCENTRATED BREAKOUT")
    for slots in (1, 2, 3):
        for hi, C in (("20d", B20), ("50d", B50)):
            for trail in (0.10, 0.15, 0.25):
                eq, tr = sim_breakout(P, dates, C, slots, trail)
                eq2, _ = sim_breakout(P, dates, C, slots, trail, mult=2.0)
                res.append(row(f"{slots} slot{'s' if slots > 1 else ' '} · {hi} high · trail −{trail * 100:.0f}%", eq, eq2, len(tr)))

    print("\nL · LEVERAGED TREND (3× Nasdaq / gold / silver)")
    for ma in (20, 50, 100):
        res.append(row(f"strongest of 3 · above MA{ma}", sim_lev(raw, dates, ma), sim_lev(raw, dates, ma, mult=2.0)))

    print("\nX · MIX · 50 % leveraged trend + 50 % concentrated breakout (rebalanced daily)")
    best_r = max((r for r in res if r["name"].startswith(("1 slot", "2 slots", "3 slots")) and r["ok"]), key=lambda r: r["cagr"] / abs(r["dd"]), default=None)
    best_l = max((r for r in res if r["name"].startswith("strongest") and r["ok"]), key=lambda r: r["cagr"] / abs(r["dd"]), default=None)
    if best_r and best_l:
        a, b = best_r["eq"].pct_change().fillna(0), best_l["eq"].reindex(best_r["eq"].index).pct_change().fillna(0)
        mix = (1 + 0.5 * a + 0.5 * b).cumprod() * CAPITAL
        res.append(row(f"mix: {best_r['name'][:18]} + {best_l['name'][:16]}", mix, mix))
        print(f"  correlation of daily returns: {a.corr(b):+.2f}")
    else:
        print("  skipped — no breakout or no leveraged variant passed")

    print("\nHOW BAD CAN IT GET — the 5 variants with the highest return")
    for r in sorted(res, key=lambda r: -r["cagr"])[:5]:
        print(f"  {r['name']:44} {r['cagr'] * 100:+6.1f}%/yr · fell to {r['ruin'] * 100:.0f}% of the start at its lowest · deepest fall {r['dd'] * 100:.0f}% · "
              f"{r['p50'] * 100:.0f}% of 12-month stretches lost more than half · best 12 months {r['best12'] * 100:+.0f}%")
    print("\nEdgar today (50d high, trail −25 %, 5 slots) for comparison:")
    eq, tr = sim_breakout(P, dates, B50, 5, 0.25); eq2, _ = sim_breakout(P, dates, B50, 5, 0.25, mult=2.0)
    row("5 slots · 50d high · trail −25% (≈ Edgar today)", eq, eq2, len(tr))
    print("\nReminder: picked with today's knowledge, 3× products simulated. The risk columns are the honest part.")


if __name__ == "__main__":
    main()
