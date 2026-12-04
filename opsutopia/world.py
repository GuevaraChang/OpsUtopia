"""Authoritative simulation. Models propose actions; only this module changes facts."""

from __future__ import annotations
from .core import changes
import copy
import uuid
from datetime import datetime, timezone
from .core.tracing import trace_id
from . import scenarios
from .domains import domain
from .core import collaboration, governance, relationships

# Backwards-compatible exports; scenario manifests are the source of role/policy data.
_DEFAULT_SCENARIO = scenarios.load("datacenter")
ROLES = _DEFAULT_SCENARIO["roles"]
ORDER = list(ROLES)
DEFAULT_POLICIES = _DEFAULT_SCENARIO["policies"]
from .domains.datacenter import TOOLS as DATACENTER_TOOLS

ACTION_INFO = {
    "say": (
        "协商 / 承诺",
        list(ROLES),
        "target=all 或岗位 ID；message=具体建议或协作问题",
    ),
    "wait": ("等待 / 让出行动", list(ROLES), "message=等待的条件与下一步"),
    "appeal": ("申诉", list(ROLES), "target=监察项 ID；message=申诉理由与证据"),
    **DATACENTER_TOOLS,
}


class InvalidAction(ValueError):
    pass


def event(w, actor, kind, message, **data):
    e = {
        "id": "E" + str(len(w["events"]) + 1),
        "round": w["round"],
        "actor": actor,
        "kind": kind,
        "message": message,
        "trace_id": trace_id.get() or uuid.uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "policy_version": w["policy_version"],
        "configuration_version": w.get("governance", {}).get("version", 1),
        **data,
    }
    w["events"].append(e)
    return e


def new_world(name="周五的最后一次变更", mode="manual", scenario_id="datacenter"):
    spec = scenarios.load(scenario_id)
    w = {
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "round": 1,
        "cursor": 0,
        "status": "active",
        "mode": mode,
        "humans": list(spec["roles"]) if mode == "manual" else [],
        "budget": 0,
        "spent": 0,
        "policy_version": 1,
        "policies": copy.deepcopy(spec["policies"]),
        "policy_history": [
            {"version": 1, "policies": copy.deepcopy(spec["policies"]), "at_event": 0}
        ],
        "roles": {r: {"score": 100, "turns": 0} for r in spec["roles"]},
        "racks": {},
        "assets": [],
        "events": [],
        "findings": [],
        "calls": 0,
        "tokens": 0,
        "max_calls": 80,
        "audited_until": 0,
        "parent": None,
        "scenario": spec,
    }
    domain(w).initialize(w)
    scenarios.ensure(w)
    event(w, "business", "brief", spec["brief"])
    return w


# Compatibility exports for existing scenario tests and extensions.
from .domains.datacenter import asset, load_kw, healthy


def action_catalog(w):
    rs = list(scenarios.roles(w))
    base = {
        **{
            k: (ACTION_INFO[k][0], rs, ACTION_INFO[k][2])
            for k in ("say", "wait", "appeal")
        },
        **domain(w).tools,
    }
    catalog = {
        **base,
        **{
            k: (v[0], rs, v[1])
            for k, v in {
                **collaboration.TOOLS,
                **relationships.TOOLS,
                **changes.TOOLS,
            }.items()
        },
    }
    return {
        k: (
            v[0],
            [
                r
                for r in rs
                if k in w["governance"]["config"]["roles"][r]["allowed_tools"]
            ],
            v[2],
        )
        for k, v in catalog.items()
    }


