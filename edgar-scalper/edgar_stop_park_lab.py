"""
EDGAR · STOP & PARK LAB
  1 · Which stop-loss costs the least return and still protects?  (the live 3×ATR stop cost ~4 points in edgar_max_lab.py)
  2 · Parking idle cash in an S&P 500 ETF with REAL fees — from which account size does it pay?

  docker compose run --rm --no-deps edgar python edgar_stop_park_lab.py

Base = Edgar TURBO (70 stocks, band 1.75σ). Same 14-year data and stock costs as the other labs.
Part 1: every stop is run on three set-ups (3 slots · 5 slots · the old 30 stocks) so one lucky run cannot fool us —
        the "avg" column is what counts. worst = worst single trade, stops = share of trades ended by the stop.
Part 2: each ETF order costs a fixed $2 + 0.05 % (IBKR minimum commission + spread); the ETF is only re-balanced when the
        idle amount moved by more than 5 % of the account (or when cash is needed for a stock).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

import waldemar_short_lab as W
import waldemar_decade_lab as D
import edgar_max_lab as M

COMM = D.EDGAR_COMM


def sim(data, sp, dates, spy, capital=10000.0, slots=3, stop=None, park=False, etf_fixed=0.0, etf_pct=0.0002, band=0.0, mult=1.0):
    """stop = None | ("atr", k) | ("atr_close", k) | ("pct", x) | ("pct_close", x)
       *_close = checked only after the close → sold at the next open (no intraday order at the broker)."""
    per = 1.0 / slots
    sig = {s: sp["entry"](d).fillna(False) for s, d in data.items()}
    rnk = {s: sp["rank"](d) for s, d in data.items()}
    closes = {s: d["close"] for s, d in data.items()}
    spy_ret = spy["close"].pct_change().fillna(0)
    realized = park_pnl = parked = 0.0
    pos, trades, curve, etf_orders = {}, [], [], 0
    equity = capital
    intraday = bool(stop) and not stop[0].endswith("_close")

    def last_close(s, day):
        c = closes[s]
        return c.iloc[c.index.searchsorted(day, side="right") - 1]

    def close_out(s, px, why):
        nonlocal realized
        p = pos.pop(s)
        ret = (px - p["entry"]) / p["entry"] - COMM * mult
        realized += p["notional"] * ret
        trades.append({"ret": ret, "why": why})

    for i, day in enumerate(dates[:-1]):
        nxt = dates[i + 1]
        if park:
            park_pnl += parked * spy_ret.get(day, 0.0)
        if intraday:
            for s in list(pos):
                d, p = data[s], pos[s]
                if day in d.index and d.at[day, "low"] <= p["stop"]:
                    close_out(s, min(d.at[day, "open"], p["stop"]), "stop")
        for s in list(pos):
            d, p = data[s], pos[s]
            if day in d.index and nxt in d.index:
                p["n"] += 1
                r = d.loc[day]
                if stop and not intraday and r["close"] < p["stop"]:
                    close_out(s, d.at[nxt, "open"], "stop")
                elif sp["exit"](r, p["entry"], p["n"]):
                    close_out(s, d.at[nxt, "open"], "rule")
        invested = sum(p["notional"] * last_close(s, day) / p["entry"] for s, p in pos.items())
        basis = sum(p["notional"] for p in pos.values())
        equity = capital + realized + park_pnl + (invested - basis)
        curve.append(equity)
        free = slots - len(pos)
        if free > 0 and equity > 0:
            cands = [(rnk[s].get(day, np.inf), s) for s in data if s not in pos and bool(sig[s].get(day, False)) and nxt in data[s].index]
            for _, s in sorted(cands)[:free]:
                r = data[s].loc[day]
                entry = data[s].at[nxt, "open"]
                st = None
                if stop:
                    st = r["close"] - stop[1] * r["atr"] if stop[0].startswith("atr") else entry * (1 - stop[1])
                pos[s] = {"entry": entry, "notional": equity * per, "n": 0, "stop": st}
        if park:
            idle = max(equity - sum(p["notional"] for p in pos.values()), 0)
            if idle < parked or abs(idle - parked) > band * max(equity, 0):      # need cash, or drifted far enough
                turn = abs(idle - parked)
                if turn > 1:
                    park_pnl -= (etf_fixed + turn * etf_pct) * mult
                    etf_orders += 1
                    parked = idle
    return pd.Series(curve, index=dates[:len(curve)]), trades, etf_orders


def stat(eq, capital):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / capital) ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1
    return cagr, (eq / eq.cummax() - 1).min(), yrs


def main():
    c = D.load()
    data = {s: M.prep(df) for s, df in c["data"].items()}
    spy = data["SPY"]
    dates = [d for d in spy.index if not pd.isna(spy.loc[d, "ma200"])]
    u30 = {s: d for s, d in data.items() if s in W.STOCKS}
    u70 = {s: d for s, d in data.items() if s in D.STOCKS}
    T = M.spec()
    setups = [("70·3 slots", u70, 3), ("70·5 slots", u70, 5), ("30·3 slots", u30, 3)]
    print(f"\nEDGAR · STOP & PARK LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]}")

    print("\n1 · STOP-LOSS VARIANTS   (CAGR / maxDD per set-up)")
    hdr = f"{'stop':38} " + " ".join(f"{n:>17}" for n, _, _ in setups) + f" {'avg CAGR':>9} {'avg DD':>8} {'worst':>7} {'stops':>6} {'2×cost':>7}"
    print(hdr); print("─" * len(hdr))
    stops = [
        ("no stop", None),
        ("2×ATR · order at broker", ("atr", 2.0)),
        ("3×ATR · order at broker  ← live", ("atr", 3.0)),
        ("4×ATR · order at broker", ("atr", 4.0)),
        ("5×ATR · order at broker", ("atr", 5.0)),
        ("6×ATR · order at broker", ("atr", 6.0)),
        ("3×ATR · checked at close", ("atr_close", 3.0)),
        ("4×ATR · checked at close", ("atr_close", 4.0)),
        ("−10 % from entry · order at broker", ("pct", 0.10)),
        ("−15 % from entry · order at broker", ("pct", 0.15)),
        ("−20 % from entry · order at broker", ("pct", 0.20)),
        ("−25 % from entry · order at broker", ("pct", 0.25)),
    ]
    rows = []
    for name, st in stops:
        cells, cagrs, dds, worst, nstop, ntr, ok2 = [], [], [], 0.0, 0, 0, True
        for _, u, sl in setups:
            eq, tr, _ = sim(u, T, dates, spy, slots=sl, stop=st)
            eq2, _, _ = sim(u, T, dates, spy, slots=sl, stop=st, mult=2.0)
            cg, dd, _ = stat(eq, 10000.0)
            cells.append(f"{cg * 100:+6.1f}% / {dd * 100:5.1f}%"); cagrs.append(cg); dds.append(dd)
            worst = min(worst, min((t["ret"] for t in tr), default=0.0))
            nstop += sum(t["why"] == "stop" for t in tr); ntr += len(tr)
            ok2 = ok2 and eq2.iloc[-1] > 10000.0
        print(f"{name:38} " + " ".join(f"{x:>17}" for x in cells) + f" {np.mean(cagrs) * 100:+8.1f}% {np.mean(dds) * 100:7.1f}% {worst * 100:6.0f}% {nstop / max(ntr, 1) * 100:5.0f}% {'ok' if ok2 else 'FAIL':>7}", flush=True)
        rows.append((name, np.mean(cagrs), np.mean(dds), worst))
    base = next(r for r in rows if "live" in r[0])
    print(f"\nby average return:")
    for name, cg, dd, worst in sorted(rows, key=lambda r: -r[1]):
        print(f"  {name:38} avg CAGR {cg * 100:+5.1f}%  avg maxDD {dd * 100:6.1f}%  worst trade {worst * 100:4.0f}%   ({(cg - base[1]) * 100:+.1f} points vs live)")

    print("\n2 · PARKING IDLE CASH IN AN S&P 500 ETF · real fees ($2 + 0.05 % per ETF order, re-balance band 5 %) · 70 stocks · 3 slots · live stop")
    hdr = f"{'account':>10} {'no parking':>12} {'parking, no fees':>18} {'parking, real fees':>20} {'gain/yr':>9} {'ETF orders/yr':>14} {'fees/yr':>9} {'maxDD':>7}"
    print(hdr); print("─" * len(hdr))
    live_stop = ("atr", 3.0)
    for cap in (3000, 10000, 25000, 50000, 100000, 250000):
        eq0, _, _ = sim(u70, T, dates, spy, capital=cap, stop=live_stop)
        eqf, _, _ = sim(u70, T, dates, spy, capital=cap, stop=live_stop, park=True)
        eqr, _, n = sim(u70, T, dates, spy, capital=cap, stop=live_stop, park=True, etf_fixed=2.0, etf_pct=0.0005, band=0.05)
        c0, _, yrs = stat(eq0, cap); cf, _, _ = stat(eqf, cap); cr, ddr, _ = stat(eqr, cap)
        print(f"{'$' + format(cap, ','):>10} {c0 * 100:+11.1f}% {cf * 100:+17.1f}% {cr * 100:+19.1f}% {(cr - c0) * 100:+8.1f}% {n / yrs:14.0f} {'$' + format(n / yrs * 2, ',.0f'):>9} {ddr * 100:6.1f}%", flush=True)
    print("\nfees/yr = fixed part only. gain/yr = extra yearly return of parking with real fees over no parking.")
    print("Not in this model: ETF orders settle two days later (cash account) and the ETF trades in London, not New York.")


if __name__ == "__main__":
    main()
