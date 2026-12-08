"""
WALDEMAR · crypto trend bot (long-only, real coins, daily)

Rule (winner of waldemar_final_lab.py): for BTC and ETH — hold the coin while its daily close is above its
50-day moving average, otherwise hold euros. Checked once a day after the daily candle closes (00:00 UTC).
Each coin gets half of Waldemar's capital.

  docker compose up -d waldemar               # runs forever on the server
  docker compose run --rm waldemar python waldemar_bot.py --once     # one cycle now (test)

.env (server):
  WALDEMAR_EXCHANGE     bitvavo (default) | kraken
  WALDEMAR_API_KEY      API key  → create it with TRADE + VIEW rights only, NEVER withdrawal rights
  WALDEMAR_API_SECRET   API secret
  WALDEMAR_LIVE         "true" = real orders, anything else = dry run (logs what it would do)
  WALDEMAR_BUDGET_EUR   optional cap on the capital Waldemar may use (default: whole account)
  WALDEMAR_MA           moving average length (default 50)
  WALDEMAR_ORDER        limit (default) = post-only limit orders at the best bid/ask → maker fee (0.15 % instead of 0.25 %);
                        whatever is not filled after a few minutes is finished with a market order. market = always market orders.
"""
from __future__ import annotations
import json
import notify
import os
import sys
import time
from datetime import datetime, timezone

import ccxt

try:
    from supabase import create_client
except Exception:          # reporting is optional
    create_client = None

EXCHANGE = os.getenv("WALDEMAR_EXCHANGE", "bitvavo").lower()
KEY, SECRET = os.getenv("WALDEMAR_API_KEY", ""), os.getenv("WALDEMAR_API_SECRET", "")
LIVE = os.getenv("WALDEMAR_LIVE", "false").lower() == "true"
BUDGET = float(os.getenv("WALDEMAR_BUDGET_EUR", "0") or 0)
MA = int(os.getenv("WALDEMAR_MA", "50"))
PAIRS = ["BTC/EUR", "ETH/EUR"]
MIN_ORDER_EUR = 10.0
REBALANCE_BAND = 0.15          # only top up a held coin if it is >15 % below its target (avoids tiny trades)
RUN_AFTER_UTC = (0, 10)        # daily cycle after 00:10 UTC (= 08:10 Bali)
ORDER_MODE = os.getenv("WALDEMAR_ORDER", "limit").lower()
LIMIT_TRIES = int(os.getenv("WALDEMAR_LIMIT_TRIES", "8"))       # re-price at the best bid/ask this many times …
LIMIT_WAIT_S = int(os.getenv("WALDEMAR_LIMIT_WAIT", "45"))      # … waiting this long each time, then finish at market
OPERATOR_ID = int(os.getenv("WALDEMAR_OPERATOR_ID", "1001"))    # Bitvavo wants an id for the trader/algorithm on every order
STATE_DIR = os.path.dirname(os.getenv("EDGAR_STATE_FILE", "")) or os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(STATE_DIR, "waldemar_state.json")
SUPA_URL = os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or ""
SUPA_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
_supa = None


def supa():
    """Supabase client for the riedel.ai dashboard (tables from lib/sql/waldemar.sql). None if not configured."""
    global _supa
    if _supa is None and create_client and SUPA_URL and SUPA_KEY:
        try:
            _supa = create_client(SUPA_URL, SUPA_KEY)
        except Exception as e:
            log(f"supabase off: {e}")
    return _supa


def log(msg: str) -> None:
    print(f"[waldemar {datetime.now(timezone.utc):%Y-%m-%d %H:%M}Z] {msg}", flush=True)


def load_state() -> dict:
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"last_cycle": None, "history": []}


def save_state(s: dict) -> None:
    s["history"] = s.get("history", [])[-400:]
    with open(STATE_FILE, "w") as f:
        json.dump(s, f, indent=2)


def exchange():
    cls = getattr(ccxt, EXCHANGE)
    ex = cls({"apiKey": KEY, "secret": SECRET, "enableRateLimit": True})
    ex.options["operatorId"] = OPERATOR_ID
    ex.load_markets()
    return ex


