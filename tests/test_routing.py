import unittest

from support import FIXTURE, HELLO, ids

from fallthrough.catalog import parse
from fallthrough.health import Health
from fallthrough.routing import BadRequest, Needs, inspect, rank


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.catalog = parse(FIXTURE)
        self.health = Health(60, clock=lambda: self.now)

    def rank(self, route, **needs):
        return ids(rank(self.catalog.routes[route], Needs(**needs), self.health))

    def test_cheapest(self):
        self.assertEqual(self.rank("auto")[:3], ["claude-haiku-5-5", "gemini-sulfur", "gemini-helium"])

    def test_ordered_keeps_catalog_order(self):
        self.assertEqual(self.rank("smart"), ["gemini-boron", "claude-opus-5-6", "gemini-4-carbon"])

    def test_shuffle_keeps_every_model(self):
        self.assertEqual(set(self.rank("spread")), {"gemini-4-neon", "gpt-6.2-sol"})

    def test_fastest_uses_measured_latency(self):
        for name, seconds in (("gemini-helium", 3), ("gemini-4-hydrogen", 1), ("gemini-sulfur", 2)):
            self.health.succeeded(self.catalog.models[name], False, seconds)
        self.assertEqual(self.rank("fast"), ["gemini-4-hydrogen", "gemini-sulfur", "gemini-helium"])

    def test_features_filter(self):
        order = self.rank("auto", supports=frozenset({"audio", "tools"}))
        self.assertNotIn("gemini-sulfur", order)
        self.assertNotIn("claude-haiku-5-5", order)
        self.assertEqual(len(order), 5)

    def test_context_filter(self):
        self.assertEqual(self.rank("auto", input_tokens=1_500_000), ["gemini-sulfur", "gemini-boron"])
        self.assertEqual(self.rank("auto", input_tokens=3_000_000), ["gemini-boron"])
        self.assertEqual(self.rank("auto", input_tokens=5_000_000), [])

    def test_cooldown_moves_model_back_until_it_expires(self):
        haiku = self.catalog.models["claude-haiku-5-5"]
        self.health.failed(haiku)
        self.assertEqual(self.rank("auto")[-1], haiku.id)
        self.now += 61
        self.assertEqual(self.rank("auto")[0], haiku.id)

    def test_retry_after_sets_the_pause(self):
        haiku = self.catalog.models["claude-haiku-5-5"]
        self.health.failed(haiku, retry_after=5)
        self.now += 6
        self.assertFalse(self.health.cooling(haiku))

    def test_inspect_ignores_media_size(self):
        parts = [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 100_000}},
            {"type": "input_audio", "input_audio": {"data": "A" * 100_000, "format": "wav"}},
        ]
        needs = inspect({"messages": [{"role": "user", "content": parts}], "tools": [{}]})
        self.assertEqual(needs.supports, {"image", "audio", "tools"})
        self.assertLess(needs.input_tokens, 100)

    def test_inspect_rejects_bad_bodies(self):
        bad = (
            [],
            {},
            {"messages": []},
            {"messages": ["hi"]},
            {"messages": [{"role": "user", "content": 5}]},
            {"messages": HELLO, "max_tokens": "9"},
            {"messages": HELLO, "stream_options": "x"},
        )
        for body in bad:
            with self.subTest(body=body), self.assertRaises(BadRequest):
                inspect(body)


if __name__ == "__main__":
    unittest.main()
