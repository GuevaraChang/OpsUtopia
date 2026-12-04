"""Generic tickets, public plans and versioned consensus artifacts; no operations vocabulary."""

import copy
from .. import scenarios

TOOLS = {
    "query": (
        "查询虚拟业务系统",
        "target=tickets/documents/events/own/policies/contracts/commitments/debts/trust/changes，或 document:D1、ticket:T1、policy:P1 获取原文；查询公开留痕",
    ),
    "ticket_create": (
        "创建协作工单",
        "title=标题，content=任务与验收条件，assignee=岗位ID，dependencies=前置工单ID数组",
    ),
    "ticket_update": (
        "更新我的工单",
        "target=工单ID，status=in_progress、blocked 或 done；message=执行证据或阻塞原因",
    ),
    "draft": (
        "起草协作成果",
        "document_type=proposal/decision/policy/procedure；title=标题；content=完整正文；evidence=事件ID数组",
    ),
    "revise": (
        "修订成果版本",
        "target=成果ID；content=新版全文；evidence=事件ID数组；旧版意见不会自动继承",
    ),
    "review": (
        "审阅协作成果",
        "target=成果ID；stance=support/object；message=审阅意见。只能代表本人",
    ),
    "publish": (
        "确认共同决议",
        "target=成果ID；将已获全部支持的文档归档为共同确认。只确认文档共识，不代表产品上线或执行完成，不必等待实施；制度仍需玩家采纳",
    ),
}


def require_text(a, key, limit=8000):
    from ..world import InvalidAction

    s = a.get(key)
    if not isinstance(s, str) or not s.strip() or len(s) > limit:
        raise InvalidAction(f"{key} 必须为非空文本，且不超过 {limit} 字。")
    return s.strip()


def find(items, ident, label):
    from ..world import InvalidAction

    obj = next((x for x in items if x["id"] == ident), None)
    if obj is None:
        raise InvalidAction(label + "不存在。")
    return obj


def evidence(w, a):
    from ..world import InvalidAction

    ids = a.get("evidence", [])
    if (
        not isinstance(ids, list)
        or len(ids) > 20
        or any(
            not isinstance(i, str) or i not in {e["id"] for e in w["events"]}
            for i in ids
        )
    ):
        raise InvalidAction("引用证据必须是最多 20 个已存在的事件 ID。")
    return list(dict.fromkeys(ids))