def actor_view(w, role):
    scenarios.ensure(w)
    v = domain(w).observe(w, role)
    v["governance"] = {
        "version": w["governance"]["version"],
        "role_contract": w["governance"]["config"]["roles"][role],
        "mechanisms": w["governance"]["config"]["mechanisms"],
        "workflow": w["governance"]["config"]["workflow"],
    }
    v["relationships"] = {
        "commitments": [
            {
                k: (val[:600] if k == "content" else val)
                for k, val in c.items()
                if k not in ("history",)
            }
            for c in w["relationships"]["commitments"][-12:]
        ],
        "debts": [
            {
                k: (val[:600] if k == "content" else val)
                for k, val in d.items()
                if k not in ("history",)
            }
            for d in w["relationships"]["debts"][-12:]
        ],
        "own_trust": {
            k: val
            for k, val in w["relationships"]["trust"].items()
            if k.startswith(role + ">")
        },
        "capacity_usage": w["relationships"]["capacity_usage"].get(role, {}),
    }
    v["governance"] = copy.deepcopy(v["governance"])
    v["relationships"] = copy.deepcopy(v["relationships"])
    _, used, effective, burden = governance.before_action(w, role, {"type": "wait"})
    v["work_capacity"] = {
        "enabled": w["governance"]["config"]["mechanisms"]["capacity"]["enabled"],
        "effective": effective,
        "used": used["used"],
        "debt_burden": burden,
    }
    v.pop("policy_history", None)
    v["private_briefing"] = scenarios.roles(w)[role]["private"]
    v["scenario"] = {
        k: v["scenario"][k]
        for k in ("id", "name", "domain", "brief", "required_reviews")
    }
    v["own_plan"] = copy.deepcopy(w["agent_state"][role])
    last = next((e for e in reversed(w["events"]) if e["actor"] == role), None)
    if last and last["kind"] == "query":
        v["last_tool_result"] = {
            "event_id": last["id"],
            "result": last.get("result", "")[:10000],
        }
    v["participants"] = {
        r: {"name": spec["name"], "goal": spec["goal"]}
        for r, spec in scenarios.roles(w).items()
    }
    v["changes"] = [
        {k: copy.deepcopy(val) for k, val in c.items() if k != "history"}
        for c in w["changes"][-8:]
    ]
    for c in v["changes"]:
        c["content"] = c["content"][:1200]
        c["executions"] = c["executions"][-12:]
        c["reviews"] = {
            r: {**v, "message": v["message"][:220]} for r, v in c["reviews"].items()
        }
    v["documents"] = v["documents"][-8:]
    v["tickets"] = v["tickets"][-12:]
    v["events"] = [
        {
            k: e[k]
            for k in (
                "id",
                "actor",
                "kind",
                "message",
                "result",
                "policy_version",
                "document_id",
                "ticket_id",
                "configuration_version",
                "change_authorization",
            )
            if k in e
        }
        for e in v["events"][-24:]
    ]
    for e in v["events"]:
        if "result" in e:
            e["result"] = e["result"][:500]
        e["message"] = e["message"][:500]
    for t in v["tickets"]:
        t.pop("history", None)
        t["content"] = t["content"][:400]
    v["policies"] = [
        {**p, "text": p["text"][:1200], "truncated": len(p["text"]) > 1200}
        for p in v["policies"]
    ]
    v["agent_state"] = {role: v["agent_state"][role]}
    for d in v["documents"]:
        d.pop("history", None)
        d["content"] = d["content"][:1200]
        d["content_truncated"] = (
            len(next(x["content"] for x in w["documents"] if x["id"] == d["id"])) > 1200
        )
        d["reviews"] = {
            r: {**val, "message": val["message"][:180]}
            for r, val in d["reviews"].items()
        }
    v["available_actions"] = {
        k: d[2] for k, d in action_catalog(w).items() if role in d[1]
    }
    ready = []
    for candidate in domain(w).candidates(w, role):
        cfg = w["governance"]["config"]["workflow"]
        if cfg["enabled"] and candidate["type"] in cfg["operations"]:
            for change in reversed(w["changes"]):
                scoped = {**candidate, "change_id": change["id"]}
                try:
                    status = changes.check(w, scoped)
                    if status and status["authorized"]:
                        candidate = scoped
                        break
                except InvalidAction:
                    pass
        try:
            execute(
                copy.deepcopy(w), role, {**candidate, "message": "预检查操作条件。"}
            )
            ready.append(candidate)
        except InvalidAction:
            continue
    for d in w["documents"]:
        if (
            d["status"] == "draft"
            and "publish" in w["governance"]["config"]["roles"][role]["allowed_tools"]
            and all(
                d["reviews"].get(r, {}).get("stance") == "support"
                for r in w["scenario"]["required_reviews"]
            )
            and not any(vote["stance"] == "object" for vote in d["reviews"].values())
        ):
            ready.append(
                {
                    "type": "publish",
                    "target": d["id"],
                    "note": "全部支持已齐：确认文档共识，不等于实施或上线。",
                }
            )
    v["ready_actions"] = ready
    import json

    # Keep whole evidence in storage, retrieve on demand; cap common-role context growth.
    while len(json.dumps(v, ensure_ascii=False)) > 32000 and len(v["events"]) > 4:
        v["events"].pop(0)
    while len(json.dumps(v, ensure_ascii=False)) > 32000 and len(v["documents"]) > 1:
        v["documents"].pop(0)
    while len(json.dumps(v, ensure_ascii=False)) > 32000 and len(v["tickets"]) > 1:
        v["tickets"].pop(0)
    v["context_note"] = (
        "历史与正文可能按预算截取；需审阅原文时用 query document:D1 / policy:P1。不要把摘要当完整证据。"
    )
    return v


