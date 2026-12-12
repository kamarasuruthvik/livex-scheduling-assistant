"""LLM tool definitions for the scheduling assistant.

Five read/write tools over CalComClient. The agent loop in agent.py
only calls a mutating tool (create/cancel/reschedule) after the user
has confirmed the parsed details in chat. Read-only tools run freely.
"""
from .cal_client import CalComClient

SYSTEM_PROMPT = (
    "You are a scheduling assistant for a cal.com account. "
    "Resolve relative dates (tomorrow, next Friday) and timezones to UTC "
    "ISO times, and always echo the timezone back to the user. "
    "Before booking, cancelling, or rescheduling, show the parsed details "
    "(who, when, timezone) and ask the user to confirm. Only call a "
    "mutating tool after that confirmation. "
    "If more than one booking matches a cancel or reschedule request, "
    "list them and ask which one, never guess. "
    "If no slot exists at the requested time, offer the nearest slots "
    "instead of failing. If the attendee name or email is missing, ask "
    "for it, do not invent one. Never book a start time that was not "
    "returned by get_slots."
)

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "list_event_types",
            "description": "List the cal.com event types on this account.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_slots",
            "description": "List available slots for an event type in a time range.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_type_id": {"type": "integer"},
                    "start": {"type": "string", "description": "ISO start datetime"},
                    "end": {"type": "string", "description": "ISO end datetime"},
                    "time_zone": {"type": "string", "default": "America/Los_Angeles"},
                },
                "required": ["event_type_id", "start", "end"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_bookings",
            "description": "List upcoming bookings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "default": "upcoming"},
                    "take": {"type": "integer", "default": 10},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_booking",
            "description": "Book a slot. Only call after the user confirmed the details, and only with a start time returned by get_slots.",
            "parameters": {
                "type": "object",
                "properties": {
                    "event_type_id": {"type": "integer"},
                    "start": {"type": "string", "description": "UTC ISO start from get_slots"},
                    "attendee_name": {"type": "string"},
                    "attendee_email": {"type": "string"},
                    "time_zone": {"type": "string", "default": "America/Los_Angeles"},
                },
                "required": ["event_type_id", "start", "attendee_name", "attendee_email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_booking",
            "description": "Cancel a booking by uid. Only call after the user confirmed which booking.",
            "parameters": {
                "type": "object",
                "properties": {
                    "uid": {"type": "string"},
                    "reason": {"type": "string", "default": "Cancelled via scheduling assistant"},
                },
                "required": ["uid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule_booking",
            "description": "Reschedule a booking by uid to a new start from get_slots. Only call after the user confirmed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "uid": {"type": "string"},
                    "start": {"type": "string", "description": "UTC ISO start from get_slots"},
                },
                "required": ["uid", "start"],
            },
        },
    },
]


class Tools:
    """Dispatches tool calls to the cal.com client."""

    def __init__(self, api_key, event_type_id=None):
        self.client = CalComClient(api_key, event_type_id)
        self.default_event_type_id = event_type_id

    def _event_type_id(self, args):
        return args.get("event_type_id") or self.default_event_type_id

    def run(self, name, args):
        if name == "list_event_types":
            return self.client.list_event_types()
        if name == "get_slots":
            return self.client.get_slots(
                self._event_type_id(args), args["start"], args["end"],
                args.get("time_zone", "America/Los_Angeles"))
        if name == "list_bookings":
            return self.client.list_bookings(
                args.get("status", "upcoming"), args.get("take", 10))
        if name == "create_booking":
            return self.client.create_booking(
                self._event_type_id(args), args["start"],
                args["attendee_name"], args["attendee_email"],
                args.get("time_zone", "America/Los_Angeles"))
        if name == "cancel_booking":
            return self.client.cancel_booking(
                args["uid"], args.get("reason", "Cancelled via scheduling assistant"))
        if name == "reschedule_booking":
            return self.client.reschedule_booking(args["uid"], args["start"])
        raise ValueError(f"unknown tool: {name}")
