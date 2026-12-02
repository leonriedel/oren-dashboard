"""
EDGAR · MAX LAB — can Edgar earn more than ~16 % a year?  Sell earlier at fixed values?  Use the idle money?  Borrow?

  docker compose run --rm --no-deps edgar python edgar_max_lab.py          # $10,000
  docker compose run --rm --no-deps edgar python edgar_max_lab.py 3000

Same 14-year Yahoo data and costs as the other labs. Base = Edgar TURBO (70 stocks, 3 slots, band 1.75σ).
New in this simulator (the earlier labs could not do it):
  · the live disaster stop (signal close − 3×ATR), filled the moment the price touches it
  · profit targets that sell DURING the day when a value is reached (resting limit order at IBKR)
  · idle cash parked in an S&P 500 ETF
  · leverage (margin account): bigger positions, 6 % yearly interest on the borrowed money

  A · reference          B · sell at a fixed value (profit targets)     C · put the idle money to work
  D · leverage           E · several positions at once, each full size  F · combinations

✓ = profitable in both halves, still profitable with 2× costs, profit factor > 1.2.
hold = average days in a trade · expo = average share of the capital that is invested (above 100 % = borrowed).
If a stop and a target are both touched on the same day the stop is assumed first (conservative).
"""
from __future__ import annotations
import sys

import numpy as np
import pandas as pd

import waldemar_short_lab as W
import waldemar_decade_lab as D

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 10000.0
COMM = D.EDGAR_COMM          # 0.15 % per round trip
ETF_COST = 0.0002
MARGIN_RATE = 0.06           # yearly interest on borrowed money


def prep(df: pd.DataFrame) -> pd.DataFrame:
    d = W.prep(df)
    sd = df["close"].rolling(20).std(ddof=0)
    d["bb_lo175"] = d["ma20"] - 1.75 * sd
    d["ma20_prev"] = d["ma20"].shift(1)       # a resting order can only use yesterday's value
    return d


def spec(band: str = "bb_lo175") -> dict:
    return dict(entry=lambda d: (d["close"] > d["ma200"]) & (d["close"] < d[band]),
                rank=lambda d: (d["close"] - d[band]) / d["close"],
                exit=lambda r, e, n: r["close"] > r["ma10"] or n >= 12)


def sim(data: dict, sp: dict, dates: list, spy: pd.DataFrame, slots: int = 3, per: float | None = None, park: bool = False,
        target: tuple | None = None, stop_atr: float | None = 3.0, mult: float = 1.0):
    """per = share of the equity per position (default 1/slots). slots × per > 1 means borrowed money (margin)."""
    per = per if per is not None else 1.0 / slots
    sig = {s: sp["entry"](d).fillna(False) for s, d in data.items()}
    rnk = {s: sp["rank"](d) for s, d in data.items()}
    closes = {s: d["close"] for s, d in data.items()}
    spy_ret = spy["close"].pct_change().fillna(0)
    realized = park_pnl = interest = idle_prev = 0.0
    pos, trades, curve, expo = {}, [], [], []
    equity = CAPITAL

    def last_close(s, day):
        c = closes[s]
        return c.iloc[c.index.searchsorted(day, side="right") - 1]

    def close_out(s, px, day, why):
        nonlocal realized
        p = pos.pop(s)
        ret = (px - p["entry"]) / p["entry"] - COMM * mult
        realized += p["notional"] * ret
        trades.append({"sym": s, "ret": ret, "days": p["n"] + 1, "why": why})

    for i, day in enumerate(dates[:-1]):
        nxt = dates[i + 1]
        if park:
            park_pnl += idle_prev * spy_ret.get(day, 0.0)
        basis = sum(p["notional"] for p in pos.values())
        interest += max(basis - max(equity, 0), 0) * MARGIN_RATE / 252
        # 1) during the day: stop and profit target (resting orders at the broker)
        for s in list(pos):
            d, p = data[s], pos[s]
            if day not in d.index:
                continue
            r = d.loc[day]
            if p["stop"] is not None and r["low"] <= p["stop"]:
                close_out(s, min(r["open"], p["stop"]), day, "stop"); continue
            if target:
                lvl = (r["ma20_prev"] if target[0] == "ma20" else p["entry"] * (1 + target[1]) if target[0] == "pct" else p["entry"] + target[1] * p["atr"])
                if not pd.isna(lvl) and lvl > p["entry"] * 1.002 and r["high"] >= lvl:
                    close_out(s, max(r["open"], lvl), day, "target"); continue
        # 2) at the close: the normal rule → sell at tomorrow's open
        for s in list(pos):
            d, p = data[s], pos[s]
            if day in d.index:
                p["n"] += 1
                if sp["exit"](d.loc[day], p["entry"], p["n"]) and nxt in d.index:
                    close_out(s, d.loc[nxt, "open"], nxt, "rule")
        invested = sum(p["notional"] * last_close(s, day) / p["entry"] for s, p in pos.items())
        basis = sum(p["notional"] for p in pos.values())
        equity = CAPITAL + realized + park_pnl - interest + (invested - basis)
        curve.append(equity)
        expo.append(basis / equity if equity > 0 else 0)
        # 3) new entries at tomorrow's open
        free = slots - len(pos)
        if free > 0 and equity > 0:
            cands = [(rnk[s].get(day, np.inf), s) for s in data if s not in pos and bool(sig[s].get(day, False)) and nxt in data[s].index]
            for _, s in sorted(cands)[:free]:
                r = data[s].loc[day]
                pos[s] = {"entry": data[s].loc[nxt, "open"], "notional": equity * per, "n": 0,
                          "atr": r["atr"], "stop": (r["close"] - stop_atr * r["atr"]) if stop_atr else None}
        new_basis = sum(p["notional"] for p in pos.values())
        idle_now = max(equity - new_basis, 0) if park else 0.0
        if park:
            park_pnl -= abs(idle_now - idle_prev) * ETF_COST * mult
        idle_prev = idle_now
    return pd.Series(curve, index=dates[:len(curve)]), trades, float(np.mean(expo)) if expo else 0.0


