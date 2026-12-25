# Routing

## 1. Read the request

The router works out what a request needs before it picks a model:

- **Features**: `image` from `image_url` parts, `audio` from `input_audio` parts, `tools` from `tools` or earlier tool calls.
- **Input size**: about 2.5 characters per token. This is deliberately high. Image and audio data are not counted.
- **Output size**: `max_completion_tokens` or `max_tokens`, or 1,000 if neither is set.

## 2. Filter

A model is dropped if it lacks a feature, or if input plus output doesn't fit its context window. With a daily budget, a model is also dropped if the estimated price is more than what is left today.

## 3. Order

| Strategy | Order |
| --- | --- |
| `cheapest` | Lowest estimated price for this request, including long-prompt prices |
| `fastest` | Lowest measured response time. Models without a measurement go first, so each one gets tried |
| `ordered` | As written in the catalog |
| `shuffle` | Random |

`fastest` keeps a moving average in memory. Streaming and normal requests are measured separately, because a stream answers much sooner. Measurements reset when the server restarts.

Models in cooldown always go to the back.

## 4. Try

| Result | What happens |
| --- | --- |
| 200 | Returned to you |
| 401, 403, 404, 408, 429, any 5xx | Next model |
| Timeout or connection error | Next model |
| Any other error, such as 400 | Returned to you, since another model would likely reject it too |

A model that fails is paused for 60 seconds, or for as long as its `Retry-After` header asks, up to an hour. A paused model is still tried if everything else fails.

Once a stream has started, the router can't switch models. If the stream breaks, the last event is an error object.

## Asking for one model

If `model` is a model id instead of a route, only that model is tried and its errors are returned unchanged. The feature and context checks are skipped. The budget still applies.
