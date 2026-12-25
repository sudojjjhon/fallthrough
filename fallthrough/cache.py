import hashlib
import json
import threading
import time
from collections import OrderedDict


class Cache:
    def __init__(self, ttl, size=500, clock=time.monotonic):
        self.ttl = ttl
        self.size = size
        self.clock = clock
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    @staticmethod
    def key(body):
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    def get(self, body):
        key = self.key(body)
        with self.lock:
            expires, value = self.entries.get(key, (0, None))
            if value is None:
                return None
            if expires <= self.clock():
                del self.entries[key]
                return None
            self.entries.move_to_end(key)
            return value

    def put(self, body, value):
        key = self.key(body)
        with self.lock:
            self.entries[key] = (self.clock() + self.ttl, value)
            self.entries.move_to_end(key)
            if len(self.entries) > self.size:
                self.entries.popitem(last=False)
