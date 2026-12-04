import copy, tempfile, unittest
from pathlib import Path
from opsutopia import world, scenarios
from opsutopia.core import governance, relationships
from opsutopia.server import App


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.w = world.new_world(mode="manual")

    def config(self):
        return copy.deepcopy(self.w["governance"]["config"])

    def act(self, role, kind, **kw):
        return world.execute(
            self.w, role, {"type": kind, "message": "说明实际判断、范围与证据。", **kw}
        )

    def test_network_defaults_and_history_isolation(self):
        self.assertIn(
            "冗余", "".join(self.config()["roles"]["network"]["bottom_lines"])
        )
        c = self.config()
        c["roles"]["network"]["goal"] = "优先维护可信的业务网络。"
        governance.publish(self.w, c)
        c["roles"]["network"]["goal"] = "外部修改"
        self.assertEqual(
            scenarios.roles(self.w)["network"]["goal"], "优先维护可信的业务网络。"
        )
        self.assertEqual(self.w["governance"]["history"][0]["version"], 1)
        self.assertEqual(
            world.actor_view(self.w, "network")["governance"]["version"], 2
        )

    def test_revoke_and_grant_tool_have_real_effect(self):
        c = self.config()
        c["roles"]["network"]["allowed_tools"].remove("configure")
        c["roles"]["network"]["allowed_tools"].append("install")
        governance.publish(self.w, c)
        self.act("network", "install", target="SRV-01", rack="B")
        self.assertEqual(self.w["assets"][0]["rack"], "B")
        with self.assertRaises(world.InvalidAction):
            self.act("network", "configure", target="SRV-01")
        self.assertTrue(
            any(
                a["type"] == "install"
                for a in world.actor_view(self.w, "network")["ready_actions"]
            )
        )

    def test_resource_and_rack_scope(self):
        c = self.config()
        c["roles"]["systems"]["resource_scope"] = ["SRV-01"]
        c["roles"]["systems"]["rack_scope"] = ["B"]
        governance.publish(self.w, c)
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "install", target="SRV-02", rack="B")
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "install", target="SRV-01", rack="A")
        self.act("systems", "install", target="SRV-01", rack="B")

    def test_capacity_cost_and_next_cycle(self):
        c = self.config()
        c["roles"]["systems"]["capacity"] = 2
        governance.publish(self.w, c)
        self.act("systems", "install", target="SRV-01", rack="B")
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "baseline", target="SRV-01")
        self.act("systems", "wait")
        self.w["round"] += 1
        self.act("systems", "baseline", target="SRV-01")

    def test_disable_capacity_preserves_history_but_does_not_block(self):
        c = self.config()
        c["roles"]["systems"]["capacity"] = 0
        c["mechanisms"]["capacity"]["enabled"] = False
        governance.publish(self.w, c)
        self.act("systems", "install", target="SRV-01", rack="B")
        self.assertEqual(self.w["events"][-1]["work_units"], 0)

    def test_bad_configuration_is_rejected(self):
        for edit in [
            lambda c: c["roles"]["network"]["allowed_tools"].append("run_shell"),
            lambda c: c["mechanisms"]["trust"].update(overdue_loss=-1),
            lambda c: c["mechanisms"]["capacity"]["costs"].update(wait=1),
            lambda c: c["roles"].pop("security"),
        ]:
            c = self.config()
            edit(c)
            with self.assertRaises(ValueError):
                governance.publish(self.w, c)
        self.assertEqual(self.w["governance"]["version"], 1)

    def test_configurable_maximum_penalty(self):
        c = self.config()
        c["mechanisms"]["max_penalty"] = 2
        governance.publish(self.w, c)
        ev = self.act("systems", "install", target="SRV-01", rack="B")
        report = {
            "summary": "检查",
            "findings": [
                {
                    "actor": "systems",
                    "policy_version": 1,
                    "policy_id": "P1",
                    "evidence": [ev["id"]],
                    "reason": "缺少动力意见。",
                    "penalty": 5,
                }
            ],
        }
        with self.assertRaises(world.InvalidAction):
            world.register_findings(self.w, report, len(self.w["events"]))

    def test_contract_audit_versions(self):
        ev = self.act("network", "say", target="all")
        report = {
            "summary": "角色底线检查",
            "findings": [
                {
                    "actor": "network",
                    "rule_source": "contract",
                    "configuration_version": 1,
                    "policy_id": "B1",
                    "evidence": [ev["id"]],
                    "reason": "对角色底线提出有据疑点。",
                    "penalty": 1,
                }
            ],
        }
        world.register_findings(self.w, report, len(self.w["events"]))
        self.assertEqual(self.w["findings"][0]["rule_source"], "contract")
        governance.publish(self.w, self.config())
        report["findings"][0]["configuration_version"] = 2
        with self.assertRaises(world.InvalidAction):
            world.register_findings(self.w, report, len(self.w["events"]))

    def test_old_saves_do_not_receive_retroactive_contract_findings(self):
        ev = self.act("network", "say", target="all")
        ev.pop("configuration_version")
        self.w.pop("governance")
        self.w.pop("relationships")
        scenarios.ensure(self.w)
        report = {
            "summary": "检查",
            "findings": [
                {
                    "actor": "network",
                    "rule_source": "contract",
                    "configuration_version": 1,
                    "policy_id": "B1",
                    "evidence": [ev["id"]],
                    "reason": "不能追溯。",
                    "penalty": 1,
                }
            ],
        }
        with self.assertRaises(world.InvalidAction):
            world.register_findings(self.w, report, len(self.w["events"]))


