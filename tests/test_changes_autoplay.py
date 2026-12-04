import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from opsutopia import world
from opsutopia.core import governance
from opsutopia.server import App
from opsutopia.asgi import create_app


class ChangeTests(unittest.TestCase):
    def setUp(self):
        self.w = world.new_world(mode="manual", scenario_id="datacenter-negotiation")

    def act(self, role, kind, **kw):
        return world.execute(
            self.w,
            role,
            {"type": kind, "message": "有依据的专业意见与实施说明。", **kw},
        )

    def submit(self):
        self.act(
            "network",
            "ticket_create",
            title="批量交付",
            content="实施两台并验收",
            assignee="systems",
        )
        self.act(
            "network",
            "change_submit",
            title="B柜批量变更",
            content="隔离443，有回滚；明确各岗责任",
            targets=["SRV-01", "SRV-02"],
            operations=["install", "configure", "baseline", "secure"],
            rack="B",
            due_round=12,
            ticket_id="T1",
        )

    def approve(self):
        for r in ["facilities", "security", "director"]:
            self.act(r, "change_review", target="CR1", stance="approve")
        self.act("systems", "ticket_update", target="T1", status="in_progress")

    def test_budget_requires_split_racks(self):
        self.assertEqual(self.w["budget"], 1100)
        self.act("systems", "install", target="SRV-01", rack="B")
        with self.assertRaises(world.InvalidAction):
            self.act("facilities", "install", target="SRV-02", rack="B")
        self.act("facilities", "install", target="SRV-02", rack="A")
        self.assertEqual(self.w["spent"], 1000)
        self.assertTrue(all(world.healthy(self.w, a) for a in self.w["assets"]))

    def test_scoped_execution_and_revision_invalidation(self):
        cfg = copy.deepcopy(self.w["governance"]["config"])
        cfg["workflow"]["enforce"] = True
        governance.publish(self.w, cfg)
        self.submit()
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "install", target="SRV-01", rack="B", change_id="CR1")
        self.act("security", "change_review", target="CR1", stance="conditional")
        self.assertEqual(
            self.w["changes"][0]["reviews"]["security"]["stance"], "conditional"
        )
        self.approve()
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "install", target="SRV-01", rack="A", change_id="CR1")
        e = self.act("systems", "install", target="SRV-01", rack="B", change_id="CR1")
        self.assertTrue(e["change_authorization"]["authorized"])
        self.assertEqual(len(self.w["changes"][0]["executions"]), 1)
        self.act("network", "change_revise", target="CR1", content="加入第二批责任说明")
        self.assertEqual(self.w["changes"][0]["reviews"], {})
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "install", target="SRV-02", rack="B", change_id="CR1")
        self.assertEqual(self.w["changes"][0]["history"][0]["version"], 1)

    def test_monitored_bypass_is_evidence_not_auto_penalty(self):
        e = self.act("systems", "install", target="SRV-01", rack="B")
        self.assertFalse(e["change_authorization"]["authorized"])
        self.assertEqual(self.w["roles"]["systems"]["score"], 100)
        self.assertEqual(self.w["assets"][0]["rack"], "B")

    def test_deadline_and_author_boundaries(self):
        self.submit()
        self.approve()
        with self.assertRaises(world.InvalidAction):
            self.act("security", "change_revise", target="CR1", content="冒充提交人")
        with self.assertRaises(world.InvalidAction):
            self.act("network", "change_review", target="CR1", stance="approve")
        self.w["round"] = 13
        self.assertFalse(
            __import__("opsutopia.core.changes", fromlist=["approved"]).approved(
                self.w, self.w["changes"][0]
            )
        )

    def test_invalid_scope_is_atomic(self):
        self.act(
            "network", "ticket_create", title="任务", content="实施", assignee="systems"
        )
        with self.assertRaises(world.InvalidAction):
            self.act(
                "network",
                "change_submit",
                title="变更",
                content="实施",
                targets=[{}],
                operations=["install"],
                rack="B",
                ticket_id="T1",
                due_round=4,
            )
        self.assertEqual(self.w["changes"], [])


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.release.set()
        outer = self

        class Provider:
            def complete(self, system, payload):
                outer.entered.set()
                outer.release.wait(5)
                return {
                    "action": {
                        "type": "say",
                        "target": "all",
                        "message": "先共享事实并协调各岗条件。",
                    }
                }, 3

        self.service = App(Path(self.temp.name) / "db", lambda cfg: Provider())
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()
        self.w = self.client.post("/api/runs", json={"mode": "ai"}).json()

    def tearDown(self):
        self.release.set()
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def enqueue(self, steps=3):
        r = self.client.post(
            "/api/runs/" + self.w["id"] + "/jobs",
            json={
                "operation": "autoplay",
                "max_steps": steps,
                "expected_revision": self.w["revision"],
            },
            headers={"Idempotency-Key": "auto-test-key"},
        )
        self.assertEqual(r.status_code, 202)
        return r.json()

    def wait(self, jid):
        for _ in range(150):
            j = self.client.get("/api/jobs/" + jid).json()
            if j["status"] not in ["queued", "running"]:
                return j
            time.sleep(0.02)
        self.fail("autoplay not finished")

    def test_one_request_executes_multiple_actions_and_caps(self):
        j = self.enqueue()
        end = self.wait(j["id"])
        self.assertEqual(end["status"], "succeeded")
        self.assertEqual(json.loads(end["result"])["actions"], 3)
        w = self.client.get("/api/runs/" + self.w["id"]).json()
        self.assertEqual(w["calls"], 3)

    def test_pause_during_model_call_no_extra_action(self):
        self.release.clear()
        j = self.enqueue(10)
        self.assertTrue(self.entered.wait(2))
        other = TestClient(self.client.app)
        self.assertEqual(
            other.post("/api/jobs/" + j["id"] + "/pause", json={}).status_code, 404
        )
        self.assertEqual(
            self.client.post("/api/jobs/" + j["id"] + "/pause", json={}).status_code,
            200,
        )
        self.release.set()
        end = self.wait(j["id"])
        result = json.loads(end["result"])
        self.assertEqual(result, {"reason": "玩家暂停", "actions": 1})
        self.assertEqual(
            self.client.get("/api/runs/" + self.w["id"]).json()["calls"], 1
        )

    def test_human_role_stops_before_model_call(self):
        self.client.post(
            "/api/runs/" + self.w["id"] + "/control", json={"humans": ["network"]}
        )
        self.w = self.client.get("/api/runs/" + self.w["id"]).json()
        end = self.wait(self.enqueue()["id"])
        self.assertEqual(json.loads(end["result"])["reason"], "等待人工岗位")
        self.assertEqual(
            self.client.get("/api/runs/" + self.w["id"]).json()["calls"], 0
        )
