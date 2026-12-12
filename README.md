# Conversational scheduling assistant

A Python chatbot that manages a cal.com account through conversation:
check available slots, book, list upcoming bookings, cancel, and
reschedule, with a small interactive web UI. Built for the LiveX AI
Backend Software Engineer take-home.

## What it does

- Natural-language scheduling over the cal.com API v2, driven by an
  LLM tool-calling loop (OpenAI or Anthropic, switchable by env var).
- Confirmation first: before any booking, cancel, or reschedule, the
  assistant echoes the parsed details (who, when, timezone) and waits
  for the user to confirm. Read-only lookups run immediately.
- It never books a start time that was not returned by `/slots`. If
  the requested time is unavailable, it offers the nearest real slots
  instead of inventing one.
- Ambiguous requests (for example, two bookings that match a cancel)
  list the candidates and ask which one, rather than guessing.
- The UI shows which tools the assistant called under each reply, so
  the reasoning is visible, not just the final answer.

## Setup

1. cal.com: create a free account, add one event type (for example
   30 minutes) with availability set, then go to
   Settings > Developer > API Keys and copy the key (`cal_live_...`).
2. `cp .env.example .env` and fill in `CAL_API_KEY`,
   `CAL_EVENT_TYPE_ID`, and your LLM key (`OPENAI_API_KEY`, or
   `ANTHROPIC_API_KEY` with `LLM_PROVIDER=anthropic`). Set `TIMEZONE`
   to your IANA timezone.
3. `pip install -r requirements.txt`
4. Prove the cal.com layer first, before any LLM code:
   `python3 scripts_smoke_test.py`
   It lists your event types and, if `CAL_EVENT_TYPE_ID` is set, the
   slots available tomorrow.
5. `uvicorn app.server:app --reload`, then open http://127.0.0.1:8000

## Design decisions

- cal.com API v2, base `https://api.cal.com/v2`, auth via
  `Authorization: Bearer <key>`. Every request sends a
  `cal-api-version` header, and the value differs by endpoint family:
  event types only answer on `2024-06-14`, bookings use `2024-08-13`,
  and `/slots` requires `2024-09-04` with `start`/`end` query
  parameters. A wrong version returns 404 or silently selects an
  older contract, so the client pins each family's version
  explicitly. The API also sits behind a bot filter that rejects
  Python's default user agent, so the client sends its own.
- `app/cal_client.py` is standard-library only, so the cal.com layer
  runs with no installs and is easy to test in isolation.
- The system prompt injects today's date and the configured timezone,
  so relative dates ("tomorrow", "next Friday") resolve correctly.
- cal.com errors (slot taken, booking already cancelled) are returned
  to the model as tool results so the assistant can explain and
  recover, instead of crashing the chat.
- Switching providers does not require editing the model name: if
  `LLM_MODEL` clearly belongs to the other provider, the code falls
  back to that provider's default model.
- Any OpenAI-compatible endpoint works via `OPENAI_BASE_URL`. The
  demo runs on Gemini's compatible endpoint with a free Google AI
  Studio key. Two quirks handled there: Gemini attaches a thought
  signature to each tool call that must be echoed back verbatim on
  the next round, and free-tier rate limits are met with backoff and
  retry instead of failing the chat.

## Tests

`python3 -m unittest discover tests` runs mocked unit tests (no
network, no real key): the per-endpoint version headers, the slots
parameter contract, cancel/reschedule payloads, and the agent's
model/provider handling.

## Limits

- Reschedule cannot move cancelled, rejected, or awaiting-host
  bookings; cal.com requires creating a new booking in that case.
- One event type is configured via `CAL_EVENT_TYPE_ID`; the assistant
  can list other event types but books into the configured one unless
  told otherwise.

## Files

- `app/cal_client.py`: cal.com API v2 client (slots, list, create,
  cancel, reschedule)
- `app/tools.py`: LLM tool definitions and dispatch
- `app/agent.py`: LLM tool loop with confirmation-first prompting
- `app/server.py`: FastAPI app and chat endpoint
- `static/index.html`: single-page chat UI
- `scripts_smoke_test.py`: live cal.com check without the LLM layer
- `tests/`: mocked unit tests
