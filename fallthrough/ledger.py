import sqlite3
import threading
import time
from pathlib import Path

DAY = 86400
GROUPS = ("model", "provider", "route", "status")

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    time REAL NOT NULL,
    route TEXT NOT NULL,
    model TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL,
    input INTEGER NOT NULL,
    output INTEGER NOT NULL,
    cost REAL NOT NULL,
    seconds REAL NOT NULL,
    estimated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS requests_time ON requests (time);
"""


class Ledger:
    def __init__(self, path=":memory:", clock=time.time):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.db.executescript(SCHEMA)

    def query(self, sql, *values):
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    def add(self, route, model, status, seconds, tokens=(0, 0), cost=0.0, estimated=False):
        row = (self.clock(), route, model.id, model.provider.name, str(status), *tokens, cost, seconds, int(estimated))
        with self.lock, self.db:
            self.db.execute("INSERT INTO requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)

    def spent_today(self):
        start = self.clock() // DAY * DAY
        return self.query("SELECT COALESCE(SUM(cost), 0) FROM requests WHERE time >= ?", start)[0][0]

    def summary(self, days=7, by="model"):
        if by not in GROUPS:
            raise ValueError(f"group must be one of {', '.join(GROUPS)}")
        return self.query(
            f"SELECT {by}, COUNT(*), SUM(status NOT IN ('200', 'cache')), SUM(input), SUM(output), SUM(cost), "
            f"AVG(CASE WHEN status = '200' THEN seconds END) "
            f"FROM requests WHERE time >= ? GROUP BY {by} ORDER BY SUM(cost) DESC, COUNT(*) DESC",
            self.clock() - days * DAY,
        )

    def totals(self):
        return self.query(
            "SELECT model, status, COUNT(*), SUM(input), SUM(output), SUM(cost), SUM(seconds) "
            "FROM requests GROUP BY model, status ORDER BY model, status"
        )

    def close(self):
        with self.lock:
            self.db.close()
