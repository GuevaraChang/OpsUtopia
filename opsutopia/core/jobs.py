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
            result = None
            try:
                with trace(jid):
                    if operation == "autoplay":
                        result = self.autoplay(jid, owner, ident, json.loads(body))
                    else:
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
                self.app.store.finish_job(jid, result=result)

    def autoplay(self, jid, owner, ident, body):
        from .. import scenarios, world

        actions = 0
        reason = "行动上限"
        for _ in range(body.get("max_steps", 80)):
            if self.stop.is_set():
                raise ValueError("服务停止，自动运行已中断；请核对后重新开始。")
            if self.app.store.job(owner, jid)["stop_requested"]:
                reason = "玩家暂停"
                break
            w = self.app.store.get(owner, ident)
            if actions == 0 and w["revision"] != body.get(
                "expected_revision", w["revision"]
            ):
                raise Busy("页面状态已过期，请刷新后启动。")
            if w["status"] != "active":
                reason = "实验已结束"
                break
            metric = world.summary(w)
            if w["scenario"]["domain"] == "datacenter" and metric["delivered"] >= 2:
                if w["governance"]["config"]["workflow"]["enabled"] and any(
                    t["status"] != "done" for t in w["tickets"]
                ):
                    pass  # Give agents a chance to close actual tickets after verification.
                else:
                    reason = "交付完成"
                    break
            if w["calls"] >= w["max_calls"]:
                reason = "模型请求额度用尽"
                break
            if scenarios.order(w)[w["cursor"]] in w["humans"]:
                reason = "等待人工岗位"
                break
            if w["scheduler"]["mode"] == "event" and not w["scheduler"]["ready"]:
                reason = "全部角色等待，需新指令"
                break
            self.app.api(
                owner,
                "POST",
                f"/api/runs/{ident}/step",
                {"expected_revision": w["revision"]},
            )
            actions += 1
        return {"reason": reason, "actions": actions}

    def close(self):
        self.stop.set()
        for t in self.threads:
            t.join(timeout=1)
