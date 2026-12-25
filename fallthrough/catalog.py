import json
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CATALOG = Path(__file__).with_name("models.json")
FEATURES = frozenset({"image", "audio", "tools"})
STRATEGIES = ("cheapest", "fastest", "ordered", "shuffle")
TOKEN_FIELDS = ("max_tokens", "max_completion_tokens")


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str | None = None
    token_field: str | None = None
    headers: dict = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class LongPrice:
    over: int
    input: float
    output: float


@dataclass(frozen=True)
class Model:
    id: str
    provider: Provider
    context: int
    input: float
    output: float
    supports: frozenset
    long: LongPrice | None = None

    def cost(self, input_tokens, output_tokens):
        rate = self.long if self.long and input_tokens > self.long.over else self
        return (rate.input * input_tokens + rate.output * output_tokens) / 1_000_000


@dataclass(frozen=True)
class Route:
    name: str
    strategy: str
    models: tuple


@dataclass(frozen=True)
class Catalog:
    providers: dict
    models: dict
    routes: dict


def load(path=DEFAULT_CATALOG):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise CatalogError(f"cannot read {path}: {error.strerror}") from error
    except ValueError as error:
        raise CatalogError(f"{path} is not valid JSON: {error}") from error
    return parse(data)


def parse(data):
    try:
        providers = {name: parse_provider(name, entry) for name, entry in data["providers"].items()}
        models = {}
        for entry in data["models"]:
            model = parse_model(entry, providers)
            if model.id in models:
                raise CatalogError(f"duplicate model: {model.id}")
            models[model.id] = model
        if not models:
            raise CatalogError("no models")
        routes = {"auto": Route("auto", "cheapest", tuple(models.values()))}
        for name, entry in data.get("routes", {}).items():
            routes[name] = parse_route(name, entry, models)
    except KeyError as error:
        raise CatalogError(f"missing field: {error.args[0]}") from error
    except CatalogError:
        raise
    except (AttributeError, TypeError, ValueError) as error:
        raise CatalogError(f"wrong shape: {error}") from error
    return Catalog(providers, models, routes)


def parse_provider(name, entry):
    token_field = entry.get("token_field")
    if token_field not in (None, *TOKEN_FIELDS):
        raise CatalogError(f"{name}: token_field must be one of {', '.join(TOKEN_FIELDS)}")
    if not entry["base_url"].startswith(("http://", "https://")):
        raise CatalogError(f"{name}: base_url must start with http:// or https://")
    return Provider(
        name, entry["base_url"].rstrip("/"), entry.get("key_env"), token_field, dict(entry.get("headers", {}))
    )


def parse_model(entry, providers):
    name = entry["id"]
    if entry["provider"] not in providers:
        raise CatalogError(f"{name}: unknown provider {entry['provider']}")
    supports = frozenset(entry["supports"])
    if supports - FEATURES:
        raise CatalogError(f"{name}: unknown feature {', '.join(sorted(supports - FEATURES))}")
    long = entry.get("long")
    model = Model(
        name,
        providers[entry["provider"]],
        int(entry["context"]),
        float(entry["input"]),
        float(entry["output"]),
        supports,
        LongPrice(int(long["over"]), float(long["input"]), float(long["output"])) if long else None,
    )
    if model.context <= 0 or min(model.input, model.output) < 0:
        raise CatalogError(f"{name}: context must be positive and prices can't be negative")
    return model


def parse_route(name, entry, models):
    if name in models:
        raise CatalogError(f"route {name} has the same name as a model")
    if entry["strategy"] not in STRATEGIES:
        raise CatalogError(f"route {name}: strategy must be one of {', '.join(STRATEGIES)}")
    chosen = entry.get("models", list(models))
    unknown = [model for model in chosen if model not in models]
    if unknown or not chosen:
        raise CatalogError(
            f"route {name}: unknown model {', '.join(unknown)}" if unknown else f"route {name}: no models"
        )
    return Route(name, entry["strategy"], tuple(models[model] for model in chosen))
