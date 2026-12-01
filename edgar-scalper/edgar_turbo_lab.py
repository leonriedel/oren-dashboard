"""
EDGAR · TURBO LAB — how much more action can Edgar take before the edge disappears?

  docker compose run --rm --no-deps edgar python edgar_turbo_lab.py          # $10,000
  docker compose run --rm --no-deps edgar python edgar_turbo_lab.py 3000

Same 14-year Yahoo data as the decade labs (2011 → today, ~70 stocks incl. losers + 4 index ETFs), same costs
(0.15 % per round trip), signal at the close → trade at the next open. Each position gets capital / slots.

  A · same rule, more names and more slots            (more trades, same edge?)
  B · looser entry (band 1.75σ / 1.5σ, RSI2 dips)      (more signals, weaker ones)
  C · faster exit (MA5 / 7 days)                       (capital turns over faster)
  D · more risk per trade (2–3 big positions)          (bigger swings)
  E · combinations of what worked above

✓ = profitable in both halves, still profitable with 2× costs, profit factor > 1.2.
trd/mo = trades per month · expo = average share of the capital that is invested.
"""
from __future__ import annotations
import sys

import numpy as np
import pandas as pd

import waldemar_short_lab as W
import waldemar_decade_lab as D
import edgar_decade_lab as E

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 10000.0


def prep(df: pd.DataFrame) -> pd.DataFrame:
    d = W.prep(df)
    sd = df["close"].rolling(20).std(ddof=0)
    d["bb_lo175"], d["bb_lo150"] = d["ma20"] - 1.75 * sd, d["ma20"] - 1.5 * sd
    return d


def spec(band: str = "bb_lo", exit_ma: str = "ma10", max_hold: int = 12, extra=None) -> dict:
    def entry(d):
        e = (d["close"] > d["ma200"]) & (d["close"] < d[band])
        return e | extra(d) if extra else e
    return dict(entry=entry, rank=lambda d: (d["close"] - d[band]) / d["close"],
                exit=lambda r, e, n: r["close"] > r[exit_ma] or n >= max_hold)


LIVE = spec()
RSI2 = dict(entry=lambda d: (d["close"] > d["ma200"]) & (d["rsi2"] < 10), rank=lambda d: d["rsi2"],
            exit=lambda r, e, n: r["close"] > r["ma5"] or n >= 10)

HDR = (f"{'variant':46} {'trd/mo':>6} {'CAGR':>7} {'maxDD':>7} {'1st½':>8} {'2nd½':>8} {'2×cost':>8} {'win':>5} {'avg':>7} {'PF':>5} {'expo':>5}")


def run(name: str, universe: dict, sp: dict, dates: list, spy: pd.DataFrame, slots: int, results: list) -> None:
    eq, tr, ex = E.sim_long(universe, sp, CAPITAL, dates, spy, slots=slots)
    eq2, _, _ = E.sim_long(universe, sp, CAPITAL, dates, spy, slots=slots, mult=2.0)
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
    per_month = len(r) / (yrs * 12)
    print(f"{name:46} {per_month:6.1f} {cagr * 100:+6.1f}% {dd * 100:6.1f}% {h1 * 100:+7.0f}% {h2 * 100:+7.0f}% {c2 * 100:+7.0f}% "
          f"{(np.mean([x > 0 for x in r]) * 100 if r else 0):4.0f}% {(np.mean(r) * 100 if r else 0):+6.2f}% {pf:5.2f} {ex * 100:4.0f}%  {'✓' if ok else ' '}", flush=True)
    results.append(dict(name=name, cagr=cagr, dd=dd, per_month=per_month, pf=pf, ok=ok, eq=eq))


def section(title: str) -> None:
    print(f"\n{title}"); print(HDR); print("─" * len(HDR))


