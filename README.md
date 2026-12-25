# fallthrough

A local OpenAI-compatible LLM router. Send requests to a route like `auto`, and it picks a model that fits and moves to the next one if it fails.

- Budget limits and local SQLite spend tracking
- Automatic fallback across Google, Anthropic, OpenAI, DeepSeek, and local endpoints
- Images, audio, tools, and streaming
- Tiny footprint: Python 3.10+, zero dependencies

## Quick start

```sh
pip install .
export GEMINI_API_KEY=...
fallthrough serve
```

Point any OpenAI-compatible client at `http://127.0.0.1:8411/v1` and pass a route (`auto`, `fast`, `smart`, `spread`) or a model ID:

```sh
curl http://127.0.0.1:8411/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "hello"}]}'
```

## Docs

- [Routing](docs/routing.md) — strategies, fallback rules, cooldowns
- [Catalog](docs/catalog.md) — providers, models, custom routes
- [HTTP API](docs/http-api.md) — endpoints, headers, metrics, caching
- [Running it](docs/running.md) — CLI commands, Docker, budgets, auth
- [Examples](examples)

## Tests

```sh
python3 -m unittest discover tests
```

## License

[MIT](LICENSE)
