import unittest

from support import FIXTURE

from fallthrough.cache import Cache
from fallthrough.catalog import parse
from fallthrough.ledger import DAY, Ledger
from fallthrough.metrics import render
from fallthrough.usage import event_payload, events, read_usage


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.now = 100 * DAY + 60
        self.ledger = Ledger(clock=lambda: self.now)
        self.addCleanup(self.ledger.close)
        self.model = parse(FIXTURE).models["gemini-helium"]

    def test_spend_resets_at_midnight(self):
        self.ledger.add("auto", self.model, 200, 1, (10, 5), 0.25)
        self.assertEqual(self.ledger.spent_today(), 0.25)
        self.now += DAY
        self.assertEqual(self.ledger.spent_today(), 0)

    def test_summary(self):
        self.ledger.add("auto", self.model, 200, 2, (10, 5), 0.25)
        self.ledger.add("auto", self.model, "cache", 0)
        self.ledger.add("auto", self.model, 429, 9)
        self.assertEqual(self.ledger.summary(), [("gemini-helium", 3, 1, 10, 5, 0.25, 2.0)])
        self.assertEqual(self.ledger.summary(by="status")[0][0], "200")
        with self.assertRaises(ValueError):
            self.ledger.summary(by="cost; DROP TABLE requests")

    def test_metrics(self):
        self.ledger.add("auto", self.model, 200, 2, (10, 5), 0.25)
        text = render(self.ledger)
        self.assertIn('fallthrough_requests_total{model="gemini-helium",status="200"} 1\n', text)
        self.assertIn("fallthrough_spent_today_usd 0.25\n", text)


class CacheTest(unittest.TestCase):
    def test_expiry_and_size(self):
        now = [0]
        cache = Cache(10, size=2, clock=lambda: now[0])
        cache.put({"a": 1, "b": 2}, "first")
        self.assertEqual(cache.get({"b": 2, "a": 1}), "first")
        cache.put({"n": 2}, "second")
        cache.put({"n": 3}, "third")
        self.assertIsNone(cache.get({"a": 1, "b": 2}))
        now[0] = 11
        self.assertIsNone(cache.get({"n": 3}))


class UsageTest(unittest.TestCase):
    def test_hidden_thinking_tokens_count_as_output(self):
        self.assertEqual(
            read_usage({"usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 40}}), (10, 30)
        )
        self.assertEqual(read_usage({"usage": {"prompt_tokens": 10, "completion_tokens": 5}}), (10, 5))
        self.assertIsNone(read_usage({"usage": None}))
        self.assertIsNone(read_usage([]))

    def test_events(self):
        lines = [b": ping\n", b"\n", b'data: {"a": 1}\r\n', b"\r\n", b"data: [DONE]\n"]
        found = list(events(lines))
        self.assertEqual(b"".join(found), b"".join(lines))
        self.assertEqual([event_payload(event) for event in found], [None, {"a": 1}, None])


if __name__ == "__main__":
    unittest.main()
