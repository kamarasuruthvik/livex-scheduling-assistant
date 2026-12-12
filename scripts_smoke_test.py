"""Step 1 of the build order: prove cal.com works before any LLM code.

Usage:
  cp .env.example .env   # fill in CAL_API_KEY and CAL_EVENT_TYPE_ID
  python3 scripts_smoke_test.py
Exported environment variables take precedence over .env.
Lists event types (or slots for the given event type tomorrow).
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _load_dotenv_fallback():
    # Stdlib fallback so this runs before `pip install -r requirements.txt`.
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    _load_dotenv_fallback()

from app.cal_client import CalComClient

api_key = os.environ.get("CAL_API_KEY")
event_type_id = os.environ.get("CAL_EVENT_TYPE_ID")
if not api_key:
    raise SystemExit("Set CAL_API_KEY first (see .env.example)")
client = CalComClient(api_key, int(event_type_id) if event_type_id else None)
print("event types:", client.list_event_types())
if event_type_id:
    start = datetime.now(timezone.utc) + timedelta(days=1)
    end = start + timedelta(days=1)
    print("slots:", client.get_slots(
        int(event_type_id), start.isoformat(), end.isoformat()))
