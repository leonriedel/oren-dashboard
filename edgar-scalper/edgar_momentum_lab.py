"""
EDGAR · MOMENTUM LAB — does buying the strongest tech and niche stocks (the Radar idea) pay, and how does it mix with Edgar?

  docker compose run --rm --no-deps edgar python edgar_momentum_lab.py            # $25,000 account
  docker compose run --rm --no-deps edgar python edgar_momentum_lab.py 3000

Universe: ~150 tech, AI, chip, software, EV, space, quantum, crypto and biotech names — today's stars AND fallen ones
(PTON, FSLY, BYND, LCID, PLUG, SEDG, UPST …). The list is still chosen with hindsight, so the honest yardstick is not the
S&P 500 but row "EW basket": simply holding every stock of the list in equal parts. A rule only earns its place if it
beats that basket per unit of drawdown, not just the index.

  A · BREAKOUT   buy a new 50/100-day closing high in an uptrend (close > MA50 > MA200), strongest 6-month return first;
                 sell when the close falls under a moving average or under a trailing stop from the highest close
  B · ROTATION   hold the N strongest stocks by 6-month return; once a week sell the ones that fell out of the top group
  C · MARKET FILTER  no new buys while the Nasdaq 100 (QQQ) is under its 200-day average
  D · MIX        Edgar as he trades today (70 stocks, 3 slots, RSI2 rule, −25 % stop) plus a momentum sleeve

Orders at the next open, costs 0.25 % per round trip (smaller, jumpier stocks than Edgar's), hard emergency stop −20 %
below entry as a resting order. No leverage: a position is never larger than the free cash.
✓ = profitable in both halves, still profitable with 2× costs, profit factor > 1.2.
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
import waldemar_decade_lab as D
import edgar_combo_lab as C

CAPITAL = C.CAPITAL
COMM = 0.0025
HARD_STOP = 0.20
START = "2011-01-01"
CACHE = os.path.join(W.STATE_DIR, "edgar_momentum_cache.pkl")
MIN_DOLLAR_VOL = 20_000_000

TECH = sorted(set((
    "NVDA AMD AVGO TSM ASML MU LRCX AMAT KLAC QCOM INTC TXN MRVL ON NXPI ADI MCHP SMCI ARM MPWR ENTG TER WOLF SWKS QRVO LSCC ALAB CRDO "
    "MSFT ORCL CRM ADBE NOW SNOW DDOG NET CRWD ZS PANW FTNT OKTA MDB TEAM WDAY HUBS TWLO DOCU ZM U PATH AI PLTR APP TTD SHOP "
    "PYPL AFRM UPST SOFI HOOD COIN MSTR MARA RIOT "
    "META GOOGL AMZN NFLX UBER ABNB DASH PINS SNAP ROKU SPOT RBLX ETSY EBAY LYFT BABA PDD JD SE MELI BIDU "
    "AAPL DELL HPE ANET VRT CSCO IBM PSTG NTAP WDC STX "
    "TSLA RIVN LCID NIO XPEV LI ENPH SEDG FSLR PLUG RUN CHPT QS "
    "RKLB ASTS LUNR IONQ RGTI QBTS SOUN BBAI JOBY ACHR OKLO SMR CCJ "
    "MRNA BNTX CRSP NTLA BEAM TDOC ILMN ISRG DXCM HIMS "
    "PTON FSLY BYND CVNA W OPEN DKNG CHWY").split()))


def load() -> dict:
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as f:
            c = pickle.load(f)
        if c.get("day") == date.today().isoformat():
            return c["data"]
    import yfinance as yf
    tickers = sorted(set(TECH + list(C.U70) + ["SPY", "QQQ"]))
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


def prep(df: pd.DataFrame) -> dict:
    c = df["close"]
    ma20, ma50, ma200 = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(200).mean()
    hi50, hi100 = c.rolling(50).max().shift(1), c.rolling(100).max().shift(1)
    r126 = c / c.shift(126) - 1
    liquid = (c * df["volume"]).rolling(20).mean() >= MIN_DOLLAR_VOL
    up = (c > ma50) & (ma50 > ma200) & liquid & (c >= 5)
    return dict(ix={d: i for i, d in enumerate(df.index)}, index=df.index, open=df["open"].values, low=df["low"].values, close=c.values,
                ma20=ma20.values, ma50=ma50.values, r126=r126.values,
                bo50=(up & (c > hi50)).fillna(False).values, bo100=(up & (c > hi100)).fillna(False).values,
                strong=(liquid & (c > ma200) & (c >= 5) & r126.notna()).fillna(False).values)


def by_day(P: dict, key: str) -> dict:
    """day → stocks with the flag set, strongest 6-month return first"""
    out = defaultdict(list)
    for s, a in P.items():
        for i in np.nonzero(a[key])[0]:
            r = a["r126"][i]
            if not np.isnan(r):
                out[a["index"][i]].append((-r, s))
    return {d: [s for _, s in sorted(v)] for d, v in out.items()}


def sim(P, dates, mode, cands, slots=3, exit="ma50", trail=0.0, keep=3, market=None, mult=1.0):
    """mode 'breakout': buy candidates of the day, exit by rule. mode 'rotation': weekly, hold the top `slots`, keep while in top slots×keep."""
    per = 1.0 / slots
    realized = 0.0
    pos, trades, curve, expo = {}, [], [], []
    equity = CAPITAL

    def close_out(s, px, why):
        nonlocal realized
        p = pos.pop(s)
        ret = (px - p["entry"]) / p["entry"] - COMM * mult
        realized += p["notional"] * ret
        trades.append({"ret": ret, "why": why, "days": p["n"]})

    for k, day in enumerate(dates[:-1]):
        nxt = dates[k + 1]
        rebalance = mode == "rotation" and nxt.weekday() < day.weekday()      # last trading day of the week
        ranked = cands.get(day, [])
        top_keep = set(ranked[:slots * keep]) if rebalance else None
        for s in list(pos):
            a, p = P[s], pos[s]
            i = a["ix"].get(day)
            if i is None:
                continue
            if a["low"][i] <= p["stop"]:
                close_out(s, min(a["open"][i], p["stop"]), "stop"); continue
            px = a["close"][i]
            p["last"] = px
            p["high"] = max(p["high"], px)
            p["n"] += 1
            j = a["ix"].get(nxt)
            if j is None:
                continue
            if mode == "rotation":
                out = rebalance and s not in top_keep
            else:
                out = (exit == "ma20" and px < a["ma20"][i]) or (exit == "ma50" and px < a["ma50"][i]) or (trail and px < p["high"] * (1 - trail))
            if out:
                close_out(s, a["open"][j], "rule")
        equity = CAPITAL + realized + sum(p["notional"] * (p["last"] / p["entry"] - 1) for p in pos.values())
        curve.append(equity)
        expo.append(sum(p["notional"] for p in pos.values()) / equity if equity > 0 else 0)
        free = slots - len(pos)
        allowed = market is None or market.get(day, False)
        if free > 0 and equity > 0 and allowed:          # rotation also fills a free slot on any day, as the live bot does
            for s in [x for x in ranked if x not in pos][:free]:
                a = P[s]
                j = a["ix"].get(nxt)
                if j is None:
                    continue
                cash = equity - sum(p["notional"] for p in pos.values())
                notional = min(equity * per, cash)
                if notional <= equity * per * 0.5:
                    continue
                entry = a["open"][j]
                pos[s] = {"entry": entry, "notional": notional, "n": 0, "stop": entry * (1 - HARD_STOP), "last": entry, "high": entry}
    return pd.Series(curve, index=dates[:len(curve)]), trades, float(np.mean(expo)) if expo else 0.0


def months(eq: pd.Series):
    m = eq.resample("ME").last().pct_change().dropna()
    return (float((m > 0).mean()), float(m.min()), float(m.mean())) if len(m) else (0.0, 0.0, 0.0)


def facts(eq: pd.Series):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1.0
    dd = float((eq / eq.cummax() - 1).min())
    return cagr, dd, yrs


HDR = f"{'variant':46} {'trd/mo':>6} {'CAGR':>7} {'maxDD':>7} {'1st½':>8} {'2nd½':>8} {'2×cost':>8} {'win':>5} {'avg':>7} {'PF':>5} {'days':>5} {'mo+':>5} {'worstM':>7} {'expo':>5}"


def run(name, res, P, dates, **kw):
    eq, tr, ex = sim(P, dates, **kw)
    eq2, _, _ = sim(P, dates, mult=2.0, **kw)
    r = [t["ret"] for t in tr]
    w, l = sum(x for x in r if x > 0), -sum(x for x in r if x < 0)
    cagr, dd, yrs = facts(eq)
    half = len(eq) // 2
    h1, h2 = eq.iloc[half - 1] / eq.iloc[0] - 1, eq.iloc[-1] / eq.iloc[half] - 1
    c2 = eq2.iloc[-1] / CAPITAL - 1
    pf = w / l if l else 0
    ok = h1 > 0 and h2 > 0 and c2 > 0 and pf > 1.2
    pos_m, worst, _ = months(eq)
    print(f"{name:46} {len(r) / (yrs * 12):6.1f} {cagr * 100:+6.1f}% {dd * 100:6.1f}% {h1 * 100:+7.0f}% {h2 * 100:+7.0f}% {c2 * 100:+7.0f}% "
          f"{(np.mean([x > 0 for x in r]) * 100 if r else 0):4.0f}% {(np.mean(r) * 100 if r else 0):+6.2f}% {pf:5.2f} {(np.mean([t['days'] for t in tr]) if tr else 0):5.0f} "
          f"{pos_m * 100:4.0f}% {worst * 100:+6.1f}% {ex * 100:4.0f}%  {'✓' if ok else ' '}", flush=True)
    res.append(dict(name=name, cagr=cagr, dd=dd, ok=ok, eq=eq))
    return res[-1]


def bench(name, eq):
    cagr, dd, _ = facts(eq)
    pos_m, worst, _ = months(eq)
    print(f"  {name:28} CAGR {cagr * 100:+6.1f}%  maxDD {dd * 100:6.1f}%  months positive {pos_m * 100:3.0f}%  worst month {worst * 100:+6.1f}%  → {cagr / abs(dd):.2f} return per unit of drawdown")


def section(t):
    print(f"\n{t}"); print(HDR); print("─" * len(HDR))


def main():
    raw = load()
    spy, qqq = raw["SPY"], raw["QQQ"]
    ma200 = spy["close"].rolling(200).mean()
    dates = [d for d in spy.index if not pd.isna(ma200.loc[d])]
    qqq_ok = (qqq["close"] > qqq["close"].rolling(200).mean()).reindex(spy.index).fillna(False).to_dict()
    P = {s: prep(raw[s]) for s in TECH if s in raw}
    B50, B100, ROT = by_day(P, "bo50"), by_day(P, "bo100"), by_day(P, "strong")

    # yardsticks
    rets = pd.DataFrame({s: raw[s]["close"].pct_change() for s in P}).reindex(dates)
    ew = (1 + rets.mean(axis=1).fillna(0)).cumprod() * CAPITAL                      # equal parts of every listed stock, rebalanced daily
    spy_eq = spy.loc[dates, "close"] / spy.loc[dates[0], "close"] * CAPITAL
    qqq_eq = (qqq["close"].reindex(dates).ffill() / qqq["close"].reindex(dates).ffill().iloc[0]) * CAPITAL
    print(f"\nEDGAR · MOMENTUM LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]} · ${CAPITAL:,.0f} · {len(P)} of {len(TECH)} tech/niche stocks found")
    print("YARDSTICKS (buy and hold)")
    bench("S&P 500", spy_eq); bench("Nasdaq 100 (QQQ)", qqq_eq); bench("EW basket (the whole list)", ew)

    res: list = []
    go = lambda name, **kw: run(name, res, P, dates, **kw)

    section("A · BREAKOUT (no market filter)")
    go("50d high · exit close < MA20 · 3 slots", mode="breakout", cands=B50, exit="ma20")
    go("50d high · exit close < MA50 · 3 slots", mode="breakout", cands=B50, exit="ma50")
    go("50d high · trail −15 % · 3 slots", mode="breakout", cands=B50, exit="", trail=0.15)
    go("50d high · trail −25 % · 3 slots", mode="breakout", cands=B50, exit="", trail=0.25)
    go("100d high · exit close < MA50 · 3 slots", mode="breakout", cands=B100, exit="ma50")
    go("100d high · trail −25 % · 3 slots", mode="breakout", cands=B100, exit="", trail=0.25)
    go("100d high · exit close < MA50 · 5 slots", mode="breakout", cands=B100, exit="ma50", slots=5)
    go("100d high · exit close < MA50 · 1 slot", mode="breakout", cands=B100, exit="ma50", slots=1)

    section("B · ROTATION (weekly, strongest 6-month return)")
    go("top 3 · keep while in top 9", mode="rotation", cands=ROT, slots=3, keep=3)
    go("top 3 · keep while in top 15", mode="rotation", cands=ROT, slots=3, keep=5)
    go("top 5 · keep while in top 15", mode="rotation", cands=ROT, slots=5, keep=3)
    go("top 1 · keep while in top 5", mode="rotation", cands=ROT, slots=1, keep=5)

    section("C · WITH MARKET FILTER (no new buys while QQQ < MA200)")
    go("50d high · exit close < MA50 · 3 slots · filter", mode="breakout", cands=B50, exit="ma50", market=qqq_ok)
    go("100d high · exit close < MA50 · 3 slots · filter", mode="breakout", cands=B100, exit="ma50", market=qqq_ok)
    go("100d high · trail −25 % · 3 slots · filter", mode="breakout", cands=B100, exit="", trail=0.25, market=qqq_ok)
    go("top 3 · keep top 9 · filter", mode="rotation", cands=ROT, slots=3, keep=3, market=qqq_ok)
    go("top 3 · keep top 15 · filter", mode="rotation", cands=ROT, slots=3, keep=5, market=qqq_ok)
    go("top 5 · keep top 15 · filter", mode="rotation", cands=ROT, slots=5, keep=3, market=qqq_ok)

    passed = [r for r in res if r["ok"]]
    ew_cagr, ew_dd, _ = facts(ew)
    print(f"\nRANKING · passed (✓), by return per unit of drawdown   [EW basket: {ew_cagr / abs(ew_dd):.2f} · CAGR {ew_cagr * 100:+.1f}% · maxDD {ew_dd * 100:.1f}%]")
    for r in sorted(passed, key=lambda r: -r["cagr"] / abs(r["dd"]))[:8]:
        print(f"  {r['name']:46} {r['cagr'] / abs(r['dd']):.2f}   CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%" + ("   beats the basket" if r["cagr"] / abs(r["dd"]) > ew_cagr / abs(ew_dd) else ""))
    if not passed:
        print("  none passed"); return
    best = max(passed, key=lambda r: r["cagr"] / abs(r["dd"]))

    # D · mix with Edgar as he trades today
    EP = {s: C.prep(raw[s]) for s in C.U70 if s in raw}
    e_eq, _, _ = C.sim(EP, dates, {}, main=C.candidates(EP, "bb", "bb_rank"), second=C.candidates(EP, "rsi5", "rsi_rank"))
    er, mr = e_eq.pct_change().fillna(0), best["eq"].pct_change().fillna(0)
    print(f"\nD · MIX · Edgar today + momentum sleeve ({best['name']}) · rebalanced daily, no extra costs counted")
    print(f"  correlation of daily returns Edgar ↔ momentum: {er.corr(mr):+.2f}   (near 0 = they help each other)")
    mixes = {}
    for label, wm in (("Edgar only", 0.0), ("75 % Edgar + 25 % momentum", 0.25), ("50 % + 50 %", 0.5), ("25 % Edgar + 75 % momentum", 0.75), ("Momentum only", 1.0)):
        eq = (1 + (1 - wm) * er + wm * mr).cumprod() * CAPITAL
        mixes[label] = eq
        bench(label, eq)
    print("\nYEAR BY YEAR")
    D.yearly({"S&P 500": spy_eq, "EW basket": ew, "Edgar": e_eq, "Momentum": best["eq"], "75/25 mix": mixes["75 % Edgar + 25 % momentum"]})
    print(f"\nbest momentum variant = {best['name']}")
    print("Reminder: the stock list is picked with today's knowledge. Trust the comparison with the EW basket and the worst month, not the headline CAGR.")


if __name__ == "__main__":
    main()
