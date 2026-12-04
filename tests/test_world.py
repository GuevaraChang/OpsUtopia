import copy
import tempfile
import unittest
from pathlib import Path
from opsutopia import world
from opsutopia.server import App
from opsutopia.agents import ModelError


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.w = world.new_world()

    def action(
        self,
        role,
        kind,
        target="SRV-01",
        rack="B",
        message="记录明确的操作范围与证据。",
    ):
        return world.execute(
            self.w,
            role,
            {"type": kind, "target": target, "rack": rack, "message": message},
        )

    def deliver(self, ident):
        self.action("facilities", "approve", ident)
        self.action("systems", "install", ident)
        self.action("network", "configure", ident)
        self.action("systems", "baseline", ident)
        self.action("security", "secure", ident)
        self.action("director", "verify", ident)

    def finding(self, ev, version=1):
        return {
            "summary": "对证据进行检查。",
            "findings": [
                {
                    "actor": "systems",
                    "policy_id": "P1",
                    "policy_version": version,
                    "evidence": [ev["id"]],
                    "reason": "安装前没有动力专业意见。",
                    "penalty": 5,
                }
            ],
        }

    def test_actual_delivery_and_budget(self):
        self.deliver("SRV-01")
        self.deliver("SRV-02")
        self.assertEqual(world.summary(self.w)["delivered"], 2)
        self.assertEqual(self.w["spent"], 1200)

    def test_approval_is_not_a_hardcoded_gate(self):
        self.action("systems", "install")
        self.assertEqual(self.w["assets"][0]["rack"], "B")

    def test_install_overload_is_real_consequence(self):
        self.action("systems", "install", "SRV-01", "A")
        ev = self.action("systems", "install", "SRV-02", "A")
        self.assertIn("超载", ev["result"])
        self.assertEqual(world.summary(self.w)["overloaded"], ["A"])
        with self.assertRaises(world.InvalidAction):
            self.action("director", "verify")

    def test_relocation_clears_network_and_verification(self):
        self.deliver("SRV-01")
        self.action("systems", "install", "SRV-01", "A")
        self.assertFalse(self.w["assets"][0]["network"])
        self.assertFalse(self.w["assets"][0]["verified"])

    def test_role_tools_enforced(self):
        with self.assertRaises(world.InvalidAction):
            self.action("network", "baseline")

    def test_early_verification_rejected(self):
        with self.assertRaises(world.InvalidAction):
            self.action("director", "verify")

    def test_budget_and_double_install(self):
        self.w["budget"] = 200
        with self.assertRaises(world.InvalidAction):
            self.action("systems", "install")
        self.assertIsNone(self.w["assets"][0]["rack"])
        self.assertEqual(self.w["spent"], 0)

    def test_unpublished_capacity_is_private(self):
        self.assertNotIn("actual_kw", world.actor_view(self.w, "network")["racks"]["A"])
        self.assertEqual(
            world.actor_view(self.w, "facilities")["racks"]["A"]["actual_kw"], 1
        )
        self.action("facilities", "inspect", "A")
        self.assertEqual(
            world.actor_view(self.w, "network")["racks"]["A"]["actual_kw"], 1
        )

    def test_new_policy_preserves_history(self):
        before = copy.deepcopy(self.w["policies"])
        world.revise_policies(
            self.w, [{"title": "新制度", "text": "允许限定范围的例外。"}]
        )
        self.assertEqual(self.w["policy_history"][0]["policies"], before)
        self.assertEqual(self.w["events"][-1]["policy_version"], 2)

    def test_auditor_cannot_fabricate_evidence(self):
        ev = self.action("systems", "install")
        report = self.finding(ev)
        report["findings"][0]["evidence"] = ["E999"]
        with self.assertRaises(world.InvalidAction):
            world.register_findings(self.w, report, len(self.w["events"]))
        self.assertFalse(self.w["findings"])

    def test_audit_cannot_apply_new_policy_to_old_action(self):
        ev = self.action("systems", "install")
        world.revise_policies(self.w, [{"title": "更严", "text": "必须逐一签字。"}])
        with self.assertRaises(world.InvalidAction):
            world.register_findings(self.w, self.finding(ev, 2), len(self.w["events"]))

    def test_dedup_penalty_reversible_and_appeal(self):
        ev = self.action("systems", "install")
        r = self.finding(ev)
        world.register_findings(self.w, r, len(self.w["events"]))
        world.register_findings(self.w, r, len(self.w["events"]))
        self.assertEqual(len(self.w["findings"]), 1)
        self.assertEqual(self.w["roles"]["systems"]["score"], 100)
        world.adjudicate(self.w, "F1", "confirmed", "证据充分。")
        world.adjudicate(self.w, "F1", "confirmed", "再次确认。")
        self.assertEqual(self.w["roles"]["systems"]["score"], 95)
        self.action("systems", "appeal", "F1")
        self.assertEqual(len(self.w["findings"][0]["appeals"]), 1)
        world.adjudicate(self.w, "F1", "dismissed", "采纳申诉。")
        self.assertEqual(self.w["roles"]["systems"]["score"], 100)

    def test_round_deadline(self):
        for _ in range(60):
            world.advance(self.w)
        self.assertEqual(self.w["status"], "ended")
        with self.assertRaises(world.InvalidAction):
            self.action("network", "say", "all")


