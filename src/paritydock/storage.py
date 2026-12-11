"""Single-writer journal for logically related booking and cargo changes."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

from .common import encoding


def blank():
    return {key: {} for key in
            ("runs", "tickets", "loads", "racks", "dispatches", "queues", "sent", "acks", "shifts")}


class Dock:
    """SQLite keeps state transactions atomic across CLI and web service processes."""

    def __init__(self, path):
        self.path = str(path)
        self.memory = self.path == ":memory:"
        if not self.memory:
            Path(self.path).resolve().parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as database:
            if not self.memory:
                database.execute("PRAGMA journal_mode = WAL")
            database.execute("CREATE TABLE IF NOT EXISTS dock (id INTEGER PRIMARY KEY CHECK(id=1), body BLOB NOT NULL)")
            database.execute("INSERT OR IGNORE INTO dock VALUES(1, ?)", (encoding(blank()),))

    @contextmanager
    def connection(self):
        if self.memory and hasattr(self, "_session"):
            yield self._session
            return
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=8)
        if self.memory:
            self._session = connection
        try:
            yield connection
        finally:
            if not self.memory:
                connection.close()

    def call(self, operation, body, write):
        with self.connection() as database:
            database.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                packed = database.execute("SELECT body FROM dock WHERE id = 1").fetchone()[0]
                snapshot = json.loads(packed)
                value = operation(snapshot, body)
                if write:
                    updated = encoding(snapshot)
                    if packed != updated:
                        database.execute("UPDATE dock SET body=? WHERE id=1", (updated,))
                database.commit()
                return value
            except BaseException:
                database.rollback()
                raise

    def close(self):
        if self.memory and hasattr(self, "_session"):
            self._session.close()
            del self._session
