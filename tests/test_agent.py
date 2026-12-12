"""Mocked tests for the agent layer. No network, no real keys."""
import os
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.agent import Agent, anthropic_tools, resolve_model, system_prompt


class TestAgentHelpers(unittest.TestCase):
    def test_system_prompt_includes_today(self):
        now = datetime(2026, 12, 10, 9, 0, tzinfo=ZoneInfo("America/New_York"))
        with patch.dict(os.environ, {"TIMEZONE": "America/New_York"}):
            prompt = system_prompt(now)
        self.assertIn("Thursday, 2026-12-10", prompt)
        self.assertIn("America/New_York", prompt)

    def test_anthropic_tools_shape(self):
        tools = anthropic_tools()
        self.assertEqual(len(tools), 6)
        for tool in tools:
            self.assertIn("name", tool)
            self.assertIn("input_schema", tool)
            self.assertNotIn("function", tool)

    def test_resolve_model_ignores_other_providers_model(self):
        # .env.example ships gpt-4o-mini; switching provider alone
        # must not send that name to Anthropic (or vice versa).
        with patch.dict(os.environ, {"LLM_MODEL": "gpt-4o-mini"}):
            self.assertEqual(resolve_model("openai"), "gpt-4o-mini")
            self.assertTrue(resolve_model("anthropic").startswith("claude"))
        with patch.dict(os.environ, {"LLM_MODEL": "claude-sonnet-4-5"}):
            self.assertEqual(resolve_model("anthropic"), "claude-sonnet-4-5")
            self.assertTrue(resolve_model("openai").startswith("gpt-"))

    def test_tool_errors_are_returned_not_raised(self):
        agent = Agent("cal_test_123", event_type_id=7)
        result = agent._run_tool("no_such_tool", {})
        self.assertIn("error", result)

    def test_anthropic_loop_runs_tool_then_answers(self):
        agent = Agent("cal_test_123", event_type_id=7)
        agent.provider = "anthropic"
        tool_block = SimpleNamespace(
            type="tool_use", id="toolu_1", name="list_bookings", input={})
        text_block = SimpleNamespace(type="text", text="You have no bookings.")
        responses = [
            SimpleNamespace(content=[tool_block]),
            SimpleNamespace(content=[text_block]),
        ]
        fake_client = MagicMock()
        fake_client.messages.create.side_effect = responses
        fake_module = SimpleNamespace(Anthropic=lambda api_key: fake_client)
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}), \
                patch.dict(sys.modules, {"anthropic": fake_module}), \
                patch.object(agent.tools, "run", return_value={"data": []}):
            reply, calls = agent.chat("Show my bookings")
        self.assertEqual(reply, "You have no bookings.")
        self.assertEqual(calls, [{"tool": "list_bookings", "args": {}}])


if __name__ == "__main__":
    unittest.main()
