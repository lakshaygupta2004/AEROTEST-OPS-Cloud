"""Provider configuration regressions; synthetic responses and isolated storage only."""
import json
import os
import threading
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch

import httpx
from openai import APIConnectionError, AuthenticationError
import test_live as fixtures
from backend import db, intelligence as ai, pipeline


class ProviderConfiguration(unittest.TestCase):
    setUp = fixtures.Live.setUp
    call = fixtures.Live.call

    def response(self, content=None, usage=True):
        return Obj(model="fixture", choices=[Obj(message=Obj(
            content=json.dumps(fixtures.STORY) if content is None else content))],
            usage=Obj(prompt_tokens=10, completion_tokens=20, total_tokens=30) if usage else None)

    def provider(self, prices="{}", **settings):
        self.enterContext(patch.dict(os.environ, OPENAI_MODEL_PRIMARY="fixture",
            OPENAI_MODEL_FAST="", AEROTEST_DEFAULT_TOKEN_BUDGET="50000",
            AEROTEST_PRICES=prices, **settings))
        client = self.enterContext(patch.object(ai, "client"))
        create = client.return_value.chat.completions.create
        create.return_value = self.response()
        return create

    def ask(self):
        return ai.ask(self.r, "agent01", "Derive a synthetic story.", fixtures.STORY, ai.Story)

    def test_original_named_pricing_completes_agent01(self):
        self.provider('{"fixture":{"input":0.15,"output":0.60}}')
        pipeline.perform(self.r, 1, {}, threading.Event())
        saved = db.read(self.r["run_id"])
        self.assertEqual(saved["story"]["revision"], 1)
        self.assertEqual(saved["story"]["body"], fixtures.STORY)
        self.assertEqual(saved["usage"][0]["total"], 30)
        self.assertAlmostEqual(saved["usage"][0]["estimated_usd"], 0.0000135)
        self.assertEqual(saved["usage"][0]["pricing_status"], "estimated")

    def test_legacy_positional_prices_still_work(self):
        self.provider('{"fixture":[1,2]}')
        self.ask()
        self.assertAlmostEqual(self.r["usage"][0]["estimated_usd"], .00005)

    def test_unknown_and_invalid_prices_never_discard_generation_or_usage(self):
        self.provider()
        values = ['{}', '{', '[]', 'null', '{"fixture":{}}', '{"fixture":[1]}',
                  '{"fixture":{"input":1}}', '{"fixture":[-1,2]}',
                  '{"fixture":[true,2]}', '{"fixture":["1",2]}',
                  '{"fixture":[NaN,2]}', '{"fixture":[1,Infinity]}']
        for raw in values:
            with self.subTest(prices=raw), patch.dict(os.environ, AEROTEST_PRICES=raw):
                self.assertEqual(self.ask(), fixtures.STORY)
                row = self.r["usage"][-1]
                self.assertNotIn("estimated_usd", row)
                self.assertEqual(row["pricing_status"], "unavailable")
                self.assertTrue(row["pricing_reason"])
        self.assertEqual(len(self.r["usage"]), len(values))
        self.assertEqual(self.r["agents"]["agent01"]["tokens"], len(values)*30)

    def test_invalid_budget_is_actionable_before_provider_call(self):
        create = self.provider()
        for budget in ("", "abc", "0", "-10", "1.5"):
            with self.subTest(budget=budget), patch.dict(os.environ, AEROTEST_DEFAULT_TOKEN_BUDGET=budget):
                with self.assertRaisesRegex(db.Problem, "positive integer"):
                    self.ask()
        create.assert_not_called()

    def test_missing_usage_state_blocks_without_arbitrary_defaults(self):
        create = self.provider()
        del self.r["usage"]
        with self.assertRaisesRegex(db.Problem, "usage"):
            self.ask()
        create.assert_not_called()

    def test_fast_model_is_explicit_and_primary_is_fallback(self):
        create = self.provider()
        create.return_value = self.response('{"content":"Synthetic answer"}')
        for fast, expected in (("fast-fixture", "fast-fixture"), ("", "fixture")):
            with patch.dict(os.environ, OPENAI_MODEL_FAST=fast):
                ai.ask(self.r, "copilot", "Answer.", "Synthetic", ai.Reply)
                self.assertEqual(create.call_args.kwargs["model"], expected)
        with patch.dict(os.environ, OPENAI_MODEL_FAST="fast-fixture"):
            create.return_value = self.response()
            self.ask()
            self.assertEqual(create.call_args.kwargs["model"], "fixture")

    def test_malformed_response_retains_billing_without_echoing_content(self):
        create = self.provider()
        for content in ('not-json-private-prompt', '{"title":"private-prompt"}'):
            create.return_value = self.response(content)
            with self.assertRaises(db.Problem) as result:
                self.ask()
            self.assertIn("structured", str(result.exception))
            self.assertNotIn("private-prompt", str(result.exception))
        self.assertEqual(len(db.read(self.r["run_id"])["usage"]), 2)
        self.assertEqual(self.r["story"]["revision"], 0)

    def test_provider_authentication_error_omits_remote_payload(self):
        create = self.provider()
        response = httpx.Response(401, request=httpx.Request("POST", "https://example.invalid"))
        create.side_effect = AuthenticationError("private-provider-body", response=response, body=None)
        with self.assertRaises(db.Problem) as result:
            self.ask()
        self.assertIn("authentication", str(result.exception).lower())
        self.assertNotIn("private-provider-body", str(result.exception))
        self.assertEqual(create.call_count, 1)

    def test_connection_failure_retries_boundedly_and_safely(self):
        create = self.provider()
        create.side_effect = APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))
        with patch.object(ai.time, "sleep"), self.assertRaisesRegex(db.Problem, "connection or rate limit"):
            self.ask()
        self.assertEqual(create.call_count, 2)

    def test_invalid_model_is_blocked_before_call(self):
        create = self.provider()
        for model in ("", "invalid model", "invalid\nmodel"):
            with self.subTest(model=model), patch.dict(os.environ, OPENAI_MODEL_PRIMARY=model):
                with self.assertRaisesRegex(db.Problem, "model name"):
                    self.ask()
        create.assert_not_called()

    def test_zero_rates_are_explicit_estimates_not_unknown_cost(self):
        self.provider('{"fixture":{"input":0,"output":0}}')
        self.ask()
        self.assertEqual(self.r["usage"][0]["estimated_usd"], 0)
        self.assertEqual(self.r["usage"][0]["pricing_status"], "estimated")

    def test_missing_usage_is_not_reported_as_success(self):
        create = self.provider()
        create.return_value = self.response(usage=False)
        with self.assertRaisesRegex(db.Problem, "usage"):
            self.ask()
        self.assertEqual(self.r["usage"], [])

    def test_empty_choices_are_reported_after_usage_persistence(self):
        create = self.provider()
        create.return_value.choices = []
        with self.assertRaisesRegex(db.Problem, "structured"):
            self.ask()
        self.assertEqual(len(db.read(self.r["run_id"])["usage"]), 1)
