"""
EDGAR BOUNCE · main loop

  ~/edgar-venv/bin/python run_swing.py          # runs forever (every 15 min)
  ~/edgar-venv/bin/python run_swing.py --once   # one full cycle now (for testing)

Needs IB Gateway running and logged in with the Edgar user.
"""
from __future__ import annotations
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import swing_config as cfg
import journal
from ibkr_swing import Broker, load_state, save_state, reconcile, daily_cycle, snapshot, last_session

NY = ZoneInfo("America/New_York")


def in_window(now: datetime) -> bool:
    """Any time except the US session (09:15–16:20 ET on weekdays): orders are queued for the next open."""
    if now.weekday() >= 5:
        return True
    t = (now.hour, now.minute)
    return not ((9, 15) <= t < cfg.RUN_AFTER_ET)


def tick(b: Broker, force: bool = False) -> None:
    state = load_state()
    b.connect()
    mode = "ibkr-swing" if cfg.LIVE else "ibkr-swing-dry"
    journal.heartbeat(mode=mode, universe=cfg.UNIVERSE, version=cfg.VERSION, last_scan=datetime.utcnow().isoformat())
    reconcile(b, state)
    now = datetime.now(NY)
    session = last_session()
    if force or (in_window(now) and state.get("last_cycle") != session):
        print(f"\n[edgar] ═══ daily cycle for session {session} ═══")
        if daily_cycle(b, state):
            snapshot(b)
            journal.clear_error()
            state["last_cycle"] = session
            state["last_snapshot"] = time.time()
    if time.time() - float(state.get("last_snapshot") or 0) > 55 * 60:   # hourly equity point for the dashboard
        snapshot(b)
        state["last_snapshot"] = time.time()
    save_state(state)


def main() -> None:
    print(f"[edgar] BOUNCE {cfg.VERSION} · account {cfg.IBKR_ACCOUNT or '?'} · {'LIVE' if cfg.LIVE else 'DRY-RUN'} · universe {', '.join(cfg.UNIVERSE)}")
    b = Broker()
    if "--once" in sys.argv:
        tick(b, force=True)
        return
    failed = False
    while True:
        try:
            tick(b)
            if failed:                      # connection is back → remove the warning from the dashboard
                journal.clear_error()
                failed = False
        except Exception as e:
            failed = True
            print(f"[edgar] error: {e}")
            try:
                journal.log_error(f"swing: {e}")
            except Exception:
                pass
            try:
                b.ib.disconnect()
            except Exception:
                pass
        try:
            b.ib.sleep(cfg.LOOP_MINUTES * 60) if b.ib.isConnected() else time.sleep(cfg.LOOP_MINUTES * 60)
        except Exception as e:              # gateway restarted during the pause (every night) → reconnect on the next loop
            print(f"[edgar] connection dropped while waiting: {e}")
            time.sleep(60)


if __name__ == "__main__":
    main()
