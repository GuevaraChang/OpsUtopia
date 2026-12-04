"""SQLite adapter: versioned snapshots, indexed events, metadata lists and durable jobs."""

import json
import sqlite3
import threading
import time
import uuid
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
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,data TEXT NOT NULL,updated TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            columns = {r[1] for r in db.execute("PRAGMA table_info(runs)")}
            for name, typ in [
                ("revision", "INTEGER DEFAULT 0"),
                ("name", "TEXT"),
                ("round", "INTEGER"),
                ("status", "TEXT"),
                ("parent", "TEXT"),
            ]:
                if name not in columns:
                    db.execute(f"ALTER TABLE runs ADD COLUMN {name} {typ}")
            for ident, data in db.execute(
                "SELECT id,data FROM runs WHERE name IS NULL"
            ).fetchall():
                w = json.loads(data)
                db.execute(
                    "UPDATE runs SET name=?,round=?,status=?,parent=? WHERE id=?",
                    (w["name"], w["round"], w["status"], w.get("parent"), ident),
                )
            db.execute(
                "CREATE INDEX IF NOT EXISTS runs_owner_updated ON runs(owner,updated DESC)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS events(run_id TEXT NOT NULL,seq INTEGER NOT NULL,data TEXT NOT NULL,PRIMARY KEY(run_id,seq))"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,run_id TEXT NOT NULL,operation TEXT NOT NULL,body TEXT NOT NULL,request_key TEXT NOT NULL,status TEXT NOT NULL,error TEXT,created REAL NOT NULL,updated REAL NOT NULL,UNIQUE(owner,request_key))"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS jobs_active_run ON jobs(run_id) WHERE status IN ('queued','running')"
            )
            db.execute("CREATE INDEX IF NOT EXISTS jobs_owner ON jobs(owner,id)")
            job_columns = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            if "stop_requested" not in job_columns:
                db.execute(
                    "ALTER TABLE jobs ADD COLUMN stop_requested INTEGER NOT NULL DEFAULT 0"
                )
            if "result" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN result TEXT")
            db.execute(
                "UPDATE jobs SET status='interrupted',error='服务重启：调用是否收费可能未知；为避免重复执行，需由用户重新发起。',updated=? WHERE status='running'",
                (time.time(),),
            )

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @contextmanager
    def mutation(self, ident):
        with self.guard:
            lock = self.locks.setdefault(ident, threading.Lock())
            if not lock.acquire(blocking=False):
                raise Busy("此对局已有操作正在执行，请等待完成后再试。")
        try:
            yield
        finally:
            with self.guard:
                lock.release()
                if self.locks.get(ident) is lock:
                    del self.locks[ident]

    def put(self, owner, w):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT owner,revision FROM runs WHERE id=?", (w["id"],)
            ).fetchone()
            expected = w.get("revision", 0)
            if row and (row[0] != owner or row[1] != expected):
                raise Busy("对局版本已变化，请刷新后重试，未覆盖其他写入。")
            revision = (row[1] if row else 0) + 1
            data = {**w, "revision": revision}
            db.execute(
                "INSERT INTO runs(id,owner,data,revision,name,round,status,parent) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,revision=excluded.revision,name=excluded.name,round=excluded.round,status=excluded.status,parent=excluded.parent,updated=CURRENT_TIMESTAMP",
                (
                    w["id"],
                    owner,
                    json.dumps(data, ensure_ascii=False),
                    revision,
                    w["name"],
                    w["round"],
                    w["status"],
                    w.get("parent"),
                ),
            )
            count = db.execute(
                "SELECT COALESCE(MAX(seq),0) FROM events WHERE run_id=?", (w["id"],)
            ).fetchone()[0]
            db.executemany(
                "INSERT INTO events(run_id,seq,data) VALUES(?,?,?)",
                [
                    (w["id"], i + 1, json.dumps(e, ensure_ascii=False))
                    for i, e in enumerate(w["events"])
                    if i >= count
                ],
            )
        w["revision"] = revision

    def get(self, owner, ident):
        with self.db() as db:
            row = db.execute(
                "SELECT data,revision FROM runs WHERE id=? AND owner=?", (ident, owner)
            ).fetchone()
        if not row:
            raise KeyError("对局不存在或不属于当前浏览器会话。")
        from .scenarios import ensure

        w = ensure(json.loads(row[0]))
        w["revision"] = row[1]
        return w

    def list(self, owner):
        with self.db() as db:
            rows = db.execute(
                "SELECT id,name,round,status,parent FROM runs WHERE owner=? ORDER BY updated DESC,rowid DESC LIMIT 50",
                (owner,),
            ).fetchall()
        return [
            dict(zip(("id", "name", "round", "status", "parent"), row)) for row in rows
        ]

    def events(self, owner, ident, after=0, limit=100):
        with self.db() as db:
            if not db.execute(
                "SELECT 1 FROM runs WHERE id=? AND owner=?", (ident, owner)
            ).fetchone():
                raise KeyError("对局不存在。")
            rows = db.execute(
                "SELECT data FROM events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                (ident, after, min(100, limit)),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def enqueue(self, owner, ident, operation, body, request_key):
        current = self.get(owner, ident)
        requested_revision = body.get("expected_revision")
        body = {**body, "expected_revision": current["revision"]}
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,run_id,operation FROM jobs WHERE owner=? AND request_key=?",
                (owner, request_key),
            ).fetchone()
            if row:
                if row[1] != ident or row[2] != operation:
                    raise Busy("幂等键已用于其他命令。")
                return self.job(owner, row[0])
            if (
                requested_revision is not None
                and requested_revision != current["revision"]
            ):
                raise Busy("页面状态已过期，请刷新后重新发起。")
            if (
                db.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')"
                ).fetchone()[0]
                >= 64
            ):
                raise Busy("后台任务队列已满，请稍后重试。")
            jid = uuid.uuid4().hex
            now = time.time()
            try:
                db.execute(
                    "INSERT INTO jobs(id,owner,run_id,operation,body,request_key,status,error,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        jid,
                        owner,
                        ident,
                        operation,
                        json.dumps(body, ensure_ascii=False),
                        request_key,
                        "queued",
                        None,
                        now,
                        now,
                    ),
                )
            except sqlite3.IntegrityError:
                raise Busy("本局已有等待或执行中的任务。") from None
        return self.job(owner, jid)

    def job(self, owner, jid):
        with self.db() as db:
            row = db.execute(
                "SELECT id,run_id,operation,status,error,created,updated,stop_requested,result FROM jobs WHERE id=? AND owner=?",
                (jid, owner),
            ).fetchone()
        if not row:
            raise KeyError("任务不存在。")
        return dict(
            zip(
                (
                    "id",
                    "run_id",
                    "operation",
                    "status",
                    "error",
                    "created",
                    "updated",
                    "stop_requested",
                    "result",
                ),
                row,
            )
        )

    def claim(self):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id,owner,run_id,operation,body FROM jobs WHERE status='queued' ORDER BY created LIMIT 1"
            ).fetchone()
            if row:
                db.execute(
                    "UPDATE jobs SET status='running',updated=? WHERE id=?",
                    (time.time(), row[0]),
                )
        return row

    def finish_job(self, jid, error=None, result=None):
        with self.db() as db:
            db.execute(
                "UPDATE jobs SET status=?,error=?,updated=?,result=? WHERE id=?",
                (
                    "failed" if error else "succeeded",
                    error,
                    time.time(),
                    json.dumps(result, ensure_ascii=False) if result else None,
                    jid,
                ),
            )

    def request_pause(self, owner, jid):
        self.job(owner, jid)
        with self.db() as db:
            db.execute(
                "UPDATE jobs SET stop_requested=1 WHERE id=? AND owner=? AND status IN ('queued','running')",
                (jid, owner),
            )
        return self.job(owner, jid)

    def jobs(self, owner, ident):
        self.get(owner, ident)
        with self.db() as db:
            rows = db.execute(
                "SELECT id FROM jobs WHERE owner=? AND run_id=? ORDER BY created DESC LIMIT 10",
                (owner, ident),
            ).fetchall()
        return [self.job(owner, r[0]) for r in rows]
