"""
EDGAR BOUNCE · IBKR execution + bookkeeping

Daily cycle (after the US close, with that day's final bars):
  1) exits   — every Edgar position with close > MA10 or held ≥ MAX_HOLD days → its disaster stop is cancelled and a
               SELL market-on-open order is queued for tomorrow's open
  2) entries — stocks in an uptrend that closed below their lower Bollinger band, deepest first, into free slots →
               BUY limit-on-open (skipped if it gaps up > ENTRY_GAP_MAX) with a GTC disaster stop attached

Safety rails
  • Connects with the dedicated Edgar username; refuses to run unless IBKR_ACCOUNT is one of the gateway's managed
    accounts. Every order and query is pinned to IBKR_ACCOUNT.
  • Only trades swing_config.UNIVERSE, only BUY-to-open / SELL-to-close, never sells more than it holds.
  • Never trades on stale data: if today's bar isn't in yet, the cycle retries 15 minutes later.
  • EDGAR_LIVE != "true" → read-only connection, logs what it would do.
  • Halts new entries if Edgar's capital falls MAX_DRAWDOWN_HALT below its high-water mark.
"""
from __future__ import annotations
import json
import math
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ib_insync import IB, Stock, Forex, LimitOrder, MarketOrder, StopOrder

import swing_config as cfg
import swing_data
import bounce_strategy as strat
import momentum_strategy as mom
import journal
import notify

STATE_FILE = os.getenv("EDGAR_STATE_FILE") or os.path.join(os.path.dirname(__file__), "edgar_state.json")
NY = ZoneInfo("America/New_York")


def ny_today() -> str:
    return datetime.now(NY).date().isoformat()


def last_session() -> str:
    """Most recent completed US trading day (weekdays; before 16:15 ET → previous weekday)."""
    now = datetime.now(NY)
    d = now.date()
    if now.weekday() < 5 and (now.hour, now.minute) < (16, 15):
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.isoformat()


# ─── local state ───
def load_state() -> dict:
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"positions": {}, "fills": [], "last_cycle": None}


def save_state(s: dict) -> None:
    s["fills"] = s.get("fills", [])[-500:]
    with open(STATE_FILE, "w") as f:
        json.dump(s, f, indent=2, default=str)


