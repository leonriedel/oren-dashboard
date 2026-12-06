"""
WALDEMAR · DIP LAB — "Bitcoin is so low — why not buy the low?"  Buying deep falls as a RULE, tested since 2017.

  docker compose run --rm waldemar python waldemar_dip_lab.py

BTC + ETH 50/50, real coins on Bitvavo (0.25 % fee per side), daily closes, decision at the close.
"x % below the high" = below the highest close of the last 365 days.

  A · reference: Waldemar today (hold while above the 50-day average) and buy & hold
  B · buy the fall, sell after a recovery (+50 % from the entry, or back near the old high)
  C · buy the fall with an emergency exit (−25 % from the entry, then 30 days pause)
  D · buy when "oversold" (RSI14 < 30), sell when normal again
  E · hybrid: Waldemar's rule PLUS a position whenever the coin is x % below its high

✓ = profitable in both halves and with 2× costs.  under water = longest time below an earlier account high.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

import waldemar_crypto_lab as C
import waldemar_plus_lab as P

FEE = P.TAKER


def dip_pos(c: pd.Series, x: float, exit_mode: str, stop: float | None = None) -> pd.Series:
    hi = c.rolling(365, min_periods=30).max().values
    v = c.values
    out, p, e, pause = np.zeros(len(v)), 0, 0.0, 0
    for i in range(len(v)):
        if np.isnan(hi[i]):
            continue
        dd = v[i] / hi[i] - 1
        if p == 0:
            pause -= 1
            if pause <= 0 and dd <= -x:
                p, e = 1, v[i]
        else:
            if stop and v[i] <= e * (1 - stop):
                p, pause = 0, 30
            elif exit_mode == "gain50" and v[i] >= e * 1.5:
                p = 0 if dd > -x else 1          # still deep below the high → the rule would buy again at once
                e = v[i]
            elif exit_mode == "high" and dd >= -0.10:
                p = 0
        out[i] = p
    return pd.Series(out, index=c.index)


def rsi_pos(c: pd.Series, lo: float = 30, hi: float = 55) -> pd.Series:
    r = C.W.rsi(c, 14).values
    out, p = np.zeros(len(r)), 0
    for i in range(len(r)):
        if p == 0 and r[i] < lo:
            p = 1
        elif p == 1 and r[i] > hi:
            p = 0
        out[i] = p
    return pd.Series(out, index=c.index)


def hybrid_pos(c: pd.Series, x: float) -> pd.Series:
    deep = (c / c.rolling(365, min_periods=30).max() - 1) <= -x
    return np.maximum(P.ma_pos(c, 50), deep.astype(float))


def under_water(eq: pd.Series) -> int:
    peak, start, worst = -1.0, eq.index[0], 0
    for d, v in eq.items():
        if v >= peak:
            peak, start = v, d
        else:
            worst = max(worst, (d - start).days)
    return worst


def main():
    daily = C.load()
    closes = {k: daily[f"{k}-USD"]["close"] for k in ("BTC", "ETH") if f"{k}-USD" in daily}
    hdr = P.HDR + f" {'under water':>13}"
    print(f"\nWALDEMAR · DIP LAB · BTC + ETH 50/50 · real coins · since {min(s.index[0] for s in closes.values()).date()}")
    now = {k: (s.iloc[-1] / s.rolling(365, min_periods=30).max().iloc[-1] - 1, s.iloc[-1] / s.rolling(50).mean().iloc[-1] - 1) for k, s in closes.items()}
    print("today: " + " · ".join(f"{k} {a * 100:+.0f}% vs 365-day high, {b * 100:+.0f}% vs 50-day average" for k, (a, b) in now.items()))
    res = []

    def go(name, fn):
        pos = {k: fn(s) for k, s in closes.items()}
        eq = P.team([P.run(closes[k], pos[k], FEE) for k in closes])
        eq2 = P.team([P.run(closes[k], pos[k], FEE, mult=2.0) for k in closes])
        line = P.stats(eq, eq2, list(pos.values()), 365)
        print(f"{name:52} {line} {under_water(eq):9d} days", flush=True)
        yrs = len(eq) / 365
        res.append((name, eq, eq.iloc[-1] ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1, (eq / eq.cummax() - 1).min(), line.rstrip().endswith("✓")))

    def section(t):
        print(f"\n{t}"); print(hdr); print("─" * len(hdr))

    section("A · REFERENCE")
    go("Waldemar today (above 50-day average)", lambda s: P.ma_pos(s, 50))
    go("buy & hold BTC+ETH", lambda s: pd.Series(1.0, index=s.index))

    section("B · BUY THE FALL, SELL AFTER A RECOVERY")
    for x in (0.30, 0.40, 0.50, 0.60, 0.70):
        go(f"buy {x * 100:.0f}% below high · sell at +50 %", lambda s, x=x: dip_pos(s, x, "gain50"))
    for x in (0.30, 0.50, 0.70):
        go(f"buy {x * 100:.0f}% below high · sell near old high", lambda s, x=x: dip_pos(s, x, "high"))

    section("C · BUY THE FALL WITH AN EMERGENCY EXIT (−25 %, 30 days pause)")
    for x in (0.30, 0.50, 0.70):
        go(f"buy {x * 100:.0f}% below high · +50 % or stop −25 %", lambda s, x=x: dip_pos(s, x, "gain50", stop=0.25))

    section("D · BUY WHEN OVERSOLD")
    go("RSI14 < 30 · sell when RSI14 > 55", rsi_pos)
    go("RSI14 < 25 · sell when RSI14 > 60", lambda s: rsi_pos(s, 25, 60))

    section("E · HYBRID: Waldemar's rule + always in when far below the high")
    for x in (0.50, 0.60, 0.70):
        go(f"above 50-day average OR {x * 100:.0f}% below high", lambda s, x=x: hybrid_pos(s, x))

    w = res[0]
    dips = [r for r in res[2:]]
    best = max(dips, key=lambda r: r[2])
    print(f"\nWaldemar today: {w[2] * 100:+.1f}% a year, max drawdown {w[3] * 100:.1f}%")
    print(f"best dip rule : {best[0]} → {best[2] * 100:+.1f}% a year, max drawdown {best[3] * 100:.1f}%")
    better = [r for r in dips if r[4] and r[2] > w[2]]
    print("dip rules that passed AND beat Waldemar: " + (", ".join(r[0] for r in better) if better else "none"))
    print("\nYEAR BY YEAR")
    idx = lambda e: e.set_axis(pd.to_datetime(e.index))
    C.yearly({"buy & hold": idx(res[1][1]), "Waldemar": idx(w[1]), "best dip rule": idx(best[1])})


if __name__ == "__main__":
    main()
