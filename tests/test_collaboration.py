import copy
import tempfile
import unittest
from pathlib import Path
from opsutopia import world, scenarios
from opsutopia.core import collaboration
from opsutopia.storage import Store, Busy


class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.w = world.new_world(mode="manual", scenario_id="product-studio")

    def act(self, role, kind, **kw):
        return world.execute(
            self.w, role, {"type": kind, "message": "明确的行动理由与证据。", **kw}
        )

    def draft(self, kind="proposal"):
        self.act(
            "product",
            "draft",
            document_type=kind,
            title="联合发布方案",
            content="范围、职责、流程与验收条件。",
            evidence=["E1"],
        )

    def support(self):
        for role in scenarios.order(self.w):
            self.act(role, "review", target="D1", stance="support")

    def test_scenario_is_not_operations_alias(self):
        self.assertIn("engineering", scenarios.roles(self.w))
        self.assertNotIn("network", scenarios.roles(self.w))
        self.assertNotIn("install", world.action_catalog(self.w))
        self.assertEqual(self.w["assets"], [])

    def test_cannot_forge_consensus(self):
        self.draft()
        self.act("product", "review", target="D1", stance="support")
        with self.assertRaises(world.InvalidAction):
            self.act("product", "publish", target="D1")

    def test_objecting_vote_blocks_publish(self):
        self.draft()
        self.support()
        self.act("legal", "review", target="D1", stance="object")
        with self.assertRaises(world.InvalidAction):
            self.act("product", "publish", target="D1")

    def test_revise_resets_votes_preserves_history(self):
        self.draft()
        self.support()
        self.act(
            "design", "revise", target="D1", content="修订后的完整方案。", evidence=[]
        )
        d = self.w["documents"][0]
        self.assertEqual(d["version"], 2)
        self.assertFalse(d["reviews"])
        self.assertEqual(len(d["history"][0]["reviews"]), 5)

    def test_policy_needs_explicit_human_adoption(self):
        self.draft("policy")
        self.support()
        self.act("product", "publish", target="D1")
        self.assertEqual(self.w["policy_version"], 1)
        with self.assertRaises(world.InvalidAction):
            collaboration.adopt(self.w, "D1", 9)
        collaboration.adopt(self.w, "D1", 1)
        self.assertEqual(self.w["policy_version"], 2)
        with self.assertRaises(world.InvalidAction):
            collaboration.adopt(self.w, "D1", 1)

    def test_document_evidence_is_real(self):
        with self.assertRaises(world.InvalidAction):
            self.act(
                "product",
                "draft",
                document_type="decision",
                title="伪造",
                content="内容",
                evidence=["E999"],
            )

    def test_ticket_dependencies_and_ownership(self):
        self.act(
            "product",
            "ticket_create",
            title="验收",
            content="定义验收条件",
            assignee="quality",
            dependencies=[],
        )
        self.act(
            "product",
            "ticket_create",
            title="实现",
            content="按验收实现",
            assignee="engineering",
            dependencies=["T1"],
        )
        with self.assertRaises(world.InvalidAction):
            self.act("product", "ticket_update", target="T1", status="done")
        with self.assertRaises(world.InvalidAction):
            self.act("engineering", "ticket_update", target="T2", status="done")
        self.act("quality", "ticket_update", target="T1", status="done")
        self.act("engineering", "ticket_update", target="T2", status="done")
        self.assertEqual(self.w["tickets"][1]["status"], "done")

    def test_private_context_and_memory(self):
        self.act("product", "say", target="all", public_plan="先确认范围，再共同审阅。")
        v = world.actor_view(self.w, "product")
        self.assertEqual(
            self.w["agent_state"]["product"]["plan"], "先确认范围，再共同审阅。"
        )
        self.assertNotIn("roles", v["scenario"])
        self.assertNotIn("手机号", str(v["scenario"]))

    def test_direct_message_wakes_target(self):
        w = world.new_world(mode="ai", scenario_id="product-studio")
        world.execute(
            w,
            "product",
            {"type": "say", "target": "legal", "message": "请确认隐私边界。"},
            "ai",
        )
        world.advance(w)
        self.assertEqual(scenarios.order(w)[w["cursor"]], "legal")

    def test_legacy_migration(self):
        for key in ("scenario", "agent_state", "documents", "tickets", "scheduler"):
            self.w.pop(key)
        scenarios.ensure(self.w)
        self.assertEqual(self.w["scenario"]["id"], "datacenter")


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "test.db")
        self.w = world.new_world()
        self.store.put("one", self.w)

    def tearDown(self):
        self.temp.cleanup()

    def test_compare_and_swap_and_paged_events(self):
        stale = self.store.get("one", self.w["id"])
        self.w["name"] = "新名字"
        self.store.put("one", self.w)
        with self.assertRaises(Busy):
            self.store.put("one", stale)
        self.assertEqual(self.store.events("one", self.w["id"])[0]["id"], "E1")
        self.assertEqual(self.store.events("one", self.w["id"], 1), [])

    def test_idempotency_and_queue_exclusion(self):
        j = self.store.enqueue("one", self.w["id"], "step", {}, "request-one")
        self.assertEqual(
            j["id"],
            self.store.enqueue("one", self.w["id"], "step", {}, "request-one")["id"],
        )
        with self.assertRaises(Busy):
            self.store.enqueue("one", self.w["id"], "step", {}, "request-two")
        row = self.store.claim()
        self.assertEqual(row[0], j["id"])
        self.assertIn("expected_revision", row[4])
        self.store.finish_job(j["id"])
        self.assertEqual(self.store.job("one", j["id"])["status"], "succeeded")

    def test_interrupted_not_automatically_replayed(self):
        j = self.store.enqueue("one", self.w["id"], "step", {}, "request-one")
        self.store.claim()
        restored = Store(self.store.path)
        self.assertEqual(restored.job("one", j["id"])["status"], "interrupted")
        self.assertIsNone(restored.claim())

    def test_job_session_isolation(self):
        j = self.store.enqueue("one", self.w["id"], "step", {}, "request-one")
        with self.assertRaises(KeyError):
            self.store.job("two", j["id"])