def signal(ex, pair: str) -> tuple[bool, float, float]:
    """(above_ma, last_close, ma) on CLOSED daily candles only."""
    candles = ex.fetch_ohlcv(pair, "1d", limit=MA + 30)
    today = datetime.now(timezone.utc).date()
    closed = [c for c in candles if datetime.fromtimestamp(c[0] / 1000, timezone.utc).date() < today]
    if len(closed) < MA:
        raise RuntimeError(f"{pair}: only {len(closed)} closed daily candles")
    closes = [c[4] for c in closed]
    ma = sum(closes[-MA:]) / MA
    return closes[-1] > ma, closes[-1], ma


def _fee_eur(o: dict) -> float:
    fees = [o.get("fee")] if isinstance(o.get("fee"), dict) else []
    fees += [f for f in (o.get("fees") or []) if isinstance(f, dict)]
    seen, total = set(), 0.0
    for f in fees:
        key = (f.get("currency"), f.get("cost"))
        if f.get("currency") == "EUR" and f.get("cost") is not None and key not in seen:
            seen.add(key); total += float(f["cost"])
    return total


def execute(ex, pair: str, side: str, amount: float) -> dict:
    """Buy/sell `amount` of the coin. limit mode: post-only limit orders at the best bid (buy) / ask (sell), re-priced
    every LIMIT_WAIT_S seconds; the rest goes out as a market order so the daily signal is always carried out.
    Returns one summary in ccxt order shape (id, filled, average, cost, fee, info.kind)."""
    parts, remaining, kinds = [], float(amount), []

    def book(o: dict, kind: str) -> None:
        nonlocal remaining
        filled = float(o.get("filled") or 0)
        if filled > 0:
            avg = float(o.get("average") or o.get("price") or 0)
            parts.append({"id": str(o.get("id") or ""), "filled": filled, "cost": float(o.get("cost") or filled * avg), "fee": _fee_eur(o)})
            kinds.append(kind)
            remaining -= filled

    if ORDER_MODE == "limit":
        for attempt in range(1, LIMIT_TRIES + 1):
            try:
                ob = ex.fetch_order_book(pair, 5)
                price = float(ex.price_to_precision(pair, ob["bids"][0][0] if side == "buy" else ob["asks"][0][0]))
                amt = float(ex.amount_to_precision(pair, remaining))
                if amt <= 0 or amt * price < MIN_ORDER_EUR / 2:
                    break                                   # only dust left
                o = ex.create_order(pair, "limit", side, amt, price, {"postOnly": True})
                time.sleep(LIMIT_WAIT_S)
                o = ex.fetch_order(o["id"], pair)
                if o.get("status") not in ("closed", "canceled", "cancelled", "rejected", "expired"):
                    try:
                        ex.cancel_order(o["id"], pair)
                    except Exception as e:                  # filled in the meantime → fetch shows it
                        log(f"{pair}: cancel: {e}")
                    o = ex.fetch_order(o["id"], pair)
                book(o, "limit")
                log(f"{pair}: limit {side} try {attempt}/{LIMIT_TRIES} @ {price:,.2f} · filled {float(o.get('filled') or 0)} · left {max(remaining, 0):.8f}")
            except Exception as e:
                log(f"{pair}: limit order failed ({e}) — finishing at market")
                break
    price = float(ex.fetch_ticker(pair)["last"])
    rest = float(ex.amount_to_precision(pair, max(remaining, 0)))
    if rest > 0 and rest * price >= MIN_ORDER_EUR / 2:
        o = ex.create_order(pair, "market", side, rest)
        try:
            o = ex.fetch_order(o["id"], pair)               # market orders report fills a moment later on some exchanges
        except Exception:
            pass
        if not float(o.get("filled") or 0):
            o = {**o, "filled": rest, "average": o.get("average") or price}
        book(o, "market")
    filled = sum(x["filled"] for x in parts)
    cost = sum(x["cost"] for x in parts)
    return {"id": ",".join(x["id"] for x in parts if x["id"]), "filled": filled, "cost": cost,
            "average": cost / filled if filled else None, "fee": {"cost": sum(x["fee"] for x in parts), "currency": "EUR"},
            "info": {"kind": "+".join(sorted(set(kinds))) or "none"}}