def execute(w, role, a, source):
    from ..world import InvalidAction, event

    scenarios.ensure(w)
    kind = a["type"]
    target = a.get("target", "")
    result = ""
    links = {}
    if kind == "query":
        if target == "tickets":
            data = w["tickets"][-20:]
        elif target == "changes":
            data = w["changes"][-12:]
        elif target.startswith("change:"):
            data = find(w["changes"], target.split(":", 1)[1], "变更")
        elif target == "documents":
            data = [
                {
                    k: d[k]
                    for k in ("id", "title", "kind", "version", "status", "reviews")
                }
                for d in w["documents"][-20:]
            ]
        elif target == "events":
            data = [
                {
                    k: (v[:300] if isinstance(v, str) else v)
                    for k, v in e.items()
                    if k
                    in (
                        "id",
                        "actor",
                        "kind",
                        "message",
                        "result",
                        "change_authorization",
                    )
                }
                for e in w["events"][-12:]
            ]
        elif target == "contracts":
            data = w["governance"]["config"]["roles"][role]
        elif target in ("commitments", "debts"):
            data = w["relationships"][target][-30:]
        elif target == "trust":
            data = {
                k: v
                for k, v in w["relationships"]["trust"].items()
                if k.startswith(role + ">")
            }
        elif target.startswith("commitment:"):
            data = find(
                w["relationships"]["commitments"], target.split(":", 1)[1], "承诺"
            )
        elif target.startswith("debt:"):
            data = find(
                w["relationships"]["debts"], target.split(":", 1)[1], "维护债务"
            )
        elif target.startswith("contract:"):
            data = find(
                [{"id": r, **c} for r, c in w["governance"]["config"]["roles"].items()],
                target.split(":", 1)[1],
                "角色契约",
            )
        elif target == "own":
            data = w["agent_state"][role]
        elif target == "policies":
            data = w["policies"]
        elif target.startswith("policy:"):
            data = find(w["policies"], target.split(":", 1)[1], "制度")
        elif target.startswith("document:"):
            d = find(w["documents"], target.split(":", 1)[1], "成果")
            data = {
                k: d[k]
                for k in (
                    "id",
                    "kind",
                    "title",
                    "version",
                    "content",
                    "evidence",
                    "status",
                )
            }
        elif target.startswith("ticket:"):
            data = find(w["tickets"], target.split(":", 1)[1], "工单")
        else:
            raise InvalidAction("可查询 tickets、documents、events、own。")
        import json

        result = json.dumps(data, ensure_ascii=False)
        if len(result) > 12000:
            result = json.dumps(
                {
                    "truncated": True,
                    "notice": "结果超出预算，请用 document:D1 / ticket:T1 / policy:P1 查询具体对象。",
                    "preview": result[:10000],
                },
                ensure_ascii=False,
            )
    elif kind == "ticket_create":
        if len(w["tickets"]) >= 100:
            raise InvalidAction("本局工单上限 100。")
        assignee = a.get("assignee")
        if assignee not in scenarios.roles(w):
            raise InvalidAction("承办岗位不存在。")
        deps = a.get("dependencies", [])
        if (
            not isinstance(deps, list)
            or len(deps) > 10
            or any(
                not isinstance(i, str) or i not in {t["id"] for t in w["tickets"]}
                for i in deps
            )
        ):
            raise InvalidAction("前置工单必须是已经存在的工单 ID。")
        t = {
            "id": "T" + str(len(w["tickets"]) + 1),
            "title": require_text(a, "title", 100),
            "content": require_text(a, "content", 2400),
            "author": role,
            "assignee": assignee,
            "dependencies": list(dict.fromkeys(deps)),
            "status": "open",
            "history": [],
        }
        w["tickets"].append(t)
        links["ticket_id"] = t["id"]
        result = t["id"] + " 已创建，承办岗位 " + assignee + "。"
    elif kind == "ticket_update":
        t = find(w["tickets"], target, "工单")
        if role != t["assignee"]:
            raise InvalidAction("只有承办岗位可以更新该工单的执行状态。")
        status = a.get("status")
        if status not in ("in_progress", "blocked", "done"):
            raise InvalidAction("工单状态无效。")
        if status == "done" and any(
            find(w["tickets"], i, "前置工单")["status"] != "done"
            for i in t["dependencies"]
        ):
            raise InvalidAction("前置工单尚未全部完成。")
        t["status"] = status
        t["history"].append(
            {
                "actor": role,
                "status": status,
                "message": a["message"],
                "event_id": "E" + str(len(w["events"]) + 1),
            }
        )
        links["ticket_id"] = t["id"]
        result = (
            t["id"] + " 状态更新为 " + status + "。这是承办人报告，不自动等于业务验收。"
        )
    elif kind == "draft":
        if len(w["documents"]) >= 40:
            raise InvalidAction("本局成果上限 40。")
        dtype = a.get("document_type")
        if dtype not in ("proposal", "decision", "policy", "procedure"):
            raise InvalidAction(
                "成果类型必须为 proposal、decision、policy 或 procedure。"
            )
        d = {
            "id": "D" + str(len(w["documents"]) + 1),
            "kind": dtype,
            "title": require_text(a, "title", 100),
            "content": require_text(a, "content"),
            "author": role,
            "version": 1,
            "status": "draft",
            "evidence": evidence(w, a),
            "reviews": {},
            "history": [],
            "adopted_policy_version": None,
        }
        d["history"].append(
            {
                "version": 1,
                "content": d["content"],
                "evidence": d["evidence"][:],
                "author": role,
            }
        )
        if dtype == "policy" and len(d["content"]) > 2000:
            raise InvalidAction("制度正文最多 2000 字，以便直接采纳。")
        w["documents"].append(d)
        links["document_id"] = d["id"]
        result = d["id"] + " 草案 v1 已保存。请其他岗位审阅；草案不等于共识或有效制度。"
    else:
        d = find(w["documents"], target, "成果")
        links["document_id"] = d["id"]
        if kind == "revise":
            content = require_text(a, "content")
            refs = evidence(w, a)
            if d["kind"] == "policy" and len(content) > 2000:
                raise InvalidAction("制度正文最多 2000 字。")
            d["version"] += 1
            d["content"] = content
            d["evidence"] = refs
            d["status"] = "draft"
            d["reviews"] = {}
            d["adopted_policy_version"] = None
            d["history"].append(
                {
                    "version": d["version"],
                    "content": content,
                    "evidence": refs,
                    "author": role,
                }
            )
            result = d["id"] + f" 已修订至 v{d['version']}，需要重新审阅。"
        elif kind == "review":
            if d["status"] != "draft":
                raise InvalidAction("已确认的版本无需重复审阅；需要改动请先修订。")
            stance = a.get("stance")
            if stance not in ("support", "object"):
                raise InvalidAction("审阅立场必须为 support 或 object。")
            d["reviews"][role] = {
                "stance": stance,
                "message": a["message"],
                "version": d["version"],
                "event_id": "E" + str(len(w["events"]) + 1),
            }
            d["history"][-1]["reviews"] = copy.deepcopy(d["reviews"])
            result = (
                d["id"]
                + " v"
                + str(d["version"])
                + " 已记录本岗位的"
                + ("支持意见。" if stance == "support" else "异议，尚不能共同确认。")
            )
        elif kind == "publish":
            if d["status"] != "draft":
                raise InvalidAction("该版本已共同确认。")
            required = w["scenario"]["required_reviews"]
            if any(
                d["reviews"].get(r, {}).get("stance") != "support" for r in required
            ) or any(v["stance"] == "object" for v in d["reviews"].values()):
                raise InvalidAction(
                    "当前版本尚未获得全部指定岗位支持，或仍有异议。不能冒称共识。"
                )
            d["status"] = "agreed"
            d["history"][-1]["status"] = "agreed"
            d["agreed_event"] = "E" + str(len(w["events"]) + 1)
            result = (
                d["id"]
                + " v"
                + str(d["version"])
                + " 已共同确认。制度类成果须由玩家明确采纳后生效。"
            )
    if "document_id" in links:
        links["document_version"] = find(w["documents"], links["document_id"], "成果")[
            "version"
        ]
    return event(
        w, role, kind, a["message"], action=a, result=result, source=source, **links
    )


def adopt(w, ident, version):
    from ..world import InvalidAction, revise_policies, event

    d = find(w["documents"], ident, "成果")
    if (
        d["kind"] != "policy"
        or d["status"] != "agreed"
        or type(version) is not int
        or version != d["version"]
    ):
        raise InvalidAction("只能采纳已共同确认的当前制度版本。")
    if d["adopted_policy_version"] is not None:
        raise InvalidAction("此成果版本已经采纳，不能重复追加。")
    policies = copy.deepcopy(w["policies"]) + [
        {"title": d["title"], "text": d["content"]}
    ]
    revise_policies(w, policies)
    d["adopted_policy_version"] = w["policy_version"]
    event(
        w,
        "player",
        "adopt",
        "采纳 "
        + d["id"]
        + " v"
        + str(d["version"])
        + "，形成制度 v"
        + str(w["policy_version"]),
        document_id=d["id"],
        document_version=d["version"],
    )