if __name__ == "__main__":
    unittest.main()


class ExtensionTests(unittest.TestCase):
    def test_install_third_scenario_without_engine_edits(self):
        import json
        from unittest.mock import patch

        spec = scenarios.load("product-studio")
        spec["id"] = "community-event"
        spec["name"] = "社区活动"
        spec["roles"] = {k: spec["roles"][k] for k in ("product", "design", "quality")}
        spec["required_reviews"] = list(spec["roles"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "community-event.json").write_text(json.dumps(spec))
            with patch.object(scenarios, "ROOT", root):
                w = world.new_world(scenario_id="community-event")
                self.assertEqual(len(scenarios.roles(w)), 3)
                self.assertEqual(scenarios.catalog()[0]["id"], "community-event")
                self.assertNotIn("install", world.action_catalog(w))

    def test_query_result_continues_agent_without_external_wakeup(self):
        w = world.new_world(mode="ai", scenario_id="product-studio")
        world.execute(
            w,
            "product",
            {"type": "query", "target": "documents", "message": "先查看已有方案。"},
            "ai",
        )
        world.advance(w)
        self.assertIn("product", w["scheduler"]["ready"])
        self.assertIn("last_tool_result", world.actor_view(w, "product"))

    def test_ready_publish_is_affordance_not_automatic_consensus(self):
        w = world.new_world(mode="manual", scenario_id="product-studio")
        world.execute(
            w,
            "product",
            {
                "type": "draft",
                "document_type": "procedure",
                "title": "流程",
                "content": "明确分工和验收。",
                "message": "起草流程。",
            },
        )
        for r in scenarios.roles(w):
            world.execute(
                w,
                r,
                {
                    "type": "review",
                    "target": "D1",
                    "stance": "support",
                    "message": "支持当前版本。",
                },
            )
        self.assertEqual(w["documents"][0]["status"], "draft")
        self.assertTrue(
            any(
                a["type"] == "publish"
                for a in world.actor_view(w, "product")["ready_actions"]
            )
        )

    def test_future_schema_rejected(self):
        with self.assertRaises(ValueError):
            scenarios.ensure({"schema_version": 99})

    def test_public_plan_can_supply_public_action_reason(self):
        from opsutopia.agents import actor_decision

        class Provider:
            def complete(self, *args):
                return {
                    "public_plan": "先查看完整方案再审阅。",
                    "action": {"type": "query", "target": "documents"},
                }, 10

        action, _ = actor_decision(Provider(), world.new_world(), "network")
        self.assertEqual(action["message"], "先查看完整方案再审阅。")