class Broker:
    def __init__(self) -> None:
        self.ib = IB()
        self.acct = cfg.IBKR_ACCOUNT

    # ─── connection ───
    def connect(self) -> None:
        if self.ib.isConnected():
            return
        if not self.acct:
            raise RuntimeError("IBKR_ACCOUNT missing in .env (the Edgar account id, e.g. U1234567)")
        ports = [cfg.IBKR_PORT] + [int(p) for p in os.getenv("IBKR_PORT_FALLBACK", "").split(",") if p.strip().isdigit()]
        last = None
        for port in ports:
            try:
                self.ib.connect(cfg.IBKR_HOST, port, clientId=cfg.IBKR_CLIENT, readonly=not cfg.LIVE, timeout=15)
                break
            except Exception as e:
                last = e
                print(f"[ibkr] {cfg.IBKR_HOST}:{port} not reachable ({e})")
        if not self.ib.isConnected():
            raise RuntimeError(f"IB Gateway not reachable on {cfg.IBKR_HOST} ports {ports}: {last}")
        accts = self.ib.managedAccounts()
        if self.acct not in accts:
            self.ib.disconnect()
            raise RuntimeError(f"Gateway login does not manage {self.acct} (sees {accts}). Log into IB Gateway with the Edgar user.")
        if len(accts) > 1:
            print(f"[ibkr] ⚠ gateway sees several accounts {accts} — Edgar only ever uses {self.acct}")
        print(f"[ibkr] connected · account {self.acct} · {'LIVE' if cfg.LIVE else 'DRY-RUN (read-only)'}")

    # ─── account ───
    def eur_usd(self) -> float:
        """EUR→USD rate (USD per 1 EUR). IBKR forex quote → Yahoo → env EDGAR_EURUSD → 1.08."""
        if getattr(self, "_eurusd", None):
            return self._eurusd
        rate = None
        try:
            self.ib.reqMarketDataType(3)                      # live if available, else delayed
            t = self.ib.reqMktData(Forex("EURUSD"), "", True, False)
            for _ in range(20):
                self.ib.sleep(0.25)
                px = t.marketPrice()
                if px and px == px and px > 0:
                    rate = float(px); break
            if not rate and t.close and t.close == t.close and t.close > 0:
                rate = float(t.close)
        except Exception as e:
            print(f"[ibkr] EURUSD quote failed: {e}")
        if not rate:
            try:
                import yfinance as yf
                rate = float(yf.Ticker("EURUSD=X").history(period="5d")["Close"].dropna().iloc[-1])
            except Exception as e:
                print(f"[ibkr] EURUSD via Yahoo failed: {e}")
        if not rate or not (0.7 < rate < 1.6):
            rate = float(os.getenv("EDGAR_EURUSD", "1.08"))
        self._eurusd = rate
        return rate

    def _usd_per_base(self, vals) -> float:
        """How many USD one unit of the account's base currency is worth."""
        base_ccy = next((v.currency for v in vals if v.tag == "NetLiquidation" and v.currency), "USD")
        if base_ccy == "USD":
            return 1.0
        usd_rate = next((float(v.value) for v in vals if v.tag == "ExchangeRate" and v.currency == "USD"), None)
        if usd_rate:                                          # IBKR: base units per 1 USD
            return 1.0 / usd_rate
        if base_ccy == "EUR":
            return self.eur_usd()
        raise RuntimeError(f"base currency {base_ccy}: no USD rate available")

    def capital_usd(self) -> float:
        vals = self.ib.accountValues(self.acct)
        nav_usd = next((float(v.value) for v in vals if v.tag == "NetLiquidation" and v.currency == "USD"), None)
        nav_base = next((float(v.value) for v in vals if v.tag == "NetLiquidation" and v.currency not in ("", "USD")), None)
        cap = nav_usd if nav_usd is not None else ((nav_base or 0.0) * self._usd_per_base(vals) if nav_base else 0.0)
        if cfg.BUDGET_EUR > 0:
            budget_usd = cfg.BUDGET_EUR * self.eur_usd()
            cap = min(cap, budget_usd) if cap else budget_usd
        return cap

    def cash_usd(self) -> float:
        """Buying power for new entries, in USD (cash account → settled + available funds)."""
        vals = self.ib.accountValues(self.acct)
        usd = next((float(v.value) for v in vals if v.tag == "AvailableFunds" and v.currency == "USD"), None)
        if usd is not None:
            return usd
        base = next((float(v.value) for v in vals if v.tag == "AvailableFunds" and v.currency not in ("", "USD")), None)
        return base * self._usd_per_base(vals) if base is not None else 0.0

    def nav_base(self) -> float:
        vals = self.ib.accountValues(self.acct)
        return next((float(v.value) for v in vals if v.tag == "NetLiquidation" and v.currency not in ("",)), 0.0)

    def positions(self) -> dict[str, tuple[float, float]]:
        out = {}
        for p in self.ib.positions(self.acct):
            if p.contract.secType == "STK" and p.position:
                out[p.contract.symbol] = (float(p.position), float(p.avgCost))
        return out

    def edgar_orders(self):
        return [t for t in self.ib.openTrades() if t.order.account == self.acct and str(t.order.orderRef).startswith(cfg.ORDER_REF)]

    # ─── orders ───
    def _contract(self, symbol: str) -> Stock:
        c = Stock(symbol, "SMART", "USD")
        self.ib.qualifyContracts(c)
        return c

    def place_entry(self, sig: strat.Signal, qty: int) -> int:
        """BUY limit-on-open + GTC disaster stop (child, activates when the buy fills)."""
        c = self._contract(sig.symbol)
        parent = LimitOrder("BUY", qty, sig.limit, account=self.acct, orderRef=f"{cfg.ORDER_REF}-IN", tif="OPG", transmit=False)
        parent.orderId = self.ib.client.getReqId()
        stop = StopOrder("SELL", qty, sig.stop, account=self.acct, orderRef=f"{cfg.ORDER_REF}-STOP", tif="GTC",
                         parentId=parent.orderId, transmit=True)
        self.ib.placeOrder(c, parent)
        self.ib.placeOrder(c, stop)
        self.ib.sleep(2)
        return parent.orderId

    def place_exit(self, symbol: str, qty: int) -> None:
        """Cancel Edgar's stop for this symbol, then SELL market-on-open."""
        for t in self.edgar_orders():
            if t.contract.symbol == symbol and t.order.action == "SELL" and t.order.orderType in ("STP", "STP LMT"):
                self.ib.cancelOrder(t.order)
        self.ib.sleep(1)
        o = MarketOrder("SELL", qty, account=self.acct, orderRef=f"{cfg.ORDER_REF}-OUT", tif="OPG")
        self.ib.placeOrder(self._contract(symbol), o)
        self.ib.sleep(2)


