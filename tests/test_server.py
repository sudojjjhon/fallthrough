import json
import os
import unittest
import urllib.error
import urllib.request

from support import FIXTURE, HELLO, UpstreamCase

from fallthrough.cache import Cache
from fallthrough.router import Router
from fallthrough.server import make_server


class ServerTest(UpstreamCase):
    def setUp(self):
        super().setUp()
        self.start()

    def start(self, token=None, **options):
        self.router = Router(self.catalog, **options)
        self.addCleanup(self.router.ledger.close)
        self.server = make_server(self.router, port=0, token=token)
        self.run_server(self.server)

    def call(self, path="/v1/chat/completions", body=None, **headers):
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.server.server_port}{path}",
            None if body is None else json.dumps(body).encode(),
            {"Content-Type": "application/json", **headers},
        )
        try:
            response = urllib.request.urlopen(request, timeout=5)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, response.headers, response.read()

    def ask(self, model="auto", **extra):
        status, headers, data = self.call(body={"model": model, "messages": HELLO, **extra})
        return status, headers["X-Fallthrough-Model"], data

    def test_falls_through_then_cools_down(self):
        self.upstream.statuses = {"claude-haiku-5-5": 529, "gemini-sulfur": 429}
        status, headers, _ = self.call(body={"messages": HELLO})
        self.assertEqual((status, headers["X-Fallthrough-Model"]), (200, "gemini-helium"))
        self.assertEqual(headers["X-Fallthrough-Skipped"], "claude-haiku-5-5: HTTP 529, gemini-sulfur: HTTP 429")
        self.ask()
        self.assertEqual(self.called(), ["claude-haiku-5-5", "gemini-sulfur", "gemini-helium", "gemini-helium"])

    def test_dropped_connection_falls_through(self):
        self.upstream.statuses = {"claude-haiku-5-5": "hang up"}
        self.assertEqual(self.ask()[:2], (200, "gemini-sulfur"))

    def test_each_provider_gets_its_own_key(self):
        self.upstream.statuses = {"claude-haiku-5-5": 500}
        self.ask()
        self.assertEqual([headers["Authorization"] for _, headers in self.upstream.calls], ["Bearer a", "Bearer g"])

    def test_missing_key_skips_provider(self):
        del os.environ["TEST_ANTHROPIC_KEY"]
        self.assertEqual(self.ask()[1], "gemini-sulfur")

    def test_token_limit_is_renamed(self):
        self.ask("gpt-6.2-sol", max_tokens=50)
        body = self.upstream.calls[0][0]
        self.assertEqual(body["max_completion_tokens"], 50)
        self.assertNotIn("max_tokens", body)

    def test_bad_request_is_not_retried(self):
        self.upstream.statuses = {"claude-haiku-5-5": 400}
        self.assertEqual(self.ask()[0], 400)
        self.assertEqual(self.called(), ["claude-haiku-5-5"])

    def test_named_model_never_switches(self):
        self.upstream.statuses = {"gemini-4-carbon": 429}
        self.upstream.retry_after = "7"
        status, headers, data = self.call(body={"model": "gemini-4-carbon", "messages": HELLO})
        self.assertEqual((status, headers["Retry-After"], json.loads(data)), (429, "7", {"error": "upstream"}))
        self.assertEqual(self.called(), ["gemini-4-carbon"])

    def test_all_failed(self):
        self.upstream.statuses = {model["id"]: 503 for model in FIXTURE["models"]}
        status, _, data = self.ask("spread")
        self.assertEqual(status, 503)
        self.assertIn(b"gemini-4-neon: HTTP 503", data)

    def test_usage_is_recorded(self):
        self.ask("gemini-helium")
        row = self.router.ledger.summary()[0]
        self.assertEqual(row[:5], ("gemini-helium", 1, 0, 100, 50))
        self.assertAlmostEqual(row[5], (1.5 * 100 + 7.5 * 50) / 1_000_000)

    def test_stream_hides_usage_unless_asked(self):
        status, _, data = self.ask("gemini-helium", stream=True)
        self.assertEqual(status, 200)
        self.assertNotIn(b"usage", data)
        self.assertTrue(data.endswith(b"data: [DONE]\n\n"))
        self.assertEqual(self.router.ledger.summary()[0][3:5], (100, 50))
        self.assertIn(b"usage", self.ask("gemini-helium", stream=True, stream_options={"include_usage": True})[2])

    def test_broken_stream_ends_with_an_error(self):
        self.upstream.cut_stream = True
        status, _, data = self.ask("gemini-helium", stream=True)
        self.assertEqual(status, 200)
        self.assertIn(b"stream from gemini-helium broke", data)

    def test_budget(self):
        self.start(daily_budget=0.001)
        self.assertEqual(self.ask()[1], "claude-haiku-5-5")
        self.router.ledger.add("auto", self.catalog.models["gemini-helium"], 200, 1, cost=0.001)
        status, _, data = self.ask()
        self.assertEqual(status, 402)
        self.assertIn(b"daily budget", data)
        self.assertEqual(len(self.upstream.calls), 1)

    def test_cache(self):
        self.start(cache=Cache(60))
        first = self.ask()
        status, headers, data = self.call(body={"model": "auto", "messages": HELLO})
        self.assertEqual((status, headers["X-Fallthrough-Cache"], data), (200, "hit", first[2]))
        self.assertEqual(len(self.upstream.calls), 1)

    def test_rejected_requests_never_reach_a_provider(self):
        self.assertEqual(self.ask("nope")[0], 400)
        self.assertEqual(self.ask(["auto"])[0], 400)
        self.assertEqual(self.call(body={"messages": HELLO}, Content_Type="text/plain")[0], 415)
        self.assertEqual(self.call(body={"messages": HELLO}, Host="evil.example")[0], 403)
        self.assertEqual(self.call("/v1/other", body={})[0], 404)
        self.assertEqual(self.upstream.calls, [])

    def test_token(self):
        self.start(token="secret")
        self.assertEqual(self.ask()[0], 401)
        self.assertEqual(self.call("/health")[0], 200)
        self.assertEqual(self.call(body={"messages": HELLO}, Authorization="Bearer secret")[0], 200)
        self.assertEqual(self.upstream.calls[0][1]["Authorization"], "Bearer a")

    def test_public_host_needs_a_token(self):
        with self.assertRaises(ValueError):
            make_server(self.router, host="0.0.0.0", port=0)

    def test_models_and_metrics(self):
        names = [model["id"] for model in json.loads(self.call("/v1/models")[2])["data"]]
        self.assertEqual(names[:4], ["auto", "fast", "smart", "spread"])
        self.assertEqual(len(names), 4 + len(self.catalog.models))
        self.ask("gemini-helium")
        self.assertIn(b'requests_total{model="gemini-helium",status="200"} 1', self.call("/metrics")[2])


if __name__ == "__main__":
    unittest.main()
