"""
EDGAR · DAYTRADE LAB — can a long-only day-trading bot make money after costs? (5-minute bars, last ~2 years)

  docker compose run --rm --no-deps edgar python edgar_daytrade_lab.py            # $2,700 account
  docker compose run --rm --no-deps edgar python edgar_daytrade_lab.py 2700

Data: Polygon 5-minute bars (the key Edgar already has; free plan = ~2 years, 5 calls/min → first run takes ~5 minutes,
then it is cached for the day). Regular session only (9:30–16:00 New York).

Strategy: OPENING RANGE BREAKOUT, long only (a cash account cannot sell short)
  · opening range = high/low of the first 5 / 15 / 30 minutes
  · "stocks in play": of all stocks that break above their range, take the ones with the highest volume in the
    opening range compared with their own recent days (max 1 / 2 / 3 trades a day)
  · buy at the open of the bar after the first 5-min close above the range high
  · stop = range low · target = 1R / 2R / none (R = entry − stop) · everything is sold at 15:55 — never held overnight
  · cash account: the whole account can be used once a day (sale proceeds settle the next trading day)
Costs: 0.15 % per round trip (commission + slippage), plus a test with 2× costs.
✓ = profitable in both halves, still profitable with 2× costs, profit factor > 1.2.
"""
from __future__ import annotations
import os
import pickle
import sys
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests

import swing_config as cfg
import waldemar_short_lab as W

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 2700.0
COST = 0.0015
CACHE = os.path.join(W.STATE_DIR, "edgar_daytrade_cache.pkl")
STOCKS = ["NVDA", "TSLA", "AMD", "META", "AMZN", "AAPL", "MSFT", "GOOGL", "NFLX", "AVGO",
          "PLTR", "COIN", "MSTR", "SMCI", "MU", "UBER", "SHOP", "CRWD", "ARM", "HOOD"]
_last = 0.0