# ─── bookkeeping: positions/fills → OREN journal ───
def reconcile(b: Broker, state: dict) -> None:
    pos = b.positions()
    st_pos = state.setdefault("positions", {})
    seen = set(state.setdefault("fills", []))
    open_rows = {t["symbol"]: t for t in journal.open_positions() if (t.get("broker") or "").startswith("ibkr")}

    for f in b.ib.fills():
        e = f.execution
        if e.acctNumber != b.acct or e.execId in seen or not str(e.orderRef or "").startswith(cfg.ORDER_REF):
            continue
        seen.add(e.execId)
        rec = st_pos.setdefault(f.contract.symbol, {})
        rec["commission"] = rec.get("commission", 0.0) + (float(f.commissionReport.commission or 0) if f.commissionReport else 0.0)
        if e.side == "BOT":
            try:
                rec["entry_date"] = e.time.astimezone(NY).date().isoformat()
            except Exception:
                rec["entry_date"] = ny_today()
        if e.side == "SLD":
            rec["sold_qty"] = rec.get("sold_qty", 0) + e.shares
            rec["sold_value"] = rec.get("sold_value", 0.0) + e.shares * e.price
            if str(e.orderRef).endswith("STOP"):
                rec["exit_reason"] = "STOP"
    state["fills"] = list(seen)

    for sym, (qty, avg) in pos.items():
        if sym not in cfg.MANAGED or qty <= 0:
            continue
        rec = st_pos.setdefault(sym, {})
        rec.setdefault("entry_date", ny_today())  # fallback if the fill happened while Edgar was offline
        if sym not in open_rows and rec.get("signal_id"):
            sig = rec.get("signal", {})
            tid = journal.open_trade(rec["signal_id"], {**sig, "price": avg}, size=qty, dry_run=False, broker="ibkr", note=f"ibkr:{sym}")
            rec.update({"trade_id": tid, "entry": avg, "qty_open": qty})
            print(f"[edgar] OPENED {sym} {qty} @ {avg:.2f}")
            notify.push(f"Edgar hat gekauft: {sym}", f"{qty:g} Stück zu ${avg:,.2f} (zusammen ${qty * avg:,.0f}).", tags=["chart_with_upwards_trend"])

    for sym, row in open_rows.items():
        if sym in pos:
            continue
        rec = st_pos.get(sym, {})
        qty, entry = float(row["size"]), float(row["entry"])
        sold_qty = rec.get("sold_qty", 0) or qty
        exit_px = (rec.get("sold_value", 0.0) / sold_qty) if rec.get("sold_value") else entry
        pnl = (exit_px - entry) * qty - rec.get("commission", 0.0)
        journal.close_trade(row["id"], exit_price=exit_px, exit_reason=rec.get("exit_reason", "EXIT"), pnl=pnl, pnl_pct=(exit_px / entry - 1) * 100)
        print(f"[edgar] CLOSED {sym} @ {exit_px:.2f} · pnl ${pnl:.2f}")
        notify.push(f"Edgar hat verkauft: {sym} {'+' if pnl >= 0 else '−'}${abs(pnl):,.2f}",
                    f"Verkauft zu ${exit_px:,.2f}, gekauft zu ${entry:,.2f} ({(exit_px / entry - 1) * 100:+.1f} %).",
                    tags=["moneybag" if pnl >= 0 else "small_red_triangle_down"])
        st_pos.pop(sym, None)