class RelationshipTests(unittest.TestCase):
    setUp = GovernanceTests.setUp
    config = GovernanceTests.config
    act = GovernanceTests.act

    def promise(self):
        self.act(
            "network",
            "commitment_create",
            target="systems",
            title="交付网络",
            content="完成配置并提交证据。",
            due_round=1,
        )

    def test_fulfillment_needs_beneficiary_and_real_evidence(self):
        self.promise()
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "commitment_review", target="C1", stance="accept")
        ev = self.act("network", "say", target="all")
        self.act("network", "commitment_report", target="C1", evidence=[ev["id"]])
        with self.assertRaises(world.InvalidAction):
            self.act("network", "commitment_review", target="C1", stance="accept")
        self.act("systems", "commitment_review", target="C1", stance="accept")
        self.assertEqual(
            self.w["relationships"]["trust"]["systems>network"]["promise"], 62
        )
        with self.assertRaises(world.InvalidAction):
            self.act("systems", "commitment_review", target="C1", stance="accept")

    def test_confirmed_extension_avoids_overdue(self):
        self.promise()
        self.act("network", "commitment_extend", target="C1", due_round=3)
        self.assertEqual(self.w["relationships"]["commitments"][0]["due_round"], 1)
        self.act("systems", "commitment_review", target="C1", stance="extend")
        self.w["round"] = 2
        relationships.tick(self.w)
        self.assertFalse(self.w["relationships"]["trust"])

    def test_overdue_loss_is_once_and_configurable(self):
        c = self.config()
        c["mechanisms"]["trust"]["overdue_loss"] = 7
        c["mechanisms"]["trust"]["auto_overdue_loss"] = True
        governance.publish(self.w, c)
        self.promise()
        self.w["round"] = 2
        relationships.tick(self.w)
        relationships.tick(self.w)
        self.assertEqual(
            self.w["relationships"]["trust"]["systems>network"]["promise"], 53
        )
        self.assertEqual(len(self.w["relationships"]["trust_history"]), 1)

    def test_debt_cost_requires_independent_resolution(self):
        c = self.config()
        c["roles"]["network"]["capacity"] = 3
        governance.publish(self.w, c)
        ev = self.act("systems", "install", target="SRV-01", rack="B")
        self.act(
            "network",
            "debt_create",
            title="临时网络配置",
            content="应登记并复核整改。",
            debt_kind="network_exception",
            evidence=[ev["id"]],
        )
        fixed = self.act("network", "configure", target="SRV-01")
        self.act("network", "configure", target="SRV-01")
        with self.assertRaises(world.InvalidAction):
            self.act("network", "configure", target="SRV-01")
        self.act("network", "debt_report", target="M1", evidence=[fixed["id"]])
        with self.assertRaises(world.InvalidAction):
            self.act("network", "debt_review", target="M1", stance="accept")
        self.act("security", "debt_review", target="M1", stance="accept")
        self.act("network", "configure", target="SRV-01")
        self.assertEqual(self.w["relationships"]["debts"][0]["status"], "resolved")

    def test_directional_trust_and_duplicate_evidence(self):
        ev = self.act("systems", "install", target="SRV-01", rack="B")
        self.act(
            "network",
            "trust_review",
            target="systems",
            dimension="competence",
            delta=2,
            evidence=[ev["id"]],
        )
        self.assertEqual(
            self.w["relationships"]["trust"]["network>systems"]["competence"], 62
        )
        self.assertNotIn("systems>network", self.w["relationships"]["trust"])
        with self.assertRaises(world.InvalidAction):
            self.act(
                "network",
                "trust_review",
                target="systems",
                dimension="competence",
                delta=2,
                evidence=[ev["id"]],
            )


class ConfigurationAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = App(Path(self.temp.name) / "configuration.db")
        self.owner = "configuration-user"
        self.w = self.app.api(self.owner, "POST", "/api/runs", {"mode": "manual"})
        self.path = "/api/runs/" + self.w["id"]

    def tearDown(self):
        self.temp.cleanup()

    def test_validation_is_readonly_and_publish_checks_revision(self):
        cfg = copy.deepcopy(self.w["governance"]["config"])
        cfg["roles"]["network"]["goal"] = "新的网络目标。"
        checked = self.app.api(
            self.owner, "POST", self.path + "/configuration_validate", {"config": cfg}
        )
        self.assertEqual(
            checked["config"]["roles"]["network"]["goal"], "新的网络目标。"
        )
        self.assertEqual(
            self.app.store.get(self.owner, self.w["id"])["governance"]["version"], 1
        )
        invalid = copy.deepcopy(cfg)
        invalid["mechanisms"]["trust"]["initial"] = -1
        with self.assertRaises(ValueError):
            self.app.api(
                self.owner,
                "POST",
                self.path + "/configuration_validate",
                {"config": invalid},
            )
        self.assertEqual(
            self.app.store.get(self.owner, self.w["id"])["revision"], self.w["revision"]
        )
        result = self.app.api(
            self.owner,
            "POST",
            self.path + "/configuration",
            {"config": cfg, "expected_revision": self.w["revision"]},
        )
        self.assertEqual(result["governance"]["version"], 2)
        from opsutopia.storage import Busy

        with self.assertRaises(Busy):
            self.app.api(
                self.owner,
                "POST",
                self.path + "/configuration",
                {"config": cfg, "expected_revision": self.w["revision"]},
            )

    def test_model_context_cannot_mutate_role_contract(self):
        w = world.new_world()
        v = world.actor_view(w, "network")
        v["governance"]["role_contract"]["allowed_tools"].clear()
        v["own_plan"]["plan"] = "外部污染"
        self.assertIn(
            "wait", w["governance"]["config"]["roles"]["network"]["allowed_tools"]
        )
        self.assertEqual(w["agent_state"]["network"]["plan"], "")

    def test_default_overdue_is_risk_not_automatic_blame(self):
        w = world.new_world()
        world.execute(
            w,
            "network",
            {
                "type": "commitment_create",
                "target": "systems",
                "title": "配置承诺",
                "content": "需核验后完成。",
                "due_round": 1,
                "message": "登记承诺。",
            },
        )
        w["round"] = 2
        relationships.tick(w)
        self.assertFalse(w["relationships"]["trust"])
        self.assertEqual(w["relationships"]["commitments"][0]["status"], "overdue")
        self.assertEqual(w["roles"]["network"]["score"], 100)