def cycle(ex, state: dict) -> None:
    bal = ex.fetch_balance()
    prices = {p: ex.fetch_ticker(p)["last"] for p in PAIRS}
    eur = float(bal.get("EUR", {}).get("free") or 0)
    coins = {p: float(bal.get(p.split("/")[0], {}).get("total") or 0) for p in PAIRS}
    equity = eur + sum(coins[p] * prices[p] for p in PAIRS)
    capital = min(equity, BUDGET) if BUDGET > 0 else equity
    target = capital / len(PAIRS)
    log(f"{'LIVE' if LIVE else 'DRY-RUN'} · {EXCHANGE} · equity €{equity:,.2f} · capital used €{capital:,.2f} · €{eur:,.2f} free")
    record = {"ts": datetime.now(timezone.utc).isoformat(), "equity": round(equity, 2), "pairs": {}}

    for p in PAIRS:
        base = p.split("/")[0]
        up, close, ma = signal(ex, p)
        value = coins[p] * prices[p]
        state_txt = f"{p}: close {close:,.2f} {'>' if up else '≤'} MA{MA} {ma:,.2f} → {'HOLD COIN' if up else 'HOLD EUR'} · holding €{value:,.2f}"
        action = "none"
        if up and value < target * (1 - REBALANCE_BAND):
            spend = min(target - value, eur * 0.995)
            if spend >= MIN_ORDER_EUR:
                amount = float(ex.amount_to_precision(p, spend / prices[p]))
                action = f"BUY {amount} {base} (≈€{spend:,.2f})"
                if LIVE and amount > 0:
                    order = execute(ex, p, "buy", amount)
                    eur -= float(order.get("cost") or spend)
                    action += f" → filled {order['filled']} @ {(order.get('average') or 0):,.2f} ({order['info']['kind']})"
                    record_trade(p, "buy", amount, prices[p], order, f"close {close:,.2f} > MA{MA} {ma:,.2f} · {order['info']['kind']}")
                    notify.push(f"Waldemar hat gekauft: {base}", f"{order['filled']} {base} für rund €{float(order.get('cost') or spend):,.2f}. Der Kurs liegt wieder über dem {MA}-Tage-Schnitt.", tags=["chart_with_upwards_trend"])
        elif not up and value >= MIN_ORDER_EUR:
            free = float(bal.get(base, {}).get("free") or 0)
            amount = float(ex.amount_to_precision(p, free))
            action = f"SELL {amount} {base} (≈€{amount * prices[p]:,.2f})"
            if LIVE and amount > 0:
                order = execute(ex, p, "sell", amount)
                action += f" → filled {order['filled']} @ {(order.get('average') or 0):,.2f} ({order['info']['kind']})"
                record_trade(p, "sell", amount, prices[p], order, f"close {close:,.2f} <= MA{MA} {ma:,.2f} · {order['info']['kind']}")
                notify.push(f"Waldemar hat verkauft: {base}", f"{order['filled']} {base} für rund €{float(order.get('cost') or amount * prices[p]):,.2f}. Der Kurs ist unter den {MA}-Tage-Schnitt gefallen.", tags=["small_red_triangle_down"])
        log(f"{state_txt} · {action}")
        record["pairs"][p] = {"close": close, "ma": ma, "up": up, "value": round(value, 2), "action": action}
    state.setdefault("history", []).append(record)


def record_trade(pair: str, side: str, amount: float, price: float, order: dict | None, reason: str) -> None:
    sb = supa()
    if not sb:
        return
    try:
        o = order or {}
        px = float(o.get("average") or o.get("price") or price)
        amt = float(o.get("filled") or amount)
        fee = (o.get("fee") or {}) if isinstance(o.get("fee"), dict) else {}
        sb.table("waldemar_trades").insert({
            "pair": pair, "side": side, "amount": amt, "price": px, "value_eur": float(o.get("cost") or amt * px),
            "fee_eur": float(fee.get("cost")) if fee.get("currency") == "EUR" and fee.get("cost") is not None else None,
            "order_id": str(o.get("id") or ""), "reason": reason, "live": LIVE,
        }).execute()
    except Exception as e:
        log(f"supabase trade log failed: {e}")


