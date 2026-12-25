import json


def read_usage(payload):
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    total = usage.get("total_tokens") or 0
    return prompt, max(completion, total - prompt)


def parse_json(data):
    try:
        return json.loads(data)
    except ValueError:
        return None


def events(lines):
    event = []
    for line in lines:
        event.append(line)
        if not line.strip():
            yield b"".join(event)
            event = []
    if event:
        yield b"".join(event)


def event_payload(event):
    data = [line[5:].strip() for line in event.splitlines() if line.startswith(b"data:")]
    return parse_json(b"\n".join(data)) if data else None


def finishes(event, payload):
    if b"data: [DONE]" in event or b"data:[DONE]" in event:
        return True
    choices = payload.get("choices") if isinstance(payload, dict) else None
    return any(isinstance(choice, dict) and choice.get("finish_reason") for choice in choices or [])


def usage_only(payload):
    return isinstance(payload, dict) and not payload.get("choices") and bool(payload.get("usage"))