# ─── the daily cycle ───
def daily_cycle(b: Broker, state: dict) -> bool:
    """Returns True when the cycle ran on the last session's final data (False → retry next loop)."""
    today = last_session()
    extra = [s for s in b.positions() if s in cfg.MANAGED and s not in cfg.UNIVERSE]   # still held from the other list
    want = cfg.UNIVERSE + extra
    bars = {}
    for k in range(0, len(want), 15):      # in portions, so the broker connection stays alive during a long download
        bars.update(swing_data.universe_bars(want[k:k + 15]))
        b.ib.sleep(0.5)
    momentum = cfg.STRATEGY == "momentum"
    qqq = None
    if momentum and cfg.MOM_FILTER:
        try:
            qqq = swing_data.daily_bars("QQQ")
        except Exception as e:
            print(f"[data] QQQ failed: {e}")
    b.ib.sleep(2)                          # loading takes minutes → let IBKR updates (positions, orders, account) catch up
    fresh = [s for s, df in bars.items() if str(df.index[-1]) == today]
    if len([s for s in fresh if s in cfg.UNIVERSE]) < 0.8 * len(cfg.UNIVERSE):
        print(f"[edgar] bars for {today} not in yet ({len(fresh)}/{len(cfg.UNIVERSE)}) — retry next loop")
        return False
    bars = {s: bars[s] for s in fresh}

    pos = b.positions()
    st_pos = state.setdefault("positions", {})
    orders = b.edgar_orders()
    pending_buy = {t.contract.symbol for t in orders if t.order.action == "BUY"}
    pending_sell = {t.contract.symbol for t in orders if t.order.action == "SELL" and t.order.orderType == "MKT"}

    # forget entries that never filled (opened above the limit)
    for sym in list(st_pos):
        r = st_pos[sym]
        if sym not in pos and sym not in pending_buy and r.get("date") and r.get("date") != today and not r.get("trade_id"):
            print(f"[edgar] {sym}: entry from {r.get('date')} did not fill — dropped")
            st_pos.pop(sym)

    rebalance = momentum and cfg.MOM_MODE == "rotation" and mom.is_rebalance(today, state)
    if rebalance:
        print(f"[edgar] weekly rotation for week {mom.week_of(today)}")

    # 1) exits
    exiting = set()
    for sym, (qty, avg) in pos.items():
        if sym not in cfg.MANAGED or sym not in bars or qty <= 0 or sym in pending_sell:
            continue
        rec = st_pos.setdefault(sym, {})
        if rec.get("strategy") == "momentum":          # each position is sold by the rules it was bought with
            go, why = mom.should_exit(sym, bars[sym], rec.get("entry_date", today), bars, rebalance)
        else:
            go, why = strat.should_exit(bars[sym], rec.get("entry_date", today))
        print(f"[edgar] {sym}: {'EXIT → ' if go else ''}{why}")
        if go:
            rec["exit_reason"] = "MOMENTUM" if rec.get("strategy") == "momentum" else ("TIME" if why.startswith("time") else "MA10")
            exiting.add(sym)
            if cfg.LIVE:
                try:
                    b.place_exit(sym, int(qty))
                    print(f"[edgar] → SELL {int(qty)} {sym} at tomorrow's open")
                except Exception as e:
                    journal.log_error(f"exit {sym}: {e}")

    # 2) entries
    capital = b.capital_usd()
    if capital <= 0:
        b.ib.sleep(3)                      # account values can arrive a moment after connecting
        capital = b.capital_usd()
    if capital <= 0:
        vals = [(v.tag, v.currency, v.value) for v in b.ib.accountValues(b.acct) if v.tag in ("NetLiquidation", "ExchangeRate", "AvailableFunds", "TotalCashBalance")]
        print(f"[edgar] capital reads as 0 — no entries. account values: {vals}")
        journal.log_error("Edgar capital is 0 — fund the Edgar account")
        return True
    if cfg.FLOOR_USD and capital < cfg.FLOOR_USD:      # hard floor (RODEO): the lid on how much may be lost
        msg = f"floor reached: capital ${capital:,.0f} is below the floor ${cfg.FLOOR_USD:,.0f} — no new entries until you decide"
        print(f"[edgar] {msg}")
        journal.log_error(msg)
        if not state.get("floor_alerted"):
            notify.push("Edgar hat die Verlustgrenze erreicht", f"Kapital ${capital:,.0f} liegt unter der Grenze von ${cfg.FLOOR_USD:,.0f}. Er kauft nichts Neues mehr; offene Positionen verkauft er weiter nach Regel.", priority=5, tags=["rotating_light"])
            state["floor_alerted"] = True
        return True
    hwm = max(state.get("hwm", 0.0), capital)
    state["hwm"] = hwm
    if capital < hwm * (1 - cfg.MAX_DRAWDOWN_HALT):
        msg = f"drawdown halt: capital ${capital:,.0f} is {(1 - capital / hwm) * 100:.0f}% below its high ${hwm:,.0f} — no new entries"
        print(f"[edgar] {msg}")
        journal.log_error(msg)
        notify.push("Edgar pausiert neue Käufe", f"Das Kapital (${capital:,.0f}) liegt {(1 - capital / hwm) * 100:.0f} % unter seinem Höchststand (${hwm:,.0f}). Offene Positionen laufen weiter.", priority=4, tags=["warning"])
        return True

    held = (set(s for s in pos if s in cfg.MANAGED) | pending_buy) - exiting
    slots = max(0, min(cfg.MAX_OPEN - len(held), cfg.MAX_NEW_PER_DAY))
    blocked = held | exiting
    if momentum:
        ok, why_mkt = mom.market_ok(qqq)
        print(f"[edgar] {why_mkt}{'' if ok else ' → no new buys today'}")
        signals = mom.signals(bars, blocked) if ok else []
        if rebalance:
            state["mom_rebalance_week"] = mom.week_of(today)
    else:
        signals = sorted((sig for sig in (strat.scan(sym, df) for sym, df in bars.items() if sym not in blocked and sym in cfg.UNIVERSE) if sig), key=lambda s: (s.kind != "bb", s.rank))   # main rule first, then RSI dips
    print(f"[edgar] {len(signals)} setup(s) today: {', '.join(s.symbol + ('' if s.kind in ('bb', 'mom') else '(rsi)') for s in signals) or '—'} · {slots} free slot(s) · capital ${capital:,.0f}")
    cash = b.cash_usd()
    placed = 0
    for s in signals:                       # deepest setup first; a stock too expensive for one slot does not use up the slot
        if placed >= slots:
            break
        slot = capital / cfg.MAX_OPEN
        if cash < 0.5 * slot:                # same rule as the labs: no mini positions — wait until a sale has freed the cash
            print(f"[edgar] only ${max(cash, 0):,.0f} free cash, less than half a slot (${slot:,.0f}) — no more buys today, the slot waits for cash")
            break
        qty = math.floor(min(slot, cash) / s.limit)
        if qty < 1 or qty * s.limit < 0.5 * slot:
            print(f"[edgar] {s.symbol}: ${s.limit:,.0f} per share does not fit a slot of ${min(slot, cash):,.0f} sensibly — skip")
            continue
        cash -= qty * s.limit
        placed += 1
        sig_dict = {
            "ts": datetime.utcnow().isoformat(), "symbol": s.symbol, "timeframe": "1d", "side": "LONG",
            "confidence": 0.7, "price": s.close, "sl": s.stop, "tp": None, "reasons": ["MOMENTUM" if s.kind == "mom" else "BB-BOUNCE" if s.kind == "bb" else "RSI2-DIP"] + s.reasons,
        }
        sig_id = journal.log_signal(sig_dict, dry_run=not cfg.LIVE)
        print(f"[edgar] SIGNAL {s.symbol} qty={qty} close={s.close} limit-on-open={s.limit} stop={s.stop}")
        st_pos[s.symbol] = {"signal_id": sig_id, "signal": sig_dict, "date": today, "strategy": "momentum" if s.kind == "mom" else "bounce"}
        if cfg.LIVE:
            try:
                b.place_entry(s, qty)
                print(f"[edgar] → BUY {qty} {s.symbol} at tomorrow's open (limit {s.limit})")
                notify.push(f"Edgar will kaufen: {s.symbol}", f"{qty} Stück zur nächsten Börsenöffnung, höchstens ${s.limit:,.2f} pro Stück.", priority=2, tags=["hourglass_flowing_sand"])
            except Exception as e:
                journal.log_error(f"order {s.symbol}: {e}")
                notify.push(f"Edgar: Kauf von {s.symbol} abgelehnt", str(e)[:300], priority=4, tags=["warning"])
                st_pos.pop(s.symbol, None)
    return True


def snapshot(b: Broker) -> None:
    try:
        pos = b.positions()
        vals = b.ib.accountValues(b.acct)
        rate = b._usd_per_base(vals)                  # everything on the dashboard is in USD
        def base(tag):
            return next((float(v.value) for v in vals if v.tag == tag and v.currency not in ("",)), 0.0)
        nav = base("NetLiquidation") * rate
        cash = base("TotalCashValue") * rate
        try:                                           # open profit of Edgar's stocks, straight from the positions (USD)
            unreal = sum(float(i.unrealizedPNL or 0) for i in b.ib.portfolio(b.acct)
                         if i.contract.secType == "STK" and i.contract.symbol in cfg.MANAGED and i.unrealizedPNL == i.unrealizedPNL)
        except Exception:
            unreal = 0.0
        journal.snapshot_equity(nav=round(nav, 2), cash=round(cash, 2), unrealized=round(unreal, 2),
                                open_positions=len([s for s in pos if s in cfg.MANAGED]), dry_run=not cfg.LIVE)
    except Exception as e:
        print(f"[edgar] snapshot: {e}")
