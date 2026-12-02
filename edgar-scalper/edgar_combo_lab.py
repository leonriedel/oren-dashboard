"""
EDGAR · COMBO LAB — is 20 % a year reachable WITHOUT borrowed money?

  docker compose run --rm --no-deps edgar python edgar_combo_lab.py            # $25,000 account
  docker compose run --rm --no-deps edgar python edgar_combo_lab.py 10000

Everything here uses the wide disaster stop (−25 % below entry, resting order) — the winner of edgar_stop_park_lab.py.
  A · more stocks to choose from: 70 → 150 → 300 (Edgar always takes the deepest setups of the day)
  B · a second entry rule that only fills slots the main rule leaves empty (short RSI2 dips in an uptrend)
  C · more money on the deepest setups
  D · idle cash parked in an S&P 500 ETF, with real fees ($2 + 0.05 % per ETF order)
  E · combinations

No leverage anywhere: a new position can never be larger than the cash that is free.
✓ = profitable in both halves, still profitable with 2× costs, profit factor > 1.2.  expo = average share invested in stocks.
The 150/300 lists are today's large US companies (incl. many laggards such as WBA, INTC, PYPL, RIVN, LCID, SNAP) — still
chosen with hindsight, so treat the absolute numbers as an upper estimate and look at the DIFFERENCES between rows.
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

CAPITAL = float(sys.argv[1]) if len(sys.argv) > 1 else 25000.0
COMM = D.EDGAR_COMM
START = "2011-01-01"
CACHE = os.path.join(W.STATE_DIR, "edgar_combo_cache.pkl")

U70 = list(D.STOCKS)
MORE80 = ("BRK-B V MA PG CVX TSLA ABT TMO ACN DHR LIN NEE PM RTX HON UNP UPS AMGN BMY GILD MDT ISRG SPGI GS MS BLK AXP SCHW CB PGR "
          "MMC DE LMT NOC GD ADP INTU NOW AMAT KLAC ADI PANW SNPS CDNS BKNG TJX MDLZ CL MO SO DUK COP EOG SLB OXY PSX MPC AMT PLD "
          "EQIX CCI ELV CI HUM ZTS REGN VRTX SYK BSX BDX CME ICE USB PNC TFC COF FDX CSX NSC EMR").split()
MORE150 = ("ETN ITW PH ROP TT CARR JCI CMI PCAR GWW FAST WM RSG ECL APD SHW DD DOW NUE LYB PPG ALB IP WY MLM VMC HAL BKR KMI WMB "
           "OKE DVN FANG VLO AEP D EXC SRE XEL ED PEG WEC ES AWK PCG EIX DTE PPL FE O SPG PSA WELL AVB EQR DLR VICI SBAC EXR MET "
           "PRU AIG ALL TRV AFL HIG AON AJG MCO MSCI FIS FI GPN SYF BK STT NTRS MTB FITB HBAN RF KEY CFG KR SYY GIS K HSY KMB CLX "
           "STZ KDP MNST EL DG DLTR ROST ORLY AZO YUM CMG DRI MAR HLT LVS RCL CCL DAL UAL LUV AAL EBAY EA TTWO CMCSA CHTR TMUS OMC "
           "HPQ DELL HPE WDC STX NTAP GLW TEL APH MCHP ON NXPI MRVL FTNT ADSK WDAY TEAM SNOW DDOG ZS OKTA TWLO DOCU COIN ABNB DASH "
           "LYFT PINS RBLX U RIVN LCID NIO MRNA BIIB ILMN IQV A MTD WAT IDXX EW DXCM ALGN HCA CNC MCK CAH WBA LHX TDG HWM URI ODFL "
           "DHI LEN PHM NVR").split()
U150 = U70 + [t for t in MORE80 if t not in U70]
U300 = U150 + [t for t in MORE150 if t not in U150]


def load() -> dict:
    if os.path.exists(CACHE):
        with open(CACHE, "rb") as f:
            c = pickle.load(f)
        if c.get("day") == date.today().isoformat():
            return c["data"]
    import yfinance as yf
    tickers = U300 + ["SPY"]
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
    """numpy arrays per stock (fast) + the signal columns"""
    c = df["close"]
    ma10, ma20, ma200 = c.rolling(10).mean(), c.rolling(20).mean(), c.rolling(200).mean()
    sd = c.rolling(20).std(ddof=0)
    lo175, lo250 = ma20 - 1.75 * sd, ma20 - 2.5 * sd
    rsi2 = W.rsi(c, 2)
    up = c > ma200
    return dict(ix={d: i for i, d in enumerate(df.index)}, open=df["open"].values, low=df["low"].values, close=c.values, ma10=ma10.values,
                index=df.index,
                bb=(up & (c < lo175)).fillna(False).values, bb_rank=((c - lo175) / c).values, deep=(c < lo250).fillna(False).values,
                rsi5=(up & (rsi2 < 5)).fillna(False).values, rsi10=(up & (rsi2 < 10)).fillna(False).values, rsi_rank=rsi2.values)


def candidates(P: dict, key: str, rank: str) -> dict:
    out = defaultdict(list)
    for s, a in P.items():
        for i in np.nonzero(a[key])[0]:
            out[a["index"][i]].append((a[rank][i], s))
    return {d: sorted(v) for d, v in out.items()}


def sim(P, dates, spy_ret, main, second=None, slots=3, deep_w=1.0, stop_pct=0.25, park=False, real_fees=True, mult=1.0):
    per = 1.0 / slots
    realized = park_pnl = parked = 0.0
    pos, trades, curve, expo = {}, [], [], []
    equity = CAPITAL

    def close_out(s, px, why):
        nonlocal realized
        p = pos.pop(s)
        ret = (px - p["entry"]) / p["entry"] - COMM * mult
        realized += p["notional"] * ret
        trades.append({"ret": ret, "why": why, "src": p["src"]})

    for k, day in enumerate(dates[:-1]):
        nxt = dates[k + 1]
        if park:
            park_pnl += parked * spy_ret.get(day, 0.0)
        for s in list(pos):
            a, p = P[s], pos[s]
            i = a["ix"].get(day)
            if i is None:
                continue
            if a["low"][i] <= p["stop"]:
                close_out(s, min(a["open"][i], p["stop"]), "stop"); continue
            p["last"] = a["close"][i]
            p["n"] += 1
            j = a["ix"].get(nxt)
            if j is not None and (a["close"][i] > a["ma10"][i] or p["n"] >= 12):
                close_out(s, a["open"][j], "rule")
        basis = sum(p["notional"] for p in pos.values())
        equity = CAPITAL + realized + park_pnl + sum(p["notional"] * (p["last"] / p["entry"] - 1) for p in pos.values())
        curve.append(equity)
        expo.append(basis / equity if equity > 0 else 0)
        free = slots - len(pos)
        if free > 0 and equity > 0:
            picks = [(s, "main") for _, s in main.get(day, []) if s not in pos][:free]
            if second and len(picks) < free:
                taken = {s for s, _ in picks}
                picks += [(s, "second") for _, s in second.get(day, []) if s not in pos and s not in taken][:free - len(picks)]
            for s, src in picks:
                a = P[s]
                j = a["ix"].get(nxt)
                if j is None:
                    continue
                cash = equity - sum(p["notional"] for p in pos.values())
                w = deep_w if (src == "main" and a["deep"][a["ix"][day]]) else 1.0
                notional = min(equity * per * w, cash)
                if notional <= equity * per * 0.5:
                    continue
                entry = a["open"][j]
                pos[s] = {"entry": entry, "notional": notional, "n": 0, "stop": entry * (1 - stop_pct) if stop_pct else -1.0, "last": entry, "src": src}
        if park:
            idle = max(equity - sum(p["notional"] for p in pos.values()), 0)
            band = 0.05 if real_fees else 0.0
            if idle < parked or abs(idle - parked) > band * max(equity, 0):
                turn = abs(idle - parked)
                if turn > 1:
                    park_pnl -= ((2.0 + turn * 0.0005) if real_fees else turn * 0.0002) * mult
                    parked = idle
    return pd.Series(curve, index=dates[:len(curve)]), trades, float(np.mean(expo)) if expo else 0.0


HDR = f"{'variant':52} {'trd/mo':>6} {'CAGR':>7} {'maxDD':>7} {'1st½':>8} {'2nd½':>8} {'2×cost':>8} {'win':>5} {'avg':>7} {'PF':>5} {'expo':>5}"


def run(name, res, P, dates, spy_ret, **kw):
    eq, tr, ex = sim(P, dates, spy_ret, **kw)
    eq2, _, _ = sim(P, dates, spy_ret, mult=2.0, **kw)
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
    sec = [t["ret"] for t in tr if t["src"] == "second"]
    extra = f"  2nd rule: {len(sec) / max(len(r), 1) * 100:.0f}% of trades, avg {np.mean(sec) * 100:+.2f}%" if sec else ""
    print(f"{name:52} {pm:6.1f} {cagr * 100:+6.1f}% {dd * 100:6.1f}% {h1 * 100:+7.0f}% {h2 * 100:+7.0f}% {c2 * 100:+7.0f}% "
          f"{(np.mean([x > 0 for x in r]) * 100 if r else 0):4.0f}% {(np.mean(r) * 100 if r else 0):+6.2f}% {pf:5.2f} {ex * 100:4.0f}%  {'✓' if ok else ' '}{extra}", flush=True)
    res.append(dict(name=name, cagr=cagr, dd=dd, pm=pm, ok=ok, eq=eq, park=bool(kw.get("park"))))


def section(t):
    print(f"\n{t}"); print(HDR); print("─" * len(HDR))


def main():
    raw = load()
    spy = raw["SPY"]
    ma200 = spy["close"].rolling(200).mean()
    dates = [d for d in spy.index if not pd.isna(ma200.loc[d])]
    spy_ret = spy["close"].pct_change().fillna(0)
    spy_eq = spy.loc[dates, "close"] / spy.loc[dates[0], "close"] * CAPITAL
    yrs = (dates[-1] - dates[0]).days / 365.25
    P = {s: prep(df) for s, df in raw.items() if s != "SPY"}
    sets = {n: {s: P[s] for s in u if s in P} for n, u in (("70", U70), ("150", U150), ("300", U300))}
    M = {n: candidates(u, "bb", "bb_rank") for n, u in sets.items()}
    R5 = {n: candidates(u, "rsi5", "rsi_rank") for n, u in sets.items()}
    R10 = {n: candidates(u, "rsi10", "rsi_rank") for n, u in sets.items()}
    print(f"\nEDGAR · COMBO LAB · {str(dates[0])[:10]} → {str(dates[-1])[:10]} · ${CAPITAL:,.0f} · stocks found: " + " / ".join(f"{len(u)}" for u in sets.values()))
    print(f"S&P 500 buy & hold: CAGR {((spy_eq.iloc[-1] / CAPITAL) ** (1 / yrs) - 1) * 100:+.1f}%  ·  maxDD {(spy_eq / spy_eq.cummax() - 1).min() * 100:.1f}%")
    res: list = []
    go = lambda name, n="70", **kw: run(name, res, sets[n], dates, spy_ret, main=M[n], **kw)

    section("A · MORE STOCKS TO CHOOSE FROM (wide stop −25 %)")
    go("70 stocks · 3 slots   ← Edgar with the new stop")
    base = res[-1]
    go("150 stocks · 3 slots", "150")
    go("300 stocks · 3 slots", "300")
    go("300 stocks · 4 slots", "300", slots=4)
    go("300 stocks · 5 slots", "300", slots=5)

    section("B · SECOND ENTRY RULE fills empty slots")
    go("70 stocks · 3 slots · + RSI2 < 5", second=R5["70"])
    go("70 stocks · 3 slots · + RSI2 < 10", second=R10["70"])
    go("300 stocks · 3 slots · + RSI2 < 5", "300", second=R5["300"])
    go("300 stocks · 5 slots · + RSI2 < 5", "300", slots=5, second=R5["300"])

    section("C · MORE MONEY ON THE DEEPEST SETUPS (below 2.5σ)")
    go("70 stocks · 3 slots · deep setups ×1.5", deep_w=1.5)
    go("300 stocks · 3 slots · deep setups ×1.5", "300", deep_w=1.5)

    section("D · IDLE CASH IN S&P 500 ETF (real fees)")
    go("70 stocks · 3 slots · parked", park=True)
    go("300 stocks · 3 slots · parked", "300", park=True)

    section("E · COMBINATIONS")
    go("300 · 3 slots · + RSI2 < 5 · parked", "300", second=R5["300"], park=True)
    go("300 · 3 slots · + RSI2 < 5 · deep ×1.5", "300", second=R5["300"], deep_w=1.5)
    go("300 · 3 slots · + RSI2 < 5 · deep ×1.5 · parked", "300", second=R5["300"], deep_w=1.5, park=True)
    go("150 · 3 slots · + RSI2 < 5 · parked", "150", second=R5["150"], park=True)
    go("70 · 3 slots · + RSI2 < 5 · parked", second=R5["70"], park=True)

    passed = [r for r in res if r["ok"]]
    print(f"\nRANKING · passed (✓)   [Edgar with the new stop: CAGR {base['cagr'] * 100:+.1f}%, maxDD {base['dd'] * 100:.1f}%, {base['pm']:.1f} trades/month]")
    for r in sorted(passed, key=lambda r: -r["cagr"])[:10]:
        print(f"  {r['name']:52} CAGR {r['cagr'] * 100:+6.1f}%  maxDD {r['dd'] * 100:6.1f}%  {r['pm']:5.1f} trades/month{'   (needs ETF parking)' if r['park'] else ''}")
    best_np = max((r for r in passed if not r["park"]), key=lambda r: r["cagr"], default=base)
    best = max(passed, key=lambda r: r["cagr"], default=base)
    print("\nYEAR BY YEAR")
    D.yearly({"S&P 500": spy_eq, "Edgar new stop": base["eq"], "Best w/o ETF": best_np["eq"], "Best overall": best["eq"]})
    print(f"\nbest without ETF = {best_np['name']}\nbest overall     = {best['name']}")
    print("20 % reached without borrowed money: " + ("YES — " + ", ".join(r["name"] for r in sorted(passed, key=lambda r: -r["cagr"]) if r["cagr"] >= 0.20)[:300] if any(r["cagr"] >= 0.20 for r in passed) else "no variant passed with 20 % or more"))


if __name__ == "__main__":
    main()