def net_deposits(ex) -> float | None:
    """EUR deposited minus EUR withdrawn on the exchange (so P&L is not confused with new money)."""
    try:
        dep = sum(float(x.get("amount") or 0) for x in ex.fetch_deposits("EUR") if x.get("status") in (None, "ok"))
        wd = sum(float(x.get("amount") or 0) for x in ex.fetch_withdrawals("EUR") if x.get("status") in (None, "ok"))
        return dep - wd
    except Exception:
        return None


def report(ex, state: dict) -> None:
    """Every loop: live status + today's equity for the riedel.ai Waldemar page and the finance overview."""
    sb = supa()
    if not sb:
        return
    try:
        bal = ex.fetch_balance()
        prices = {p: ex.fetch_ticker(p)["last"] for p in PAIRS}
        eur = float(bal.get("EUR", {}).get("total") or 0)
        pairs, crypto = {}, 0.0
        last = (state.get("history") or [{}])[-1].get("pairs", {})
        for p in PAIRS:
            amt = float(bal.get(p.split("/")[0], {}).get("total") or 0)
            up, close, ma = signal(ex, p)
            value = amt * prices[p]
            crypto += value
            pairs[p] = {"price": prices[p], "close": close, "ma": ma, "up": up, "amount": amt, "value": round(value, 2),
                        "action": (last.get(p) or {}).get("action", "none")}
        equity = eur + crypto
        dep = net_deposits(ex)
        now = datetime.now(timezone.utc)
        sb.table("waldemar_status").upsert({
            "id": 1, "ts": now.isoformat(), "live": LIVE, "exchange": EXCHANGE, "ma": MA, "budget": BUDGET or None,
            "equity": round(equity, 2), "eur": round(eur, 2), "net_deposits": dep, "last_cycle": state.get("last_cycle"), "pairs": pairs,
        }).execute()
        sb.table("waldemar_daily").upsert({
            "day": now.date().isoformat(), "ts": now.isoformat(), "equity": round(equity, 2), "eur": round(eur, 2),
            "crypto": round(crypto, 2), "net_deposits": dep, "btc": prices.get("BTC/EUR"), "eth": prices.get("ETH/EUR"),
        }).execute()
        log(f"reported to riedel.ai · equity €{equity:,.2f}" + ("" if dep is None else f" · net deposits €{dep:,.2f}"))
    except Exception as e:
        log(f"supabase report failed: {e}")


def due(state: dict) -> bool:
    now = datetime.now(timezone.utc)
    return (now.hour, now.minute) >= RUN_AFTER_UTC and state.get("last_cycle") != now.date().isoformat()


def main() -> None:
    log(f"start · exchange {EXCHANGE} · pairs {', '.join(PAIRS)} · MA{MA} · {'LIVE' if LIVE else 'DRY-RUN'} · orders: {ORDER_MODE}"
        + (f" · budget €{BUDGET:,.0f}" if BUDGET else ""))
    if not KEY or not SECRET:
        log("WALDEMAR_API_KEY / WALDEMAR_API_SECRET missing in .env"); sys.exit(1)
    sb = supa()
    why = ("supabase library missing" if not create_client else
           "SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY missing in .env" if not (SUPA_URL and SUPA_KEY) else "client could not be created")
    log("dashboard reporting: ON" if sb else f"dashboard reporting: OFF — {why}")
    once = "--once" in sys.argv
    fails, alerted = 0, False               # phone alert after 3 failed rounds in a row (~45 min)
    while True:
        state = load_state()
        try:
            ex = exchange()
            if once or due(state):
                cycle(ex, state)
                state["last_cycle"] = datetime.now(timezone.utc).date().isoformat()
                save_state(state)
            report(ex, state)
            if alerted:
                notify.push("Waldemar läuft wieder", "Die Verbindung zur Börse steht wieder.", tags=["white_check_mark"])
            fails, alerted = 0, False
        except Exception as e:
            log(f"error: {e}")
            fails += 1
            if fails == 3 and not alerted:
                alerted = notify.push("Waldemar hat ein Problem", f"Drei Runden hintereinander fehlgeschlagen: {str(e)[:250]}", priority=4, tags=["warning"]) or True
        if once:
            return
        time.sleep(15 * 60)


if __name__ == "__main__":
    main()
