import json
import logging
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from fallthrough.catalog import parse

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "models.json").read_text())
HELLO = [{"role": "user", "content": "hello"}]
KEYS = {"TEST_GOOGLE_KEY": "g", "TEST_ANTHROPIC_KEY": "a", "TEST_OPENAI_KEY": "o"}


def ids(models):
    return [model.id for model in models]


class Upstream(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_json(200, {"data": [{"id": "models/" + name} for name in self.server.listed]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((body, self.headers))
        status = self.server.statuses.get(body["model"], 200)
        usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 150}
        if status == "hang up":
            self.close_connection = True
        elif status != 200:
            self.send_json(status, {"error": "upstream"}, self.server.retry_after)
        elif not body.get("stream"):
            message = {"role": "assistant", "content": "hi from " + body["model"]}
            self.send_json(200, {"choices": [{"message": message}], "usage": usage})
        else:
            events = [{"choices": [{"delta": {"content": "hi"}}]}]
            if body.get("stream_options", {}).get("include_usage"):
                events.append({"choices": [], "usage": usage})
            data = b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in events)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            if self.server.cut_stream:
                self.send_header("Content-Length", str(len(data) + 100))
            self.end_headers()
            self.wfile.write(data if self.server.cut_stream else data + b"data: [DONE]\n\n")

    def send_json(self, status, value, retry_after=None):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if retry_after:
            self.send_header("Retry-After", retry_after)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class UpstreamCase(unittest.TestCase):
    def setUp(self):
        self.upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        self.upstream.calls = []
        self.upstream.statuses = {}
        self.upstream.listed = []
        self.upstream.retry_after = None
        self.upstream.cut_stream = False
        self.run_server(self.upstream)
        url = f"http://127.0.0.1:{self.upstream.server_port}"
        providers = {name: {**entry, "base_url": url} for name, entry in FIXTURE["providers"].items()}
        self.data = {**FIXTURE, "providers": providers}
        self.catalog = parse(self.data)
        patch = mock.patch.dict(os.environ, KEYS)
        patch.start()
        self.addCleanup(patch.stop)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def run_server(self, server):
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def called(self):
        return [body["model"] for body, _ in self.upstream.calls]
