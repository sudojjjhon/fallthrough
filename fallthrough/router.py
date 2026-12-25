import http.client
import json
import logging
import time
import urllib.error
from collections.abc import Iterator
from dataclasses import dataclass, field

from . import providers
from .health import Health
from .ledger import Ledger
from .routing import BadRequest, estimate, inspect, rank
from .usage import event_payload, events, finishes, parse_json, read_usage, usage_only

log = logging.getLogger("fallthrough")

FALL_THROUGH = {401, 403, 404, 408, 429}
NETWORK_ERRORS = (OSError, http.client.HTTPException)


class AllFailed(Exception):
    def __init__(self, attempts):
        super().__init__("every model failed: " + describe(attempts))
        self.attempts = attempts


class OverBudget(Exception):
    pass


@dataclass
class Reply:
    status: int
    model: str
    chunks: Iterator[bytes]
    headers: dict
    attempts: list = field(default_factory=list)
    cached: bool = False

    def read(self):
        return b"".join(self.chunks)


def describe(attempts):
    return ", ".join(f"{model}: {reason}" for model, reason in attempts)


def reason_for(error):
    cause = getattr(error, "reason", error)
    return "timeout" if isinstance(cause, TimeoutError) else type(cause).__name__


def retry_after(headers):
    value = headers.get("Retry-After") or ""
    return int(value) if value.isdecimal() else None


class Router:
    def __init__(self, catalog, ledger=None, cache=None, daily_budget=None, cooldown=60, timeout=120):
        self.catalog = catalog
        self.ledger = ledger or Ledger()
        self.cache = cache
        self.daily_budget = daily_budget
        self.health = Health(cooldown)
        self.timeout = timeout

    def plan(self, name, needs, stream=False):
        if not isinstance(name, str):
            raise BadRequest("model must be a string")
        if name in self.catalog.routes:
            models = rank(self.catalog.routes[name], needs, self.health, stream)
            if not models:
                raise BadRequest(f"no model in route {name} fits this request")
        elif name in self.catalog.models:
            models = [self.catalog.models[name]]
        else:
            raise BadRequest(f"unknown model or route: {name}")
        if self.daily_budget is None:
            return models
        left = max(0, self.daily_budget - self.ledger.spent_today())
        affordable = [model for model in models if estimate(model, needs) <= left]
        if not affordable:
            raise OverBudget(
                f"daily budget of ${self.daily_budget:.2f} has ${left:.4f} left, too little for this request"
            )
        return affordable

    def complete(self, body):
        needs = inspect(body)
        name = body.get("model", "auto")
        stream = bool(body.get("stream"))
        cached = self.cache.get(body) if self.cache and not stream else None
        if cached:
            model, headers, data = cached
            self.ledger.add(name, model, "cache", 0)
            return Reply(200, model.id, iter([data]), headers, cached=True)

        attempts = []
        for model in self.plan(name, needs, stream):
            if not providers.ready(model.provider):
                attempts.append((model.id, f"{model.provider.key_env} is not set"))
                continue
            reply = self.attempt(model, name, body, needs, stream, attempts)
            if reply:
                return reply
        raise AllFailed(attempts)

    def attempt(self, model, name, body, needs, stream, attempts):
        started = time.monotonic()
        pause = None
        try:
            response = providers.chat(model, body, self.timeout)
            headers = {"Content-Type": response.headers.get("Content-Type", "application/json")}
            if response.headers.get_content_type() == "text/event-stream":
                self.health.succeeded(model, stream, time.monotonic() - started)
                chunks = self.relay(response, model, name, needs, started, providers.wants_usage(body))
                return Reply(200, model.id, chunks, headers, attempts)
            with response:
                data = response.read()
            headers["Content-Length"] = str(len(data))
        except urllib.error.HTTPError as error:
            self.ledger.add(name, model, error.code, time.monotonic() - started)
            if name in self.catalog.models or (error.code < 500 and error.code not in FALL_THROUGH):
                return self.pass_error(model, error, attempts)
            pause = retry_after(error.headers)
            reason = f"HTTP {error.code}"
            error.close()
        except NETWORK_ERRORS as error:
            reason = reason_for(error)
            self.ledger.add(name, model, reason, time.monotonic() - started)
        else:
            seconds = time.monotonic() - started
            self.health.succeeded(model, stream, seconds)
            self.record(model, name, needs, seconds, read_usage(parse_json(data)))
            if self.cache and not stream:
                self.cache.put(body, (model, headers, data))
            return Reply(200, model.id, iter([data]), headers, attempts)
        self.health.failed(model, pause)
        attempts.append((model.id, reason))
        log.warning("%s: %s failed (%s)", name, model.id, reason)
        return None

    def pass_error(self, model, error, attempts):
        headers = {"Content-Type": error.headers.get("Content-Type", "application/json")}
        if error.headers.get("Retry-After"):
            headers["Retry-After"] = error.headers["Retry-After"]
        try:
            with error:
                data = error.read()
        except NETWORK_ERRORS:
            data = b""
        headers["Content-Length"] = str(len(data))
        return Reply(error.code, model.id, iter([data]), headers, attempts)

    def relay(self, response, model, name, needs, started, wants_usage):
        usage = None
        finished = False
        problem = "ended early"
        try:
            with response:
                for event in events(response):
                    payload = event_payload(event)
                    usage = read_usage(payload) or usage
                    finished = finished or finishes(event, payload)
                    if wants_usage or not usage_only(payload):
                        yield event
        except NETWORK_ERRORS as error:
            problem = reason_for(error)
        finally:
            self.record(model, name, needs, time.monotonic() - started, usage)
        if not finished:
            log.warning("%s: stream from %s broke (%s)", name, model.id, problem)
            message = {"error": {"message": f"stream from {model.id} broke: {problem}", "type": "fallthrough_error"}}
            yield b"data: " + json.dumps(message).encode() + b"\n\n"

    def record(self, model, name, needs, seconds, usage):
        tokens = usage or (needs.input_tokens, needs.output_tokens)
        cost = model.cost(*tokens)
        self.ledger.add(name, model, 200, seconds, tokens, cost, estimated=usage is None)
        log.info("%s -> %s %.2fs %d+%d tokens $%.5f", name, model.id, seconds, *tokens, cost)
