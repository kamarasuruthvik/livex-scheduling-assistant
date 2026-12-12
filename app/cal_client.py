"""Thin wrapper around the cal.com API v2.

Every v2 request needs a ``cal-api-version`` header, and the value
differs by endpoint family: bookings use 2024-08-13, event-types
only answers on 2024-06-14, and /slots requires 2024-09-04
(verified against the live API on Dec 12, 2026). A wrong or
missing value silently selects an older contract or returns 404.
/slots also takes
``start``/``end`` query params, not ``startTime``/``endTime``.
Auth is ``Authorization: Bearer <key>``, keys start with ``cal_``.
Base URL: https://api.cal.com/v2. Rate limit: 120 req/min per key.

Stdlib only, so the cal.com part runs with no extra installs.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://api.cal.com/v2"
API_VERSION = "2024-08-13"
EVENT_TYPES_API_VERSION = "2024-06-14"
SLOTS_API_VERSION = "2024-09-04"


class CalComError(Exception):
    pass


class CalComClient:
    def __init__(self, api_key, event_type_id=None):
        if not api_key:
            raise ValueError("CAL_API_KEY is required")
        self.api_key = api_key
        self.event_type_id = event_type_id

    def _request(self, method, path, body=None, params=None,
                 api_version=API_VERSION):
        url = BASE_URL + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", "Bearer " + self.api_key)
        req.add_header("cal-api-version", api_version)
        # api.cal.com sits behind a bot filter that 403s the default
        # Python-urllib user agent. Identify the app instead.
        req.add_header("User-Agent", "livex-scheduling-assistant/1.0")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            raise CalComError(f"{method} {path} -> HTTP {e.code}: {detail}") from e

    def list_event_types(self):
        return self._request(
            "GET", "/event-types", api_version=EVENT_TYPES_API_VERSION)

    def get_slots(self, event_type_id, start, end, time_zone="America/Los_Angeles"):
        """start/end are UTC ISO datetimes (or dates). Raw v2 payload.

        The 2024-09-04 slots contract takes ``start``/``end`` params;
        the older ``startTime``/``endTime`` names are not read.
        """
        return self._request(
            "GET",
            "/slots",
            params={
                "eventTypeId": event_type_id,
                "start": start,
                "end": end,
                "timeZone": time_zone,
            },
            api_version=SLOTS_API_VERSION,
        )

    def list_bookings(self, status="upcoming", take=10):
        return self._request(
            "GET", "/bookings", params={"status": status, "take": take}
        )

    def get_booking(self, uid):
        return self._request("GET", f"/bookings/{uid}")

    def create_booking(self, event_type_id, start, attendee_name,
                       attendee_email, time_zone="America/Los_Angeles"):
        """start must be a UTC ISO time returned by /slots. Never invent one."""
        return self._request("POST", "/bookings", body={
            "start": start,
            "eventTypeId": event_type_id,
            "attendee": {
                "name": attendee_name,
                "email": attendee_email,
                "timeZone": time_zone,
            },
        })

    def cancel_booking(self, uid, reason="Cancelled via scheduling assistant"):
        return self._request(
            "POST", f"/bookings/{uid}/cancel",
            body={"cancellationReason": reason},
        )

    def reschedule_booking(self, uid, start):
        """Preserves the booking; the old uid is cancelled by cal.com.
        Cannot reschedule cancelled/rejected/awaiting-host bookings:
        create a new booking instead in that case."""
        return self._request(
            "POST", f"/bookings/{uid}/reschedule", body={"start": start}
        )
