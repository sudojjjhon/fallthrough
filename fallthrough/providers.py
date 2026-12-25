import json
import os
import urllib.request

from .catalog import TOKEN_FIELDS


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = urllib.request.build_opener(NoRedirect)


def ready(provider):
    return not provider.key_env or bool(os.environ.get(provider.key_env))


def headers(provider):
    result = {"User-Agent": "fallthrough", **provider.headers}
    if provider.key_env:
        result["Authorization"] = "Bearer " + os.environ[provider.key_env]
    return result


def wants_usage(body):
    return bool((body.get("stream_options") or {}).get("include_usage"))


def payload(model, body):
    data = {**body, "model": model.id}
    if model.provider.token_field:
        limits = [data.pop(name) for name in TOKEN_FIELDS if name in data]
        if limits:
            data[model.provider.token_field] = limits[-1]
    if data.get("stream"):
        data["stream_options"] = {**(data.get("stream_options") or {}), "include_usage": True}
    return data


def chat(model, body, timeout):
    request = urllib.request.Request(
        model.provider.base_url + "/chat/completions",
        json.dumps(payload(model, body)).encode(),
        {**headers(model.provider), "Content-Type": "application/json"},
    )
    return opener.open(request, timeout=timeout)


def list_models(provider, timeout=20):
    found = set()
    url = provider.base_url + "/models"
    while True:
        with opener.open(urllib.request.Request(url, headers=headers(provider)), timeout=timeout) as response:
            page = json.load(response)
        found |= {entry["id"].removeprefix("models/") for entry in page["data"]}
        if not page.get("has_more") or not page.get("last_id"):
            return found
        url = f"{provider.base_url}/models?after_id={page['last_id']}"