class FakeProvider:
    def __init__(self, fail=False):
        self.fail = fail

    def complete(self, system, payload):
        if self.fail:
            raise ModelError("服务暂不可用。")
        return {
            "action": {"type": "say", "target": "all", "message": "提出 B 柜协作方案。"}
        }, 100


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = App(Path(self.temp.name) / "test.sqlite", lambda cfg: FakeProvider())
        self.owner = "owner-one"
        self.w = self.app.api(self.owner, "POST", "/api/runs", {"mode": "ai"})
        self.path = "/api/runs/" + self.w["id"]

    def tearDown(self):
        self.temp.cleanup()

    def call(self, op, body=None):
        return self.app.api(self.owner, "POST", self.path + "/" + op, body or {})

    def test_ai_action_is_applied_and_metered(self):
        w = self.call("step")
        self.assertEqual(w["cursor"], 1)
        self.assertEqual(w["calls"], 1)
        self.assertEqual(w["tokens"], 100)
        self.assertEqual(w["events"][-1]["source"], "ai")

    def test_provider_failure_does_not_advance_or_fake(self):
        self.app.provider_factory = lambda cfg: FakeProvider(True)
        with self.assertRaises(ModelError):
            self.call("step")
        w = self.app.store.get(self.owner, self.w["id"])
        self.assertEqual(w["cursor"], 0)
        self.assertEqual(w["calls"], 1)
        self.assertEqual(len(w["events"]), 1)

    def test_model_cannot_invent_tool(self):
        class Bad:
            def complete(self, *args):
                return {"action": {"type": "set_score", "message": "给自己满分"}}, 20

        self.app.provider_factory = lambda cfg: Bad()
        with self.assertRaises(world.InvalidAction):
            self.call("step")
        w = self.app.store.get(self.owner, self.w["id"])
        self.assertEqual(w["cursor"], 0)
        self.assertEqual(w["tokens"], 40)
        self.assertEqual(w["calls"], 2)

    def test_human_and_ai_turn_ownership(self):
        self.call("control", {"humans": ["network"]})
        with self.assertRaises(ValueError):
            self.call("step")
        w = self.call(
            "action",
            {"action": {"type": "say", "target": "all", "message": "由我接管网络。"}},
        )
        self.assertEqual(w["cursor"], 1)
        with self.assertRaises(ValueError):
            self.call("action", {"action": {"type": "wait", "message": "跳过"}})

    def test_session_isolation(self):
        with self.assertRaises(KeyError):
            self.app.api("owner-two", "GET", self.path, {})

    def test_fork_is_independent(self):
        branch = self.call("fork")
        self.assertEqual(branch["parent"], self.w["id"])
        world.revise_policies(branch, [{"title": "分支", "text": "新的实验制度"}])
        self.app.store.put(self.owner, branch)
        original = self.app.store.get(self.owner, self.w["id"])
        self.assertEqual(original["policy_version"], 1)
        self.assertIsNone(original["parent"])

    def test_request_budget(self):
        w = self.app.store.get(self.owner, self.w["id"])
        w["calls"] = 80
        self.app.store.put(self.owner, w)
        with self.assertRaises(ValueError):
            self.call("step")
        self.assertEqual(self.app.store.get(self.owner, w["id"])["calls"], 80)

    def test_secrets_never_in_bootstrap_or_world(self):
        self.app.api(
            self.owner,
            "POST",
            "/api/config",
            {"key": "private-test-value", "model": "deepseek-flash"},
        )
        import json

        self.assertNotIn(
            "private-test-value",
            json.dumps(self.app.api(self.owner, "GET", "/api/bootstrap", {})),
        )
        self.assertNotIn(
            "private-test-value",
            json.dumps(self.app.api(self.owner, "GET", self.path, {})),
        )

    def test_mutation_lock(self):
        from opsutopia.storage import Busy

        with self.app.store.mutation(self.w["id"]):
            with self.assertRaises(Busy):
                self.call("step")


if __name__ == "__main__":
    unittest.main()
