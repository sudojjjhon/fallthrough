# Catalog

The catalog is a JSON file with three parts: `providers`, `models` and `routes`. The router looks for it in this order:

1. `--catalog path.json`
2. `FALLTHROUGH_CATALOG`
3. `./models.json`
4. The built-in catalog

Run `fallthrough init` to copy the built-in one to `./models.json`, then `fallthrough check` to confirm that your providers offer every model in it.

## Providers

```json
"openai": {
  "base_url": "https://api.openai.com/v1",
  "key_env": "OPENAI_API_KEY",
  "token_field": "max_completion_tokens"
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `base_url` | yes | Everything before `/chat/completions` |
| `key_env` | no | Environment variable with the API key. Leave it out for local servers |
| `token_field` | no | Rename the output limit to `max_tokens` or `max_completion_tokens` for this provider |
| `headers` | no | Extra headers for every request |

Never put a key in the catalog.

## Models

```json
{
  "id": "claude-haiku-5-5",
  "provider": "anthropic",
  "context": 1000000,
  "input": 0.10,
  "output": 0.50,
  "long": {"over": 100000, "input": 0.50, "output": 2.50},
  "supports": ["image", "tools"]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Model id sent to the provider |
| `provider` | yes | A name from `providers` |
| `context` | yes | Context window in tokens |
| `input`, `output` | yes | USD per million tokens |
| `long` | no | Prices for the whole request when the input is over `over` tokens |
| `supports` | yes | Any of `image`, `audio`, `tools`. Can be empty |

The built-in prices are standard rates. Cache discounts are not modelled, and DeepSeek uses its higher peak-hour price. Prices change, so check them if the budget matters to you.

`supports` describes what works through `/chat/completions`, which can be less than the model's native API offers.

## Routes

```json
"smart": {"strategy": "ordered", "models": ["claude-opus-5-6", "gemini-4-carbon"]}
```

Leave out `models` to use the whole catalog. `auto` always exists and is `cheapest` over every model unless you define it yourself.
