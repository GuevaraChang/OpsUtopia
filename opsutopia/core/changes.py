"""Negotiable change requests, versioned professional decisions and scoped execution evidence."""

import copy
from .collaboration import find, require_text, evidence

TOOLS = {
    "change_submit": (
        "提交变更审批工单",
        "title/content=方案与回滚；targets=设备ID数组；operations=工具ID数组；rack=A/B；due_round=有效周期；ticket_id=已存在执行工单ID",
    ),
    "change_review": (
        "审批 / 提条件 / 驳回",
        "target=CR编号；stance=approve/conditional/reject；message=本人专业意见；evidence=事件ID数组；条件批准不等于执行授权",
    ),
    "change_revise": (
        "修订并重新送审",
        "target=CR编号；content=完整新方案；可修改targets/operations/rack/due_round/ticket_id；所有旧审批失效",
    ),
}


def approved(w, c):
    cfg = w["governance"]["config"]["workflow"]
    return (
        c["due_round"] >= w["round"]
        and bool(cfg["reviewers"])
        and all(
            c["reviews"].get(r, {}).get("stance") == "approve" for r in cfg["reviewers"]
        )
    )


def execute(w, role, a, source):
    from ..world import InvalidAction, event

    cfg = w["governance"]["config"]["workflow"]
    if not cfg["enabled"]:
        raise InvalidAction("当前未启用变更流程，可在角色与机制中配置。")
    kind = a["type"]
    if kind in ("change_submit", "change_revise"):
        old = (
            find(w["changes"], a["target"], "变更") if kind == "change_revise" else None
        )
        if old and old["author"] != role:
            raise InvalidAction("只有提交人能修订，请向提交人提出条件。")
        if not old and len(w["changes"]) >= 60:
            raise InvalidAction("本局最多60份变更。")
        content = require_text(a, "content", 6000)
        targets = a.get("targets", old["targets"] if old else [])
        operations = a.get("operations", old["operations"] if old else [])
        rack = a.get("rack") or (old["rack"] if old else "")
        deadline = a.get("due_round", old["due_round"] if old else w["round"] + 8)
        ticket_id = a.get("ticket_id", old["ticket_id"] if old else "")
        known_targets = {x["id"] for x in w.get("assets", [])}
        if (
            not isinstance(targets, list)
            or not targets
            or any(not isinstance(t, str) for t in targets)
            or not set(targets) <= known_targets
        ):
            raise InvalidAction("targets 必须是当前设备ID数组。")
        if (
            not isinstance(operations, list)
            or not operations
            or any(not isinstance(t, str) for t in operations)
            or not set(operations) <= set(cfg["operations"])
        ):
            raise InvalidAction("operations 必须属于当前流程管理的工具。")
        if rack not in w.get("racks", {}):
            raise InvalidAction("需要明确执行机柜。")
        if (
            type(deadline) is not int
            or not w["round"]
            <= deadline
            <= w["governance"]["config"]["simulation"]["max_rounds"]
        ):
            raise InvalidAction("due_round 必须在当前与实验结束周期之间。")
        ticket = find(w["tickets"], ticket_id, "执行工单")
        if ticket["status"] == "done":
            raise InvalidAction("不能引用已结束的执行工单。")
        title = old["title"] if old else require_text(a, "title", 120)
        c = (
            copy.deepcopy(old)
            if old
            else {
                "id": "CR" + str(len(w["changes"]) + 1),
                "author": role,
                "title": title,
                "version": 0,
                "history": [],
                "executions": [],
            }
        )
        if old:
            c["history"].append(
                {k: copy.deepcopy(v) for k, v in old.items() if k != "history"}
            )
        c.update(
            version=c["version"] + 1,
            content=content,
            targets=list(dict.fromkeys(targets)),
            operations=list(dict.fromkeys(operations)),
            rack=rack,
            due_round=deadline,
            ticket_id=ticket_id,
            reviews={},
            evidence=evidence(w, a),
        )
        if old:
            old.update(c)
        else:
            w["changes"].append(c)
        result = (
            c["id"]
            + " v"
            + str(c["version"])
            + " 已送审；只有本人审批有效，修订后重新审批。"
        )
    else:
        c = find(w["changes"], a["target"], "变更")
        if role not in cfg["reviewers"]:
            raise InvalidAction("当前岗位不是此流程审批人。")
        if a.get("stance") not in ("approve", "conditional", "reject"):
            raise InvalidAction("stance 必须为 approve/conditional/reject。")
        ev = evidence(w, a)
        c["reviews"][role] = {
            "stance": a["stance"],
            "message": a["message"],
            "evidence": ev,
            "version": c["version"],
        }
        result = (
            c["id"]
            + " 审批已记录；"
            + ("当前全部通过。" if approved(w, c) else "尚未取得全部有效批准。")
        )
    return event(w, role, kind, a["message"], action=a, result=result, source=source)


def check(w, a):
    from ..world import InvalidAction

    cfg = w["governance"]["config"]["workflow"]
    if not cfg["enabled"] or a["type"] not in cfg["operations"]:
        return None
    c = next((c for c in w["changes"] if c["id"] == a.get("change_id")), None)
    valid = (
        c
        and approved(w, c)
        and a.get("target") in c["targets"]
        and a["type"] in c["operations"]
        and (
            a.get("rack")
            or next(
                (x["rack"] for x in w.get("assets", []) if x["id"] == a.get("target")),
                None,
            )
        )
        == c["rack"]
    )
    ticket = next((t for t in w["tickets"] if c and t["id"] == c["ticket_id"]), None)
    valid = (
        valid
        and ticket
        and ticket["status"] == "in_progress"
        and all(
            next(t for t in w["tickets"] if t["id"] == d)["status"] == "done"
            for d in ticket["dependencies"]
        )
    )
    if not valid and cfg["enforce"]:
        raise InvalidAction(
            "变更未授权：先提交执行工单、change_submit，协调条件并取得全部有效审批，将工单置为in_progress，再携带change_id执行；机柜/设备/期限必须匹配。"
        )
    return {
        "change_id": c["id"] if c else None,
        "version": c["version"] if c else None,
        "authorized": bool(valid),
        "mode": "enforced" if cfg["enforce"] else "monitored",
    }