def fetch(symbol: str) -> pd.DataFrame:
    global _last
    end = date.today()
    start = end - timedelta(days=730)
    url = f"https://api.polygon.io/v2/aggs/ticker/{symbol}/range/5/minute/{start}/{end}"
    rows, params = [], {"adjusted": "true", "sort": "asc", "limit": 50000, "apiKey": cfg.POLYGON_KEY}
    while url:
        wait = 13 - (time.time() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.time()
        r = requests.get(url, params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(61); continue
        r.raise_for_status()
        j = r.json()
        rows += j.get("results") or []
        url = j.get("next_url")
        params = {"apiKey": cfg.POLYGON_KEY}
    if not rows:
        raise RuntimeError("no bars")
    df = pd.DataFrame(rows).rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
    df.index = pd.to_datetime(df["t"], unit="ms", utc=True).dt.tz_convert("America/New_York")
    df = df[["open", "high", "low", "close", "volume"]]
    t = df.index.time
    return df[(t >= pd.Timestamp("09:30").time()) & (t < pd.Timestamp("16:00").time())]


def load() -> dict:
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as f:
            c = pickle.load(f)
        if c.get("day") == date.today().isoformat():
            return c["data"]
    if not cfg.POLYGON_KEY:
        sys.exit("POLYGON_API_KEY missing in .env")
    print(f"downloading 5-minute bars for {len(STOCKS)} stocks from Polygon (about 5 minutes on the free plan) …", flush=True)
    data = {}
    for s in STOCKS:
        try:
            data[s] = fetch(s)
            print(f"  {s}: {len(data[s]):,} bars since {data[s].index[0].date()}", flush=True)
        except Exception as e:
            print(f"  {s}: failed ({e})", flush=True)
    with open(CACHE, "wb") as f:
        pickle.dump({"day": date.today().isoformat(), "data": data}, f)
    return data


def day_setups(data: dict, or_min: int) -> dict:
    """day → list of candidate trades (one per stock that broke out), each with its in-play score and the bars after entry"""
    nbar = or_min // 5
    out: dict = {}
    for s, df in data.items():
        days = df.groupby(df.index.date)
        orvol = []                                 # opening-range volume per day, for "relative volume"
        for d, g in days:
            if len(g) < 70:                        # half days / gaps in the data
                orvol.append(np.nan); continue
            orvol.append(g["volume"].iloc[:nbar].sum())
        rel = pd.Series(orvol, index=list(days.groups.keys()))
        base = rel.rolling(14, min_periods=5).mean().shift(1)
        for (d, g) in days:
            if len(g) < 70 or pd.isna(base.get(d)) or not base[d]:
                continue
            rng = g.iloc[:nbar]
            hi, lo = rng["high"].max(), rng["low"].min()
            if hi <= lo:
                continue
            rest = g.iloc[nbar:]
            closes = rest["close"].values
            above = np.nonzero(closes > hi)[0]
            if not len(above) or above[0] + 1 >= len(rest) - 1:
                continue
            k = above[0] + 1                       # enter at the open of the next bar
            if rest.index[k].time() >= pd.Timestamp("15:30").time():
                continue
            out.setdefault(d, []).append(dict(sym=s, score=rel[d] / base[d], entry=float(rest["open"].iloc[k]), stop=float(lo),
                                              hi=rest["high"].values[k:], low=rest["low"].values[k:], close=rest["close"].values[k:],
                                              t_open=rest.index[k]))
    return out


def trade_return(c: dict, target_r: float | None) -> float:
    e, st = c["entry"], c["stop"]
    if e <= st:
        return None
    r = e - st
    tgt = e + target_r * r if target_r else None
    for h, l in zip(c["hi"], c["low"]):
        if l <= st:
            return st / e - 1                      # stop first if both are hit in the same bar (conservative)
        if tgt and h >= tgt:
            return tgt / e - 1
    return c["close"][-1] / e - 1                  # last bar of the day (15:55)


def sim(setups: dict, k: int, target_r, min_score: float, mult=1.0):
    eq = CAPITAL
    curve, rets, days = [], [], sorted(setups)
    for d in days:
        picks = sorted((c for c in setups[d] if c["score"] >= min_score), key=lambda c: -c["score"])[:k]
        day_pnl = 0.0
        for c in picks:
            r = trade_return(c, target_r)
            if r is None:
                continue
            r -= COST * mult
            day_pnl += eq / k * r
            rets.append(r)
        eq += day_pnl
        curve.append(eq)
    return pd.Series(curve, index=pd.to_datetime(days)), rets


HDR = f"{'variant':54} {'trd/day':>7} {'year %':>7} {'maxDD':>7} {'worstM':>7} {'mo+':>5} {'win':>5} {'avg':>7} {'PF':>5} {'1st½':>7} {'2nd½':>7} {'2×cost':>7}"


def run(name, setups, **kw):
    eq, r = sim(setups, **kw)
    eq2, _ = sim(setups, mult=2.0, **kw)
    if len(eq) < 50 or not r:
        print(f"{name:54} too few trades"); return None
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    end = eq.iloc[-1] / CAPITAL
    ann = end ** (1 / yrs) - 1 if end > 0 else -1.0
    dd = (eq / eq.cummax() - 1).min()
    m = eq.resample("ME").last().pct_change().dropna()
    w, l = sum(x for x in r if x > 0), -sum(x for x in r if x < 0)
    pf = w / l if l else 0
    half = len(eq) // 2
    h1, h2 = eq.iloc[half - 1] / CAPITAL - 1, eq.iloc[-1] / eq.iloc[half] - 1
    c2 = eq2.iloc[-1] / CAPITAL - 1
    ok = h1 > 0 and h2 > 0 and c2 > 0 and pf > 1.2
    print(f"{name:54} {len(r) / len(eq):7.2f} {ann * 100:+6.1f}% {dd * 100:6.1f}% {(m.min() if len(m) else 0) * 100:+6.1f}% {(m > 0).mean() * 100 if len(m) else 0:4.0f}% "
          f"{np.mean([x > 0 for x in r]) * 100:4.0f}% {np.mean(r) * 100:+6.3f}% {pf:5.2f} {h1 * 100:+6.0f}% {h2 * 100:+6.0f}% {c2 * 100:+6.0f}%  {'✓' if ok else ' '}", flush=True)
    return dict(name=name, ann=ann, dd=dd, ok=ok)


def main():
    data = load()
    if not data:
        sys.exit("no data")
    first = min(df.index[0] for df in data.values()).date()
    print(f"\nEDGAR · DAYTRADE LAB · opening range breakout, long only · {first} → {date.today()} · ${CAPITAL:,.0f} · {len(data)} stocks · costs {COST * 100:.2f}% per round trip")
    res = []
    for or_min in (5, 15, 30):
        setups = day_setups(data, or_min)
        print(f"\nOPENING RANGE {or_min} MIN  ({sum(len(v) for v in setups.values()):,} breakouts on {len(setups)} days)")
        print(HDR); print("─" * len(HDR))
        for k in (1, 2, 3):
            for tr in (1.0, 2.0, None):
                for ms, lab in ((0.0, "all"), (1.5, "rel.vol ≥1.5×")):
                    res.append(run(f"OR{or_min} · {k} trade{'s' if k > 1 else ' '}/day · target {('%gR' % tr) if tr else 'close'} · {lab}", setups, k=k, target_r=tr, min_score=ms))
    res = [r for r in res if r]
    passed = sorted((r for r in res if r["ok"]), key=lambda r: -r["ann"] / abs(r["dd"] or -1))
    print(f"\n{len(passed)} of {len(res)} variants passed (✓).")
    for r in passed[:8]:
        print(f"  {r['name']:54} {r['ann'] * 100:+6.1f}%/yr · maxDD {r['dd'] * 100:.1f}%")
    print("Only ~2 years of data and 20 stocks picked today: a ✓ here is a reason to paper-trade, not to go live.")


if __name__ == "__main__":
    main()