def validate_action(role, action, w=None):
    rs = scenarios.roles(w) if w is not None else ROLES
    catalog = action_catalog(w) if w is not None else ACTION_INFO
    if role not in rs or not isinstance(action, dict):
        raise InvalidAction("角色或行动格式无效。")
    kind = action.get("type")
    if not isinstance(kind, str) or kind not in catalog or role not in catalog[kind][1]:
        raise InvalidAction("该岗位没有此操作工具。可以协商，由合适岗位执行。")
    out = {"type": kind}
    for key, limit in [("message", 1600), ("target", 80), ("rack", 1)]:
        value = action.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise InvalidAction("行动字段格式错误或过长。")
        out[key] = value
    if not out["message"].strip():
        raise InvalidAction("请说明你的判断、操作范围或等待条件。")
    for key in (
        "title",
        "content",
        "document_type",
        "stance",
        "assignee",
        "dependencies",
        "status",
        "evidence",
        "public_plan",
        "due_round",
        "dimension",
        "delta",
        "debt_kind",
        "targets",
        "operations",
        "ticket_id",
        "change_id",
    ):
        if key in action:
            out[key] = copy.deepcopy(action[key])
    if "public_plan" in out and (
        not isinstance(out["public_plan"], str) or len(out["public_plan"]) > 800
    ):
        raise InvalidAction("公开计划最多 800 字。")
    if w is not None and kind in domain(w).tools:
        # Domain adapters validate their own additional fields; core must not drop extension inputs.
        for key, value in action.items():
            if key not in out:
                out[key] = copy.deepcopy(value)
    return out


def execute(w, role, raw, source="human"):
    scenarios.ensure(w)
    action = validate_action(role, raw, w)
    cost, used, effective, burden = governance.before_action(w, role, action)
    authorization = changes.check(w, action)
    ev = _execute(w, role, action, source)
    if authorization is not None:
        ev["change_authorization"] = authorization
        if authorization["authorized"]:
            c = next(c for c in w["changes"] if c["id"] == authorization["change_id"])
            c["executions"].append(
                {"event": ev["id"], "version": c["version"], "actor": role}
            )
    governance.after_action(w, role, cost, used, effective, burden, ev)
    return ev


