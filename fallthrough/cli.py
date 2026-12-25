import argparse
import base64
import json
import logging
import mimetypes
import os
import shutil
import sys
import urllib.error
from contextlib import closing
from pathlib import Path

from . import __version__, providers
from .cache import Cache
from .catalog import DEFAULT_CATALOG, FEATURES, CatalogError, load
from .ledger import GROUPS, Ledger
from .router import AllFailed, OverBudget, Router
from .routing import DEFAULT_OUTPUT, BadRequest, Needs, estimate
from .server import make_server


def find_catalog():
    if os.environ.get("FALLTHROUGH_CATALOG"):
        return os.environ["FALLTHROUGH_CATALOG"]
    local = Path("models.json")
    return local if local.exists() else DEFAULT_CATALOG


def open_ledger():
    return Ledger(os.environ.get("FALLTHROUGH_DB") or Path.home() / ".fallthrough" / "usage.db")


def table(rows, right=()):
    rows = [[str(cell) for cell in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    for row in rows:
        cells = [
            cell.rjust(w) if i in right else cell.ljust(w) for i, (cell, w) in enumerate(zip(row, widths, strict=True))
        ]
        print("  ".join(cells).rstrip())


def run_init(args):
    target = Path("models.json")
    if target.exists():
        raise SystemExit("models.json already exists")
    shutil.copyfile(DEFAULT_CATALOG, target)
    print("wrote models.json")


def run_models(args):
    rows = [("MODEL", "PROVIDER", "CONTEXT", "IN $/M", "OUT $/M", "SUPPORTS", "KEY")]
    for model in args.catalog.models.values():
        key = "ready" if providers.ready(model.provider) else f"set {model.provider.key_env}"
        features = " ".join(sorted(model.supports)) or "-"
        prices = f"{model.input:.2f}", f"{model.output:.2f}"
        rows.append((model.id, model.provider.name, f"{model.context:,}", *prices, features, key))
    table(rows, right={2, 3, 4})


def run_routes(args):
    rows = [("ROUTE", "STRATEGY", "MODELS")]
    for route in args.catalog.routes.values():
        everything = len(route.models) == len(args.catalog.models)
        rows.append(
            (route.name, route.strategy, "all" if everything else ", ".join(model.id for model in route.models))
        )
    table(rows)


def run_plan(args):
    needs = Needs(frozenset(args.needs), args.input, args.output)
    models = Router(args.catalog).plan(args.route, needs)
    rows = [("#", "MODEL", "ESTIMATE", "KEY")]
    for number, model in enumerate(models, 1):
        key = "ready" if providers.ready(model.provider) else f"set {model.provider.key_env}"
        rows.append((number, model.id, f"${estimate(model, needs):.5f}", key))
    table(rows, right={0, 2})


def read_image(path):
    kind = mimetypes.guess_type(path)[0] or ""
    if not kind.startswith("image/"):
        raise SystemExit(f"{path} is not an image")
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{data}"}}


def run_ask(args):
    prompt = sys.stdin.read() if args.prompt == "-" else args.prompt
    messages = [{"role": "system", "content": args.system}] if args.system else []
    images = [read_image(path) for path in args.image]
    messages.append({"role": "user", "content": [{"type": "text", "text": prompt}, *images] if images else prompt})
    body = {"model": args.route, "messages": messages}
    with closing(open_ledger()) as ledger:
        before = ledger.spent_today()
        reply = Router(args.catalog, ledger, daily_budget=args.daily_budget).complete(body)
        cost = ledger.spent_today() - before
    data = reply.read().decode(errors="replace")
    if reply.status != 200:
        raise SystemExit(f"{reply.model}: HTTP {reply.status}\n{data}")
    try:
        print(json.loads(data)["choices"][0]["message"]["content"])
    except (ValueError, LookupError, TypeError):
        raise SystemExit(f"{reply.model} sent an answer without text:\n{data}") from None
    print(f"[{reply.model}, ${cost:.5f}]", file=sys.stderr)


def run_stats(args):
    with closing(open_ledger()) as ledger:
        summary = ledger.summary(args.days, args.by)
        spent = ledger.spent_today()
    if not summary:
        print(f"no requests in the last {args.days:g} days")
        return
    rows = [(args.by.upper(), "REQUESTS", "FAILED", "INPUT", "OUTPUT", "COST", "AVG TIME")]
    for name, count, failed, tokens_in, tokens_out, cost, seconds in summary:
        average = "-" if seconds is None else f"{seconds:.2f}s"
        rows.append((name, count, failed, f"{tokens_in:,}", f"{tokens_out:,}", f"${cost:.4f}", average))
    table(rows, right=set(range(1, 7)))
    print(f"\ntoday (UTC): ${spent:.4f}")


def run_check(args):
    problems = 0
    for provider in args.catalog.providers.values():
        if not providers.ready(provider):
            print(f"{provider.name}: skipped, {provider.key_env} is not set")
            continue
        try:
            listed = providers.list_models(provider)
        except urllib.error.HTTPError as error:
            print(f"{provider.name}: HTTP {error.code}")
            problems += 1
            continue
        except (OSError, ValueError, LookupError, TypeError) as error:
            print(f"{provider.name}: {error}")
            problems += 1
            continue
        ours = [model.id for model in args.catalog.models.values() if model.provider == provider]
        missing = [model for model in ours if model not in listed]
        problems += len(missing)
        print(f"{provider.name}: {len(ours) - len(missing)} of {len(ours)} models available")
        for model in missing:
            print(f"  not listed: {model}")
    if problems:
        raise SystemExit(1)


def run_serve(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    cache = Cache(args.cache) if args.cache else None
    router = Router(args.catalog, open_ledger(), cache, args.daily_budget, args.cooldown, args.timeout)
    try:
        server = make_server(router, args.host, args.port, os.environ.get("FALLTHROUGH_TOKEN"))
    except (OSError, ValueError) as error:
        raise SystemExit(f"cannot start: {error}") from error
    with server:
        print(f"listening on http://{args.host}:{server.server_port}/v1", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()


def amount(text):
    value = float(text)
    if not 0 <= value < float("inf"):
        raise argparse.ArgumentTypeError("must be zero or more")
    return value


def build_parser():
    parser = argparse.ArgumentParser(prog="fallthrough", description="Local LLM router with fallback and a budget.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--catalog", dest="path", help="catalog file (default: ./models.json, then the built-in one)")
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name, run, text):
        result = commands.add_parser(name, help=text, description=text)
        result.set_defaults(run=run)
        return result

    serve = command("serve", run_serve, "run the local server")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8411)
    serve.add_argument("--daily-budget", type=amount, metavar="USD", help="stop paid requests at this daily spend")
    serve.add_argument("--cache", type=amount, default=0, metavar="SECONDS", help="reuse answers to identical requests")
    serve.add_argument("--cooldown", type=amount, default=60, metavar="SECONDS", help="pause for a failing model")
    serve.add_argument("--timeout", type=amount, default=120, metavar="SECONDS", help="longest silence from a provider")

    ask = command("ask", run_ask, "send one prompt and print the answer")
    ask.add_argument("prompt", help="the prompt, or - to read it from stdin")
    ask.add_argument("--route", default="auto", help="route or model name")
    ask.add_argument("--system", help="system prompt")
    ask.add_argument("--image", action="append", default=[], metavar="FILE")
    ask.add_argument("--daily-budget", type=amount, metavar="USD")

    plan = command("plan", run_plan, "show which models would be tried, without calling them")
    plan.add_argument("route", nargs="?", default="auto")
    plan.add_argument("--needs", nargs="*", default=[], choices=sorted(FEATURES))
    plan.add_argument("--input", type=int, default=1000, metavar="TOKENS")
    plan.add_argument("--output", type=int, default=DEFAULT_OUTPUT, metavar="TOKENS")

    stats = command("stats", run_stats, "show requests, tokens and spend")
    stats.add_argument("--days", type=amount, default=7)
    stats.add_argument("--by", choices=GROUPS, default="model")

    command("models", run_models, "list the models in the catalog")
    command("routes", run_routes, "list the routes in the catalog")
    command("check", run_check, "ask each provider whether the catalog's models exist")
    command("init", run_init, "copy the built-in catalog to ./models.json")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.run is not run_init:
            args.catalog = load(args.path or find_catalog())
        args.run(args)
    except CatalogError as error:
        raise SystemExit(f"catalog error: {error}") from error
    except (AllFailed, BadRequest, OverBudget) as error:
        raise SystemExit(str(error)) from error
