"""Bounded single-instance worker adapter. Model calls run outside HTTP request lifetime."""

import json
import threading
from .tracing import trace
from ..agents import ModelError
from ..storage import Busy


class JobRunner:
    def __init__(self, app, workers=2):
        self.app = app
        self.stop = threading.Event()
        self.threads = []
        for i in range(workers):
            t = threading.Thread(target=self.work, name=f"ops-worker-{i}", daemon=True)
            t.start()
            self.threads.append(t)

    def work(self):
        while not self.stop.is_set():
            row = self.app.store.claim()
            if not row:
                self.stop.wait(0.2)
                continue
            jid, owner, ident, operation, body = row
            try:
                with trace(jid):
                    self.app.api(
                        owner,
                        "POST",
                        f"/api/runs/{ident}/{operation}",
                        json.loads(body),
                    )
            except (ValueError, ModelError, Busy) as e:
                self.app.store.finish_job(jid, str(e)[:1800])
            except Exception:
                self.app.store.finish_job(
                    jid, "任务执行失败，未公开内部信息。请刷新核对状态后重试。"
                )
            else:
                self.app.store.finish_job(jid)

    def close(self):
        self.stop.set()
        for t in self.threads:
            t.join(timeout=1)