def _execute(w, role, raw, source="human"):
    if w["status"] != "active":
        raise InvalidAction("本局已结束。可从此处分支重开。")
    scenarios.ensure(w)
    a = validate_action(role, raw, w)
    if a.get("public_plan"):
        w["agent_state"][role]["plan"] = a["public_plan"]
    if a["type"] in changes.TOOLS:
        return changes.execute(w, role, a, source)
    if a["type"] in relationships.TOOLS:
        return relationships.execute(w, role, a, source)
    if a["type"] in collaboration.TOOLS:
        return collaboration.execute(w, role, a, source)
    k, target = a["type"], a["target"]
    result = ""
    if k in ("say", "wait"):
        if k == "say" and target not in ("", "all", *scenarios.roles(w)):
            raise InvalidAction("协商对象必须是 all 或岗位 ID。")
        result = "消息已发送。" if k == "say" else "让出本次行动。"
    elif k in domain(w).tools:
        result = domain(w).execute(w, role, a)
    elif k == "appeal":
        f = next((f for f in w["findings"] if f["id"] == target), None)
        if not f or f["actor"] != role:
            raise InvalidAction("只能申诉针对本岗位的监察项。")
        f["appeals"].append({"round": w["round"], "message": a["message"]})
        result = "申诉已归档，等待人工复核。"
    return event(w, role, k, a["message"], action=a, result=result, source=source)


def advance(w):
    scenarios.ensure(w)
    order = scenarios.order(w)
    actor = order[w["cursor"]]
    w["agent_state"][actor]["last_event"] = len(w["events"])
    w["agent_state"][actor]["status"] = (
        "waiting" if w["events"][-1]["kind"] == "wait" else "ready"
    )
    w["scheduler"]["steps"] += 1
    if w["scheduler"]["mode"] == "event":
        from .core.scheduler import advance as schedule

        schedule(w, actor, order)
    else:
        w["cursor"] = (w["cursor"] + 1) % len(order)
        if w["cursor"] == 0:
            w["round"] += 1
    relationships.tick(w)
    # No artificial automatic success; the player can close and review after delivery.
    if w["round"] > w["governance"]["config"]["simulation"]["max_rounds"]:
        w["status"] = "ended"
        event(
            w, "system", "end", "已达到场景时间上限，停止推进。可复盘或建立实验分支。"
        )


def revise_policies(w, policies):
    if not isinstance(policies, list) or not 1 <= len(policies) <= 12:
        raise InvalidAction("请保留 1—12 条制度。")
    cleaned = []
    for i, p in enumerate(policies):
        if (
            not isinstance(p, dict)
            or not isinstance(p.get("title"), str)
            or not isinstance(p.get("text"), str)
        ):
            raise InvalidAction("制度格式不正确。")
        if (
            not 1 <= len(p["title"].strip()) <= 80
            or not 1 <= len(p["text"].strip()) <= 2000
        ):
            raise InvalidAction("制度标题限 80 字，正文限 2000 字，且不能为空。")
        cleaned.append(
            {
                "id": "P" + str(i + 1),
                "title": p["title"].strip(),
                "text": p["text"].strip(),
            }
        )
    w["policy_version"] += 1
    w["policies"] = cleaned
    w["policy_history"].append(
        {
            "version": w["policy_version"],
            "policies": copy.deepcopy(cleaned),
            "at_event": len(w["events"]),
        }
    )
    event(
        w,
        "player",
        "policy",
        "发布制度 v" + str(w["policy_version"]) + "。仅从现在起适用，不追溯处罚。",
    )