HDR = (f"{'variant':48} {'trd/mo':>6} {'CAGR':>7} {'maxDD':>7} {'1st½':>8} {'2nd½':>8} {'2×cost':>8} {'win':>5} {'avg':>7} {'PF':>5} {'hold':>5} {'expo':>5}")


def run(name, data, sp, dates, spy, res, **kw):
    eq, tr, ex = sim(data, sp, dates, spy, **kw)
    eq2, _, _ = sim(data, sp, dates, spy, mult=2.0, **kw)
    r = [t["ret"] for t in tr]
    w, l = sum(x for x in r if x > 0), -sum(x for x in r if x < 0)
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / CAPITAL) ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1
    dd = (eq / eq.cummax() - 1).min()
    half = len(eq) // 2
    h1, h2 = eq.iloc[half - 1] / eq.iloc[0] - 1, eq.iloc[-1] / eq.iloc[half] - 1
    c2 = eq2.iloc[-1] / CAPITAL - 1
    pf = w / l if l else 0
    ok = h1 > 0 and h2 > 0 and c2 > 0 and pf > 1.2
    pm = len(r) / (yrs * 12)
    hold = np.mean([t["days"] for t in tr]) if tr else 0
    print(f"{name:48} {pm:6.1f} {cagr * 100:+6.1f}% {dd * 100:6.1f}% {h1 * 100:+7.0f}% {h2 * 100:+7.0f}% {c2 * 100:+7.0f}% "
          f"{(np.mean([x > 0 for x in r]) * 100 if r else 0):4.0f}% {(np.mean(r) * 100 if r else 0):+6.2f}% {pf:5.2f} {hold:5.1f} {ex * 100:4.0f}%  {'✓' if ok else ' '}", flush=True)
    res.append(dict(name=name, cagr=cagr, dd=dd, pm=pm, pf=pf, ok=ok, eq=eq, hold=hold))


def section(title):
    print(f"\n{title}"); print(HDR); print("─" * len(HDR))


