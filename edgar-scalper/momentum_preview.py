"""
EDGAR MOMENTUM · preview — what would Edgar buy today under the momentum settings? No broker, no orders.

  docker compose run --rm --no-deps -e EDGAR_STRATEGY=momentum -e EDGAR_MAX_OPEN=5 edgar python momentum_preview.py
  … add  -e EDGAR_MOM_MODE=rotation   or   -e EDGAR_MOM_EXIT=trail   etc. to try other settings (see swing_config.py)

Prices come from Yahoo here (fast); the live bot uses Polygon, so numbers can differ by a few cents.
"""
from __future__ import annotations
import pandas as pd

import swing_config as cfg
import momentum_strategy as mom


def main() -> None:
    if cfg.STRATEGY != "momentum":
        print("Set EDGAR_STRATEGY=momentum for this preview (see the command at the top of this file)."); return
    import yfinance as yf
    tickers = cfg.UNIVERSE + ["QQQ"]
    print(f"{cfg.VERSION} · {cfg.MAX_OPEN} slots · stop −{cfg.MOM_STOP * 100:.0f}% · loading {len(tickers)} tickers …", flush=True)
    bars = {}
    for k in range(0, len(tickers), 60):
        chunk = tickers[k:k + 60]
        raw = yf.download(chunk, period="2y", auto_adjust=True, group_by="ticker", progress=False, threads=True)
        for t in chunk:
            try:
                df = raw[t].rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
                if len(df) > 205:
                    df.index = [d.date() for d in pd.to_datetime(df.index)]
                    bars[t] = df
            except Exception:
                pass
    qqq = bars.pop("QQQ", None)
    last = max(str(df.index[-1]) for df in bars.values())
    ok, why = mom.market_ok(qqq)
    ranked = mom.ranking(bars)
    print(f"\nlast session {last} · {len(bars)} stocks loaded · {len(ranked)} in a long-term uptrend · {why}")
    print(f"\nTOP 15 by {'3' if cfg.MOM_RANK == 63 else '6'}-month return")
    for i, (s, f) in enumerate(ranked[:15]):
        print(f"  {i + 1:>2}. {s:6} {f['r'] * 100:+6.0f}%   close {f['close']:>9.2f}   MA50 {f['ma50']:>9.2f}{'   ← new ' + str(cfg.MOM_HIGH) + '-day high' if f['breakout'] else ''}")
    sig = mom.signals(bars, set()) if ok else []
    print(f"\nWOULD BUY at the next open ({'no new buys: market filter' if not ok else str(min(len(sig), cfg.MAX_OPEN)) + ' of ' + str(len(sig)) + ' setups, ' + str(cfg.MAX_OPEN) + ' slots'})")
    for s in sig[:cfg.MAX_OPEN]:
        print(f"  {s.symbol:6} limit {s.limit:>9.2f}   emergency stop {s.stop:>9.2f}   {s.reasons[0]}")
    if cfg.MOM_MODE == "rotation":
        print(f"\nweekly check today: {'yes' if mom.is_rebalance(last, {}) else 'no (Fridays)'} · a held stock is sold once it is outside the top {cfg.MAX_OPEN * cfg.MOM_KEEP}")
    print("\nOne share must fit into one slot (capital ÷ slots); stocks that cost more are skipped by the live bot.")


if __name__ == "__main__":
    main()
