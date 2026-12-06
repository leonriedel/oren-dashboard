"""
MONTH LAB — what does a normal MONTH (and week) look like for Edgar, Waldemar and a mix of both?

  docker compose run --rm --no-deps edgar python edgar_month_lab.py

Edgar   = exactly what runs live: 70 stocks · 3 slots · band 1.75σ · second rule RSI2 < 5 · stop −25 %   (since 2011)
Waldemar = BTC + ETH, hold while above the 50-day average, Bitvavo maker fee                               (since 2017)
Mix     = both, re-balanced once a month                                                                     (since 2017)
Backtests are an upper estimate — live months will on average be a bit weaker.
"""
from __future__ import annotations
import sys

import numpy as np
import pandas as pd

sys.argv = sys.argv[:1]
import edgar_combo_lab as K
import waldemar_crypto_lab as C
import waldemar_plus_lab as P

MN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def monthly(eq: pd.Series) -> pd.Series:
    m = eq.groupby([eq.index.year, eq.index.month]).last()
    r = m.pct_change()
    r.iloc[0] = m.iloc[0] / eq.iloc[0] - 1
    return r


def streak(mask) -> int:
    best = cur = 0
    for x in mask:
        cur = cur + 1 if x else 0
        best = max(best, cur)
    return best


def under_water(r: pd.Series) -> int:
    eq = (1 + r).cumprod().values
    peak, since, worst = 0.0, 0, 0
    for v in eq:
        if v >= peak:
            peak, since = v, 0
        else:
            since += 1; worst = max(worst, since)
    return worst


def summary(name: str, r: pd.Series) -> None:
    yr = (1 + r).prod() ** (12 / len(r)) - 1
    q = r.quantile([0.1, 0.9])
    print(f"{name:34} {yr * 100:+7.1f}% {r.mean() * 100:+7.2f}% {r.median() * 100:+7.2f}% {(r > 0).mean() * 100:6.0f}% {r.max() * 100:+7.1f}% {r.min() * 100:+7.1f}% "
          f"{q.iloc[0] * 100:+6.1f}% … {q.iloc[1] * 100:+5.1f}% {streak(r < 0):6d} {under_water(r):8d}", flush=True)


def grid(title: str, r: pd.Series) -> None:
    print(f"\n{title}   (each cell = one month, last column = the year)")
    print(f"{'':6}" + "".join(f"{m:>7}" for m in MN) + f"{'YEAR':>9}")
    for y in sorted({i[0] for i in r.index}):
        cells, tot = [], 1.0
        for m in range(1, 13):
            if (y, m) in r.index:
                v = r[(y, m)]; tot *= 1 + v
                cells.append(f"{v * 100:+6.1f}%")
            else:
                cells.append(f"{'':>7}")
        print(f"{y:<6}" + "".join(cells) + f"{(tot - 1) * 100:+8.1f}%")


def main():
    raw = K.load()
    spy = raw["SPY"]
    ma200 = spy["close"].rolling(200).mean()
    dates = [d for d in spy.index if not pd.isna(ma200.loc[d])]
    spy_ret = spy["close"].pct_change().fillna(0)
    Pp = {s: K.prep(df) for s, df in raw.items() if s in K.U70}
    eq_e, tr, expo = K.sim(Pp, dates, spy_ret, main=K.candidates(Pp, "bb", "bb_rank"), second=K.candidates(Pp, "rsi5", "rsi_rank"), slots=3, stop_pct=0.25)
    e_m = monthly(eq_e)
    spy_m = monthly(spy.loc[dates, "close"])

    daily = C.load()
    closes = {k: daily[f"{k}-USD"]["close"] for k in ("BTC", "ETH") if f"{k}-USD" in daily}
    eq_w = P.team([P.run(s, P.ma_pos(s, 50), P.MAKER) for s in closes.values()])
    eq_w.index = pd.to_datetime(eq_w.index)
    w_m = monthly(eq_w.iloc[200:])
    common = [i for i in e_m.index if i in w_m.index]
    e_c, w_c = e_m.loc[common], w_m.loc[common]

    hdr = f"{'':34} {'per year':>8} {'avg mo':>8} {'median':>8} {'months+':>7} {'best':>8} {'worst':>8} {'8 of 10 months':>16} {'losing':>6} {'under':>8}"
    sub = f"{'':34} {'':>8} {'':>8} {'':>8} {'':>7} {'':>8} {'':>8} {'between':>16} {'streak':>6} {'water':>8}"
    print(f"\nMONTH LAB · Edgar {len(e_m)} months since {dates[0].date()} · {len(tr) / len(e_m):.1f} trades a month · on average {expo * 100:.0f}% invested")
    print("\n1 · THE WHOLE PERIOD SINCE 2011"); print(hdr); print(sub); print("─" * len(hdr))
    summary("Edgar (as live)", e_m)
    summary("S&P 500 buy & hold", spy_m.loc[e_m.index])

    print(f"\n2 · SINCE {common[0][0]}-{common[0][1]:02d} (crypto data) · mix re-balanced monthly"); print(hdr); print(sub); print("─" * len(hdr))
    summary("Edgar (as live)", e_c)
    summary("Waldemar (BTC+ETH trend)", w_c)
    for we in (0.9, 0.8, 0.7, 0.5):
        summary(f"Mix {we * 100:.0f}% Edgar / {(1 - we) * 100:.0f}% Waldemar", we * e_c + (1 - we) * w_c)

    wk = eq_e.resample("W-FRI").last().dropna().pct_change().dropna()
    print(f"\n3 · EDGAR BY THE WEEK: {(wk > 0).mean() * 100:.0f}% of weeks up, {(wk == 0).mean() * 100:.0f}% flat (no position) · average {wk.mean() * 100:+.2f}% · "
          f"8 of 10 weeks between {wk.quantile(0.1) * 100:+.1f}% and {wk.quantile(0.9) * 100:+.1f}% · best {wk.max() * 100:+.1f}% · worst {wk.min() * 100:+.1f}%")
    for cap in (3000, 10000, 50000, 250000):
        print(f"     ${cap:>7,}: average month ${cap * e_m.mean():>8,.0f} · typical range ${cap * e_m.quantile(0.1):>+9,.0f} … ${cap * e_m.quantile(0.9):>+8,.0f} · worst month ${cap * e_m.min():>+9,.0f}")

    grid("4 · EDGAR MONTH BY MONTH", e_m)
    grid("5 · MIX 80 % EDGAR / 20 % WALDEMAR MONTH BY MONTH", 0.8 * e_c + 0.2 * w_c)
    print("\nlosing streak = most losing months in a row · under water = most months in a row below an earlier high.")


if __name__ == "__main__":
    main()
