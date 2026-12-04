"""SQLite persistence, browser-session ownership and per-run mutation exclusion."""
import copy
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

class Busy(Exception):
    pass

class Store:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.guard = threading.Lock()
        self.locks = {}
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, owner TEXT NOT NULL, data TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP)')

    def db(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def mutation(self, ident):
        with self.guard:
            lock = self.locks.setdefault(ident, threading.Lock())
        if not lock.acquire(blocking=False):
            raise Busy('此对局已有操作正在执行，请等待完成后再试。')
        try:
            yield
        finally:
            lock.release()

    def put(self, owner, w):
        with self.db() as db:
            db.execute('INSERT INTO runs(id,owner,data) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,updated=CURRENT_TIMESTAMP WHERE runs.owner=excluded.owner',
                       (w['id'], owner, json.dumps(w, ensure_ascii=False)))

    def get(self, owner, ident):
        with self.db() as db:
            row = db.execute('SELECT data FROM runs WHERE id=? AND owner=?', (ident, owner)).fetchone()
        if not row:
            raise KeyError('对局不存在或不属于当前浏览器会话。')
        return json.loads(row[0])

    def list(self, owner):
        with self.db() as db:
            rows = db.execute('SELECT data FROM runs WHERE owner=? ORDER BY updated DESC,rowid DESC LIMIT 50', (owner,)).fetchall()
        return [{'id': w['id'], 'name': w['name'], 'round': w['round'], 'status': w['status'], 'parent': w['parent']} for (data,) in rows for w in [json.loads(data)]]
