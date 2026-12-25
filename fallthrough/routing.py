import json
import random
from dataclasses import dataclass

CHARS_PER_TOKEN = 2.5
DEFAULT_OUTPUT = 1000
PART_FEATURES = {"image_url": "image", "input_audio": "audio"}


class BadRequest(ValueError):
    pass


@dataclass(frozen=True)
class Needs:
    supports: frozenset = frozenset()
    input_tokens: int = 1000
    output_tokens: int = DEFAULT_OUTPUT


def size(value):
    return len(json.dumps(value, ensure_ascii=False))


def inspect(body):
    if not isinstance(body, dict):
        raise BadRequest("body must be an object")
    if not isinstance(body.get("messages"), list) or not body["messages"]:
        raise BadRequest("messages must be a non-empty list")
    if not isinstance(body.get("stream_options") or {}, dict):
        raise BadRequest("stream_options must be an object")
    supports = set()
    chars = 0
    for message in body["messages"]:
        found, length = inspect_message(message)
        supports |= found
        chars += length
    if body.get("tools"):
        supports.add("tools")
        chars += size(body["tools"])
    output = body.get("max_completion_tokens") or body.get("max_tokens") or DEFAULT_OUTPUT
    if type(output) is not int or output < 0:
        raise BadRequest("max_tokens must be a positive integer")
    return Needs(frozenset(supports), int(chars / CHARS_PER_TOKEN) + 1, output)


def inspect_message(message):
    if not isinstance(message, dict):
        raise BadRequest("each message must be an object")
    supports = set()
    chars = 0
    content = message.get("content") or ""
    if isinstance(content, str):
        chars += len(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                raise BadRequest("each content part must be an object")
            feature = PART_FEATURES.get(str(part.get("type")))
            if feature:
                supports.add(feature)
            else:
                chars += size(part)
    else:
        raise BadRequest("content must be a string or a list")
    if message.get("tool_calls"):
        supports.add("tools")
        chars += size(message["tool_calls"])
    return supports, chars


def estimate(model, needs):
    return model.cost(needs.input_tokens, needs.output_tokens)


def fits(model, needs):
    return needs.supports <= model.supports and needs.input_tokens + needs.output_tokens <= model.context


def rank(route, needs, health, stream=False):
    models = [model for model in route.models if fits(model, needs)]
    if route.strategy == "cheapest":
        models.sort(key=lambda model: estimate(model, needs))
    elif route.strategy == "fastest":
        models.sort(key=lambda model: health.latency(model, stream))
    elif route.strategy == "shuffle":
        random.shuffle(models)
    return sorted(models, key=health.cooling)
