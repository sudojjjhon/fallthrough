import unittest

from support import FIXTURE

from fallthrough.catalog import CatalogError, load, parse


class CatalogTest(unittest.TestCase):
    def test_built_in_catalog_loads(self):
        catalog = load()
        self.assertEqual(set(catalog.routes), {"auto", "fast", "smart", "spread"})
        self.assertTrue(all(model.provider.key_env for model in catalog.models.values()))

    def test_long_prompts_use_the_long_price(self):
        haiku = parse(FIXTURE).models["claude-haiku-5-5"]
        self.assertAlmostEqual(haiku.cost(100_000, 0), 0.01)
        self.assertAlmostEqual(haiku.cost(200_000, 0), 0.10)

    def test_auto_route_exists_without_routes(self):
        catalog = parse({**FIXTURE, "routes": {}})
        self.assertEqual(len(catalog.routes["auto"].models), len(catalog.models))

    def test_bad_models(self):
        model = FIXTURE["models"][0]
        bad = {
            "none": [],
            "duplicate": [model, model],
            "provider": [{**model, "provider": "nobody"}],
            "feature": [{**model, "supports": ["smell"]}],
            "price": [{**model, "input": -1}],
            "number": [{**model, "context": "big"}],
            "missing": [{"id": "x"}],
        }
        for name, models in bad.items():
            with self.subTest(name), self.assertRaises(CatalogError):
                parse({**FIXTURE, "routes": {}, "models": models})

    def test_bad_routes(self):
        bad = {
            "strategy": {"x": {"strategy": "vibes"}},
            "model": {"x": {"strategy": "ordered", "models": ["nope"]}},
            "empty": {"x": {"strategy": "ordered", "models": []}},
            "name": {"gemini-helium": {"strategy": "cheapest"}},
        }
        for name, routes in bad.items():
            with self.subTest(name), self.assertRaises(CatalogError):
                parse({**FIXTURE, "routes": routes})


if __name__ == "__main__":
    unittest.main()
