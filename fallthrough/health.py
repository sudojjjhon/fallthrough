import threading
import time

SMOOTHING = 0.3
MAX_COOLDOWN = 3600


class Health:
    def __init__(self, cooldown=60, clock=time.monotonic):
        self.cooldown = cooldown
        self.clock = clock
        self.lock = threading.Lock()
        self.until = {}
        self.seconds = {}

    def failed(self, model, retry_after=None):
        pause = self.cooldown if retry_after is None else min(retry_after, MAX_COOLDOWN)
        with self.lock:
            self.until[model.id] = self.clock() + pause

    def succeeded(self, model, stream, seconds):
        key = (model.id, stream)
        with self.lock:
            self.until.pop(model.id, None)
            previous = self.seconds.get(key, seconds)
            self.seconds[key] = previous + SMOOTHING * (seconds - previous)

    def cooling(self, model):
        return self.until.get(model.id, float("-inf")) > self.clock()

    def latency(self, model, stream):
        return self.seconds.get((model.id, stream), 0)
