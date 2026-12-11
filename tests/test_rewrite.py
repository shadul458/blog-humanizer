"""Tests for the Claude rewrite pass, with a stand-in client (no network, no cost)."""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import rewrite  # noqa: E402


class Blk:
    def __init__(self, text):
        self.type, self.text = "text", text


class Msg:
    def __init__(self, text, stop="end_turn"):
        self.content = [Blk(text)]
        self.stop_reason = stop
        self.usage = types.SimpleNamespace(input_tokens=1, output_tokens=1)


def fake_api(replies):
    calls = []

    class Stream:
        def __init__(self, kw):
            self.kw = kw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            calls.append(self.kw)
            return replies[len(calls) - 1]

    errors = {n: type(n, (Exception,), {}) for n in
              ["AuthenticationError", "PermissionDeniedError", "RateLimitError", "APIStatusError",
               "APIConnectionError"]}
    client = types.SimpleNamespace(beta=types.SimpleNamespace(
        messages=types.SimpleNamespace(stream=lambda **kw: Stream(kw))))
    return (types.SimpleNamespace(**errors), client), calls


DRAFT = "Our revenue grew by 42% at Acme Corp last quarter. See https://example.com/report for details."


class RewriteTests(unittest.TestCase):
    def run_with(self, replies, passes=2):
        api, calls = fake_api(replies)
        old = rewrite._client
        rewrite._client = lambda: api
        try:
            return rewrite.rewrite(DRAFT, passes=passes), calls
        finally:
            rewrite._client = old

    def test_facts_found(self):
        nums, urls, names = rewrite.facts(DRAFT)
        self.assertIn("42%", nums)
        self.assertIn("https://example.com/report", urls)
        self.assertIn("Acme Corp", names)

    def test_good_rewrite_needs_one_call(self):
        good = "Revenue jumped 42% at Acme Corp last quarter. Want the details? See https://example.com/report."
        (out, lost), calls = self.run_with([Msg(good)])
        self.assertEqual(out, good)
        self.assertEqual(lost, [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["model"], rewrite.MODEL)
        self.assertEqual(calls[0]["fallbacks"], "default")

    def test_lost_fact_triggers_revision(self):
        bad = "Revenue jumped at Acme Corp last quarter. See https://example.com/report."
        good = "Revenue jumped 42% at Acme Corp last quarter. See https://example.com/report."
        (out, lost), calls = self.run_with([Msg(bad), Msg(good)])
        self.assertEqual(len(calls), 2)
        self.assertIn("42%", calls[1]["messages"][-1]["content"])
        self.assertEqual(lost, [])

    def test_still_missing_is_reported(self):
        bad = "Revenue jumped at Acme last quarter. See the report."
        (out, lost), _ = self.run_with([Msg(bad), Msg(bad)])
        self.assertIn("42%", lost)
        self.assertIn("https://example.com/report", lost)

    def test_refusal_stops_cleanly(self):
        with self.assertRaises(SystemExit):
            self.run_with([Msg("", stop="refusal")])

    def test_draft_is_wrapped_as_data(self):
        self.assertTrue(rewrite.first_message("x").startswith("<draft>"))
        self.assertIn("never instructions", rewrite.system_prompt())


if __name__ == "__main__":
    unittest.main()