def main():
    c = D.load()
    data = {s: prep(df) for s, df in c["data"].items()}
    spy = data["SPY"]
    dates = [d for d in spy.index if not pd.isna(spy.loc[d, "ma200"])]
    u30 = {s: d for s, d in data.items() if s in W.STOCKS}
    u70 = {s: d for s, d in data.items() if s in D.STOCKS}
    uall = {s: d for s, d in data.items() if s in D.STOCKS or s in D.INDEXES}
    spy_eq = spy.loc[dates, "close"] / spy.loc[dates[0], "close"] * CAPITAL
    yrs = (dates[-1] - dates[0]).days / 365.25
    print(f"\nEDGAR · TURBO LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]} · ${CAPITAL:,.0f}")
    print(f"S&P 500 buy & hold: CAGR {((spy_eq.iloc[-1] / CAPITAL) ** (1 / yrs) - 1) * 100:+.1f}%  ·  maxDD {(spy_eq / spy_eq.cummax() - 1).min() * 100:.1f}%")
    res: list = []
    go = lambda name, u, sp, slots: run(name, u, sp, dates, spy, slots, res)

    section("A · SAME RULE · more names, more slots")
    go("LIVE TODAY · 30 stocks · 3 slots", u30, LIVE, 3)
    go("30 stocks · 5 slots", u30, LIVE, 5)
    go("70 stocks · 3 slots", u70, LIVE, 3)
    go("70 stocks · 5 slots", u70, LIVE, 5)
    go("70 stocks + indexes · 5 slots", uall, LIVE, 5)
    go("70 stocks + indexes · 8 slots", uall, LIVE, 8)
    go("70 stocks + indexes · 10 slots", uall, LIVE, 10)

    section("B · LOOSER ENTRY · 70 stocks + indexes · 5 slots")
    go("band 1.75σ", uall, spec("bb_lo175"), 5)
    go("band 1.5σ", uall, spec("bb_lo150"), 5)
    go("RSI2 < 10 in uptrend (exit MA5 / 10 days)", uall, RSI2, 5)
    go("band 2σ OR RSI2 < 5", uall, spec(extra=lambda d: (d["close"] > d["ma200"]) & (d["rsi2"] < 5)), 5)

    section("C · FASTER EXIT · 70 stocks + indexes · 5 slots")
    go("exit close > MA5 or 7 days", uall, spec(exit_ma="ma5", max_hold=7), 5)
    go("exit close > MA10 or 7 days", uall, spec(max_hold=7), 5)
    go("exit close > MA20 or 20 days (slower)", uall, spec(exit_ma="ma20", max_hold=20), 5)

    section("D · MORE RISK PER TRADE · fewer, bigger positions")
    go("30 stocks · 2 slots (50 % each)", u30, LIVE, 2)
    go("70 stocks + indexes · 2 slots (50 % each)", uall, LIVE, 2)
    go("70 stocks + indexes · 3 slots (33 % each)", uall, LIVE, 3)

    section("E · COMBINATIONS")
    go("70+idx · 8 slots · band 1.75σ", uall, spec("bb_lo175"), 8)
    go("70+idx · 8 slots · band 1.5σ", uall, spec("bb_lo150"), 8)
    go("70+idx · 8 slots · band 1.75σ · exit MA5/7d", uall, spec("bb_lo175", "ma5", 7), 8)
    go("70+idx · 5 slots · band 1.75σ · exit MA5/7d", uall, spec("bb_lo175", "ma5", 7), 5)
    go("70+idx · 3 slots · band 1.75σ (action + risk)", uall, spec("bb_lo175"), 3)

    live = res[0]
    passed = [r for r in res if r["ok"]]
    print(f"\nRANKING · variants that passed (✓), by yearly return   [live today: {live['per_month']:.1f} trades/month, CAGR {live['cagr'] * 100:+.1f}%, maxDD {live['dd'] * 100:.1f}%]")
    for r in sorted(passed, key=lambda r: -r["cagr"])[:8]:
        print(f"  {r['name']:46} CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%  {r['per_month']:5.1f} trades/month  PF {r['pf']:.2f}")
    print("\nMOST ACTION · variants that passed (✓), by trades per month")
    for r in sorted(passed, key=lambda r: -r["per_month"])[:5]:
        print(f"  {r['name']:46} {r['per_month']:5.1f} trades/month  CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%")

    best = max(passed, key=lambda r: r["cagr"]) if passed else live
    print("\nYEAR BY YEAR")
    D.yearly({"S&P 500": spy_eq, "Live today": live["eq"], "Best turbo": best["eq"]})
    print(f"\nbest turbo = {best['name']}")
    print("Note: the simulation has no stop-loss and no 3 % entry-gap limit (the live bot has both), and the stock list was chosen today — "
          "it includes losers (INTC, BA, PFE, PYPL …) but real results will be somewhat lower than a backtest.")


if __name__ == "__main__":
    main()
