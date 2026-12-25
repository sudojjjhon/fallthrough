# Running it

## Options

| Option | Default | Meaning |
| --- | --- | --- |
| `--host` | `127.0.0.1` | Address to listen on |
| `--port` | `8411` | Port |
| `--daily-budget USD` | off | Stop paid requests at this daily spend |
| `--cache SECONDS` | off | Reuse answers to identical requests. Streams are never cached |
| `--cooldown SECONDS` | `60` | Pause for a failing model |
| `--timeout SECONDS` | `120` | Longest silence from a provider |

| Variable | Meaning |
| --- | --- |
| `FALLTHROUGH_TOKEN` | Token that clients must send as `Authorization: Bearer ...` |
| `FALLTHROUGH_CATALOG` | Catalog file |
| `FALLTHROUGH_DB` | Usage database, `~/.fallthrough/usage.db` by default |

## Security

The server spends your API keys, so treat access to it like access to them.

- Without a token it only listens on this machine and only accepts local host names, which keeps web pages from reaching it through your browser.
- It refuses to listen on any other address unless `FALLTHROUGH_TOKEN` is set.
- It speaks plain HTTP. Put a TLS proxy in front of it before using it over a network.

The usage database holds times, model names, token counts and prices. Prompts and answers are never written to disk. With `--cache`, answers stay in memory until they expire.

## Docker

```sh
docker build -t fallthrough .
docker run -p 127.0.0.1:8411:8411 \
  -e FALLTHROUGH_TOKEN=choose-one \
  -e GEMINI_API_KEY \
  -v fallthrough:/home/router/.fallthrough \
  fallthrough
```

## Metrics

`/metrics` has requests, tokens, spend and waiting time by model and status, plus today's spend. The counters come from the usage database, so they survive a restart.

## Budget limits

The budget counts finished requests. Several large requests sent at the same moment can go over it together. When a provider doesn't report usage, the router's own estimate is used.