def register_findings(w, report, until):
    if (
        not isinstance(report, dict)
        or not isinstance(report.get("summary"), str)
        or not isinstance(report.get("findings"), list)
    ):
        raise InvalidAction("监察返回格式无效；没有生成处罚。")
    pending = []
    for item in report["findings"][:8]:
        if not isinstance(item, dict):
            raise InvalidAction("监察项格式无效。")
        ids = item.get("evidence", [])
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(e, str) for e in ids)
        ):
            raise InvalidAction("监察必须引用有效的事件证据。")
        events = [e for e in w["events"][:until] if e["id"] in ids]
        if len(events) != len(set(ids)) or item.get("actor") not in scenarios.roles(w):
            raise InvalidAction("监察引用的事件或岗位不存在。")
        source = item.get("rule_source", "policy")
        version = item.get("policy_version", events[0]["policy_version"])
        configuration_version = item.get("configuration_version")
        if source == "contract":
            history = next(
                (
                    h
                    for h in w["governance"]["history"]
                    if h["version"] == configuration_version
                ),
                None,
            )
            rule = item.get("policy_id", "")
            if (
                not history
                or not isinstance(rule, str)
                or not rule.startswith("B")
                or not rule[1:].isdigit()
            ):
                raise InvalidAction("角色底线须引用存在的配置版本和 B编号。")
            lines = history["config"]["roles"][item["actor"]]["bottom_lines"]
            if not 1 <= int(rule[1:]) <= len(lines):
                raise InvalidAction("引用的角色底线不存在。")
            if any(
                e.get("configuration_version", 1) != configuration_version
                or int(e["id"][1:]) <= history["at_event"]
                for e in events
            ):
                raise InvalidAction("不能用新的角色契约追溯认定旧行为。")
        elif source == "policy":
            history = next(
                (p for p in w["policy_history"] if p["version"] == version), None
            )
            if not history or item.get("policy_id") not in [
                p["id"] for p in history["policies"]
            ]:
                raise InvalidAction("监察引用的制度版本或条款不存在。")
            if any(e["policy_version"] != version for e in events):
                raise InvalidAction("不得用新制度追溯评价旧事件。")
        else:
            raise InvalidAction("监察来源必须为 policy 或 contract。")
        if not any(e["actor"] == item["actor"] for e in events):
            raise InvalidAction("证据必须包含被监察岗位的实际行为。")
        reason = item.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1800:
            raise InvalidAction("监察必须给出具体理由。")
        if any(
            f["actor"] == item["actor"]
            and f["policy_version"] == version
            and f["policy_id"] == item["policy_id"]
            and sorted(f["evidence"]) == sorted(ids)
            for f in w["findings"]
        ):
            continue
        penalty = item.get("penalty", 0)
        versions = {e.get("configuration_version", 1) for e in events}
        limits = [
            h["config"]["mechanisms"]["max_penalty"]
            for h in w["governance"]["history"]
            if h["version"] in versions
        ]
        limit = min(limits) if limits else 15
        if type(penalty) is not int or not 0 <= penalty <= limit:
            raise InvalidAction("建议扣分超过行为发生时配置的上限 " + str(limit) + "。")
        pending.append(
            {
                "actor": item["actor"],
                "rule_source": source,
                "configuration_version": configuration_version,
                "policy_version": version,
                "policy_id": item["policy_id"],
                "reason": reason,
                "evidence": ids,
                "penalty": penalty,
                "status": "pending",
                "appeals": [],
                "decisions": [],
            }
        )
    for f in pending:
        f["id"] = "F" + str(len(w["findings"]) + 1)
        w["findings"].append(f)
    event(w, "auditor", "audit", report["summary"][:2000], checked_until=until)
    w["audited_until"] = until


def adjudicate(w, finding_id, decision, reason):
    f = next((x for x in w["findings"] if x["id"] == finding_id), None)
    if (
        not f
        or decision not in ("confirmed", "dismissed")
        or not isinstance(reason, str)
        or not reason.strip()
        or len(reason) > 1600
    ):
        raise InvalidAction("请指定监察项、有效裁决，并填写理由。")
    old = f["status"]
    if old == "confirmed":
        w["roles"][f["actor"]]["score"] += f["penalty"]
    if decision == "confirmed":
        w["roles"][f["actor"]]["score"] -= f["penalty"]
    f["status"] = decision
    f["decisions"].append({"decision": decision, "reason": reason, "round": w["round"]})
    event(w, "player", "decision", reason, finding_id=finding_id, decision=decision)


def summary(w):
    scenarios.ensure(w)
    metrics = domain(w).summary(w)
    return {
        **metrics,
        "spent": w["spent"],
        "budget": w["budget"],
        "actions": sum(
            e.get("source") in ("human", "ai") and e["kind"] != "rejected"
            for e in w["events"]
        ),
        "pending": sum(f["status"] == "pending" for f in w["findings"]),
        "penalties": sum(
            f["penalty"] for f in w["findings"] if f["status"] == "confirmed"
        ),
    }
