"""
Push alerts to Leon's phone via ntfy (https://ntfy.sh — free app for iPhone/Android).

  .env:  NTFY_TOPIC=<a long random name only you know>     # no topic → alerts are simply off
         NTFY_SERVER=https://ntfy.sh                        # optional, for a self-hosted server

Anyone who knows the topic name can read the alerts, so treat it like a password
and never write account numbers or keys into a message.
Sending never raises: a failed alert must not stop a bot.

  python notify.py "Test"      # send a test alert
"""
from __future__ import annotations
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

TOPIC = os.getenv("NTFY_TOPIC", "").strip()
SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh").strip().rstrip("/")


def enabled() -> bool:
    return bool(TOPIC)


def push(title: str, message: str = "", priority: int = 3, tags: list[str] | None = None) -> bool:
    """priority 1 (silent) … 3 (normal) … 5 (urgent, rings through). Returns True if delivered."""
    if not TOPIC:
        return False
    try:
        import requests
        r = requests.post(SERVER, json={"topic": TOPIC, "title": title[:120], "message": (message or title)[:900],
                                        "priority": max(1, min(5, priority)), "tags": tags or []}, timeout=8)
        return r.ok
    except Exception as e:
        print(f"[notify] not sent: {e}", flush=True)
        return False


if __name__ == "__main__":
    if not enabled():
        print("NTFY_TOPIC missing in .env"); sys.exit(1)
    ok = push("OREN · Test", " ".join(sys.argv[1:]) or "Alarme sind eingerichtet.", tags=["white_check_mark"])
    print("sent" if ok else "failed")
