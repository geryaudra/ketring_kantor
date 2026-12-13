"""Pembantu SQLite. Setiap layanan memakai berkas DB-nya sendiri (database per service).

Koneksi dibuat per-thread (threading.local) agar transaksi antar-request tidak saling bertabrakan.
"""
import sqlite3
import threading


class Database:
    def __init__(self, path: str):
        self.path = path
        self._local = threading.local()

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=15000")
            self._local.conn = c
        return c

    def execute(self, *a, **kw):
        return self.conn.execute(*a, **kw)

    def executemany(self, *a, **kw):
        return self.conn.executemany(*a, **kw)

    def executescript(self, *a, **kw):
        return self.conn.executescript(*a, **kw)


def connect(path: str) -> Database:
    return Database(path)
