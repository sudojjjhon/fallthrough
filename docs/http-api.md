# HTTP API

| Endpoint | Purpose |
| --- | --- |
| `POST /v1/chat/completions` | OpenAI-compatible chat. `model` is a route or a model id, `auto` if left out |
| `GET /v1/models` | Routes and models |
| `GET /metrics` | Prometheus metrics |
| `GET /health` | `{"status": "ok"}`, never needs a token |

The request body is passed on as it is, apart from the model id, the output limit's name where a provider needs it, and a request for usage numbers on streams. The extra usage event is removed again unless you asked for it.

## Response headers

| Header | Meaning |
| --- | --- |
| `X-Fallthrough-Model` | The model that answered |
| `X-Fallthrough-Skipped` | Models that failed or had no key first, with the reason |
| `X-Fallthrough-Cache` | `hit` if the answer came from the cache |

## Errors

Errors from the router look like this:

```json
{"error": {"message": "unknown model or route: nope", "type": "fallthrough_error"}}
```

| Status | Meaning |
| --- | --- |
| 400 | Bad request, or no model in the route fits it |
| 401 | Wrong or missing token |
| 402 | Daily budget reached |
| 403 | The request used a host name that isn't local |
| 411, 413, 415 | No length, over 50 MB, or not JSON |
| 503 | Every model failed. The message lists each reason |

Errors returned by a provider keep the provider's own status and body.
