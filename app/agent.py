"""LLM tool loop. Provider is pluggable via env, so no key is hard-coded.

Set LLM_PROVIDER=openai (default) with OPENAI_API_KEY, or
LLM_PROVIDER=anthropic with ANTHROPIC_API_KEY. Both SDKs are optional
installs; only the one you pick is needed.
"""
import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .tools import SYSTEM_PROMPT, TOOL_DEFINITIONS, Tools

MAX_TOOL_ROUNDS = 8

DEFAULT_MODELS = {"openai": "gpt-4o-mini", "anthropic": "claude-sonnet-4-5"}


def resolve_model(provider):
    """LLM_MODEL, unless it clearly belongs to the other provider.

    .env.example ships LLM_MODEL=gpt-4o-mini, so switching
    LLM_PROVIDER to anthropic without also editing the model would
    send an OpenAI model name to Anthropic and fail the first call.
    """
    model = os.environ.get("LLM_MODEL", "").strip()
    if not model:
        return DEFAULT_MODELS[provider]
    if provider == "anthropic" and model.startswith(("gpt-", "o1", "o3", "o4")):
        return DEFAULT_MODELS[provider]
    if provider == "openai" and model.startswith("claude"):
        return DEFAULT_MODELS[provider]
    return model


def system_prompt(now=None):
    """SYSTEM_PROMPT plus today's date, so relative dates resolve.

    Without this the model guesses the current date and "tomorrow" /
    "next Friday" land on the wrong day.
    """
    tz_name = os.environ.get("TIMEZONE", "America/Los_Angeles")
    now = now or datetime.now(ZoneInfo(tz_name))
    return (
        SYSTEM_PROMPT
        + f" Today is {now:%A, %Y-%m-%d} and the current time is "
        f"{now:%H:%M} in {tz_name}. Resolve every relative date "
        f"against that, and use {tz_name} unless the user names "
        "another timezone."
    )


def anthropic_tools():
    """Convert the OpenAI-style tool definitions to Anthropic's shape."""
    return [
        {
            "name": t["function"]["name"],
            "description": t["function"]["description"],
            "input_schema": t["function"]["parameters"],
        }
        for t in TOOL_DEFINITIONS
    ]


class Agent:
    def __init__(self, api_key, event_type_id=None):
        self.tools = Tools(api_key, event_type_id)
        self.provider = os.environ.get("LLM_PROVIDER", "openai").lower()
        self.system = system_prompt()
        self.history = [{"role": "system", "content": self.system}]
        self._anthropic_history = []

    def _run_tool(self, name, args):
        """Return tool errors to the model instead of crashing the chat.

        A cal.com 4xx (slot taken, booking already cancelled) is
        something the assistant should explain and recover from.
        """
        try:
            return self.tools.run(name, args)
        except Exception as exc:  # noqa: BLE001 - surfaced to the model
            return {"error": str(exc)}

    def _create_with_retry(self, client):
        """One chat completion, backing off on rate limits.

        Free-tier LLM keys (e.g. Gemini) cap requests per minute,
        and a tool loop spends several calls per user message, so a
        429 mid-conversation is normal, not fatal. Wait and retry
        instead of failing the chat.
        """
        from openai import RateLimitError

        delay = 15
        for attempt in range(5):
            try:
                return client.chat.completions.create(
                    model=resolve_model("openai"),
                    messages=self.history,
                    tools=TOOL_DEFINITIONS,
                )
            except RateLimitError:
                if attempt == 4:
                    raise
                time.sleep(delay)
                delay *= 2

    def _chat_openai(self, user_text):
        from openai import OpenAI

        # OPENAI_BASE_URL lets any OpenAI-compatible endpoint serve as
        # the provider (e.g. Gemini's compatibility layer) with the
        # same tool-calling loop. Unset means api.openai.com.
        kwargs = {"api_key": os.environ["OPENAI_API_KEY"]}
        base_url = os.environ.get("OPENAI_BASE_URL", "").strip()
        if base_url:
            kwargs["base_url"] = base_url
        client = OpenAI(**kwargs)
        self.history.append({"role": "user", "content": user_text})
        tool_calls_made = []
        for _ in range(MAX_TOOL_ROUNDS):
            msg = self._create_with_retry(client).choices[0].message
            entry = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                entry["tool_calls"] = []
                for c in msg.tool_calls:
                    call_entry = {
                        "id": c.id, "type": "function",
                        "function": {"name": c.function.name,
                                     "arguments": c.function.arguments or "{}"},
                    }
                    # Gemini's OpenAI-compatible endpoint attaches a
                    # thought_signature in extra_content and rejects
                    # the next round (HTTP 400) if it is not echoed
                    # back verbatim. Preserve it when present; plain
                    # OpenAI responses simply do not carry the field.
                    extra = getattr(c, "extra_content", None)
                    if extra:
                        call_entry["extra_content"] = extra
                    entry["tool_calls"].append(call_entry)
            self.history.append(entry)
            if not msg.tool_calls:
                return msg.content or "", tool_calls_made
            for call in msg.tool_calls:
                args = json.loads(call.function.arguments or "{}")
                result = self._run_tool(call.function.name, args)
                tool_calls_made.append({"tool": call.function.name, "args": args})
                self.history.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, default=str),
                })
        return "I stopped after too many tool calls. Try a simpler request.", tool_calls_made

    def _chat_anthropic(self, user_text):
        from anthropic import Anthropic

        client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        self._anthropic_history.append({"role": "user", "content": user_text})
        tool_calls_made = []
        for _ in range(MAX_TOOL_ROUNDS):
            resp = client.messages.create(
                model=resolve_model("anthropic"),
                max_tokens=1024,
                system=self.system,
                tools=anthropic_tools(),
                messages=self._anthropic_history,
            )
            self._anthropic_history.append(
                {"role": "assistant", "content": resp.content})
            tool_uses = [b for b in resp.content if b.type == "tool_use"]
            if not tool_uses:
                text = "".join(b.text for b in resp.content if b.type == "text")
                return text, tool_calls_made
            results = []
            for block in tool_uses:
                args = dict(block.input or {})
                result = self._run_tool(block.name, args)
                tool_calls_made.append({"tool": block.name, "args": args})
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result, default=str),
                })
            self._anthropic_history.append({"role": "user", "content": results})
        return "I stopped after too many tool calls. Try a simpler request.", tool_calls_made

    def chat(self, user_text):
        """Returns (reply_text, tool_calls_made)."""
        if self.provider == "anthropic":
            return self._chat_anthropic(user_text)
        if self.provider == "openai":
            return self._chat_openai(user_text)
        raise ValueError(
            f"unknown LLM_PROVIDER {self.provider!r}; use 'openai' or 'anthropic'")