def main():
    c = D.load()
    data = {s: prep(df) for s, df in c["data"].items()}
    spy = data["SPY"]
    dates = [d for d in spy.index if not pd.isna(spy.loc[d, "ma200"])]
    u30 = {s: d for s, d in data.items() if s in W.STOCKS}
    u70 = {s: d for s, d in data.items() if s in D.STOCKS}
    spy_eq = spy.loc[dates, "close"] / spy.loc[dates[0], "close"] * CAPITAL
    yrs = (dates[-1] - dates[0]).days / 365.25
    print(f"\nEDGAR · MAX LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]} · ${CAPITAL:,.0f}")
    print(f"S&P 500 buy & hold: CAGR {((spy_eq.iloc[-1] / CAPITAL) ** (1 / yrs) - 1) * 100:+.1f}%  ·  maxDD {(spy_eq / spy_eq.cummax() - 1).min() * 100:.1f}%")
    T = spec()                       # turbo entry (1.75σ)
    res: list = []
    go = lambda name, u=u70, sp=T, **kw: run(name, u, sp, dates, spy, res, **kw)

    section("A · REFERENCE")
    go("old Edgar · 30 stocks · band 2σ · no stop", u30, spec("bb_lo"), stop_atr=None)
    go("TURBO · 70 stocks · 1.75σ · no stop", stop_atr=None)
    go("TURBO + live stop (3×ATR)  ← runs today")
    base = res[-1]

    section("B · SELL AT A FIXED VALUE during the day (turbo + stop)")
    go("target: 20-day average (middle band)", target=("ma20",))
    go("target: +3 %", target=("pct", 0.03))
    go("target: +5 %", target=("pct", 0.05))
    go("target: +8 %", target=("pct", 0.08))
    go("target: +2 × daily range (ATR)", target=("atr", 2.0))
    go("target: +3 × daily range (ATR)", target=("atr", 3.0))
    go("tighter stop 2×ATR, no target", stop_atr=2.0)

    section("C · PUT THE IDLE MONEY TO WORK")
    go("idle cash in S&P 500 ETF", park=True)

    section("D · LEVERAGE (margin account, 6 % interest on borrowed money)")
    go("3 slots · 50 % each (1.5× when full)", per=0.5)
    go("3 slots · 67 % each (2× when full)", per=2 / 3)

    section("E · SEVERAL POSITIONS AT ONCE, each full size")
    go("5 slots · 33 % each (up to 1.67×)", slots=5, per=1 / 3)
    go("6 slots · 33 % each (up to 2×)", slots=6, per=1 / 3)
    go("5 slots · 20 % each (no borrowing, for reference)", slots=5)

    section("F · COMBINATIONS")
    best_t = max((r for r in res if r["name"].startswith("target")), key=lambda r: r["cagr"])
    tk = {"target: 20-day average (middle band)": ("ma20",), "target: +3 %": ("pct", 0.03), "target: +5 %": ("pct", 0.05), "target: +8 %": ("pct", 0.08),
          "target: +2 × daily range (ATR)": ("atr", 2.0), "target: +3 × daily range (ATR)": ("atr", 3.0)}[best_t["name"]]
    short = best_t["name"].replace("target: ", "")
    go(f"best target ({short}) + idle cash in ETF", target=tk, park=True)
    go(f"best target ({short}) + 1.5× leverage", target=tk, per=0.5)
    go("5 slots · 33 % each + idle cash in ETF", slots=5, per=1 / 3, park=True)
    go("1.5× leverage + idle cash in ETF", per=0.5, park=True)

    passed = [r for r in res if r["ok"]]
    print(f"\nRANKING · passed (✓), by yearly return   [runs today: CAGR {base['cagr'] * 100:+.1f}%, maxDD {base['dd'] * 100:.1f}%, {base['pm']:.1f} trades/month, hold {base['hold']:.1f} days]")
    for r in sorted(passed, key=lambda r: -r["cagr"])[:8]:
        print(f"  {r['name']:48} CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%  {r['pm']:5.1f} trades/month")
    print("\nBEST RETURN PER DRAWDOWN · passed (✓)")
    for r in sorted(passed, key=lambda r: -(r["cagr"] / max(-r["dd"], 0.01)))[:5]:
        print(f"  {r['name']:48} CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%  ratio {r['cagr'] / max(-r['dd'], 0.01):.2f}")
    best = max(passed, key=lambda r: r["cagr"]) if passed else base
    print("\nYEAR BY YEAR")
    D.yearly({"S&P 500": spy_eq, "Runs today": base["eq"], "Best": best["eq"]})
    print(f"\nbest = {best['name']}")
    print("Notes: leverage needs an IBKR margin account (not possible in the cash account) and multiplies losses the same way as gains. "
          "The S&P ETF stands for a UCITS fund an EU client may buy (e.g. CSPX/VUAA). A backtest is an upper estimate — live results are usually lower.")


if __name__ == "__main__":
    main()
