import hmac
import json
import urllib.parse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import metrics
from .router import AllFailed, OverBudget, describe
from .routing import BadRequest

MAX_BODY = 50 * 1024 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class Handler(BaseHTTPRequestHandler):
    server_version = "fallthrough"
    sys_version = ""

    def allowed(self):
        if self.server.token:
            given = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if hmac.compare_digest(given.encode(), self.server.token.encode()):
                return True
            self.fail(401, "wrong or missing token")
            return False
        try:
            host = urllib.parse.urlsplit("//" + self.headers.get("Host", "")).hostname
        except ValueError:
            host = None
        if host in LOCAL_HOSTS:
            return True
        self.fail(403, "requests must use a local host name")
        return False

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            return self.json(200, {"status": "ok"})
        if not self.allowed():
            return
        if path == "/v1/models":
            catalog = self.server.router.catalog
            owners = {name: "fallthrough" for name in catalog.routes}
            owners |= {model.id: model.provider.name for model in catalog.models.values()}
            data = [{"id": name, "object": "model", "created": 0, "owned_by": owner} for name, owner in owners.items()]
            self.json(200, {"object": "list", "data": data})
        elif path == "/metrics":
            self.reply(200, metrics.render(self.server.router.ledger).encode(), "text/plain; version=0.0.4")
        else:
            self.fail(404, "not found")

    def do_POST(self):
        if not self.allowed():
            return
        if self.path.split("?")[0] != "/v1/chat/completions":
            return self.fail(404, "not found")
        if self.headers.get_content_type() != "application/json":
            return self.fail(415, "Content-Type must be application/json")
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal():
            return self.fail(411, "Content-Length is required")
        if int(length) > MAX_BODY:
            return self.fail(413, "request is too large")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            return self.fail(400, "body is not valid JSON")
        try:
            reply = self.server.router.complete(body)
        except BadRequest as error:
            self.fail(400, str(error))
        except OverBudget as error:
            self.fail(402, str(error))
        except AllFailed as error:
            self.fail(503, str(error))
        else:
            with closing(guard(reply.chunks)) as chunks:
                self.relay(reply, chunks)

    def relay(self, reply, chunks):
        headers = {**reply.headers, "X-Fallthrough-Model": reply.model}
        if reply.attempts:
            headers["X-Fallthrough-Skipped"] = describe(reply.attempts)
        if reply.cached:
            headers["X-Fallthrough-Cache"] = "hit"
        try:
            for chunk in chunks:
                if headers:
                    self.start(reply.status, headers)
                    headers = None
                self.wfile.write(chunk)
                self.wfile.flush()
            if headers:
                self.start(reply.status, headers)
        except ConnectionError:
            self.close_connection = True

    def start(self, status, headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()

    def reply(self, status, data, content_type):
        self.start(status, {"Content-Type": content_type, "Content-Length": str(len(data))})
        self.wfile.write(data)

    def json(self, status, value):
        self.reply(status, json.dumps(value).encode(), "application/json")

    def fail(self, status, message):
        self.json(status, {"error": {"message": message, "type": "fallthrough_error"}})

    def log_message(self, *args):
        pass


def guard(chunks):
    try:
        yield from chunks
    finally:
        if hasattr(chunks, "close"):
            chunks.close()


def make_server(router, host="127.0.0.1", port=8411, token=None):
    if host not in LOCAL_HOSTS and not token:
        raise ValueError(f"set FALLTHROUGH_TOKEN before listening on {host}")
    server = ThreadingHTTPServer((host, port), Handler)
    server.router = router
    server.token = token
    return server
