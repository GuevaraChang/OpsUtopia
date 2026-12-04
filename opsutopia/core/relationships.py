"""Evidence-backed commitments, directed trust and explicit maintenance debt."""

from .collaboration import require_text, find, evidence

TOOLS = {
    "commitment_create": (
        "作出可追踪承诺",
        "target=受益岗位ID；title/content=承诺与验收条件；due_round=期限周期；只能承诺自己的工作",
    ),
    "commitment_report": (
        "提交履约证据",
        "target=C编号；evidence=真实事件ID数组；仅承诺人可报告，受益人确认才算兑现",
    ),
    "commitment_extend": (
        "申请调整承诺期限",
        "target=C编号；due_round=新期限；说明原因，受益人同意后才修改",
    ),
    "commitment_review": (
        "确认履约或延期",
        "target=C编号；stance=accept/object/extend；仅受益岗位可确认，反对需说明理由",
    ),
    "trust_review": (
        "有依据的专业评价",
        "target=其他岗位ID；dimension=facts/promise/competence；delta=增减值；evidence=真实事件；这只是本岗位评价，不是违规裁决",
    ),
    "debt_create": (
        "登记维护债务",
        "title/content=临时措施与整改要求；debt_kind=配置中的债务类型；evidence=实际事件；owner为本人",
    ),
    "debt_report": (
        "提交债务整改证据",
        "target=M编号；evidence=登记之后的纠正事件；报告不自动消除维护占用",
    ),
    "debt_review": (
        "独立核验债务整改",
        "target=M编号；stance=accept/object；非债务人核验后才能解除维护占用",
    ),
}


def settings(w):
    return w["governance"]["config"]["mechanisms"]


def change_trust(w, observer, subject, dimension, delta, reason, refs):
    cfg = settings(w)["trust"]
    if not cfg["enabled"] or observer == subject:
        return
    key = observer + ">" + subject
    values = w["relationships"]["trust"].setdefault(
        key, {k: cfg["initial"] for k in ("facts", "promise", "competence")}
    )
    before = values[dimension]
    values[dimension] = max(0, min(100, before + delta))
    w["relationships"]["trust_history"].append(
        {
            "observer": observer,
            "subject": subject,
            "dimension": dimension,
            "before": before,
            "after": values[dimension],
            "reason": reason,
            "evidence": refs,
            "configuration_version": w["governance"]["version"],
            "round": w["round"],
        }
    )


def deadline(w, a):
    from ..world import InvalidAction

    value = a.get("due_round")
    max_horizon = settings(w)["commitments"]["max_horizon"]
    if type(value) is not int or not w["round"] <= value <= min(
        w["round"] + max_horizon, w["governance"]["config"]["simulation"]["max_rounds"]
    ):
        raise InvalidAction("期限须为当前周期到配置的最远承诺周期之间的整数。")
    return value


def execute(w, role, a, source):
    from ..world import InvalidAction, event
    from ..scenarios import roles

    kind = a["type"]
    target = a.get("target", "")
    ledger = w["relationships"]
    cfg = settings(w)
    links = {}
    result = ""
    if kind == "commitment_create":
        if not cfg["commitments"]["enabled"]:
            raise InvalidAction("承诺机制当前关闭。")
        if target not in roles(w) or target == role:
            raise InvalidAction("受益岗位须为其他现有岗位。")
        if len(ledger["commitments"]) >= 200:
            raise InvalidAction("本局承诺账本已达上限。")
        if (
            sum(
                c["owner"] == role and c["status"] not in ("fulfilled", "waived")
                for c in ledger["commitments"]
            )
            >= cfg["commitments"]["max_open_per_role"]
        ):
            raise InvalidAction("本岗位未结承诺已达配置上限。")
        c = {
            "id": "C" + str(len(ledger["commitments"]) + 1),
            "owner": role,
            "beneficiary": target,
            "title": require_text(a, "title", 100),
            "content": require_text(a, "content", 2000),
            "due_round": deadline(w, a),
            "status": "open",
            "evidence": [],
            "extension": None,
            "late_recorded": False,
            "history": [],
            "configuration_version": w["governance"]["version"],
        }
        ledger["commitments"].append(c)
        links["commitment_id"] = c["id"]
        result = c["id"] + " 已登记，须由受益人核验履约。"
    elif kind.startswith("commitment_"):
        c = find(ledger["commitments"], target, "承诺")
        links["commitment_id"] = c["id"]
        if c["status"] == "fulfilled":
            raise InvalidAction("承诺已经完成，不可重复处理。")
        if kind in ("commitment_report", "commitment_extend") and c["owner"] != role:
            raise InvalidAction("只能报告或调整本人的承诺。")
        if kind == "commitment_report":
            refs = evidence(w, a)
            if not refs:
                raise InvalidAction("履约须引用真实证据。")
            c["evidence"] = refs
            c["status"] = "reported"
            result = "履约证据已提交，等待受益岗位核验。"
        elif kind == "commitment_extend":
            c["extension"] = {"due_round": deadline(w, a), "reason": a["message"]}
            result = "延期申请已记录，原期限在受益人确认前仍然有效。"
        elif kind == "commitment_review":
            if c["beneficiary"] != role:
                raise InvalidAction("只有受益岗位可确认履约或延期。")
            stance = a.get("stance")
            if stance == "accept":
                if c["status"] != "reported" or not c["evidence"]:
                    raise InvalidAction("尚无待核验的履约证据。")
                c["status"] = "fulfilled"
                change_trust(
                    w,
                    role,
                    c["owner"],
                    "promise",
                    cfg["trust"]["completion_bonus"],
                    "受益岗位确认履约",
                    c["evidence"],
                )
                result = "受益岗位确认承诺已兑现，履约信任按当前配置更新。"
            elif stance == "extend":
                if not c["extension"]:
                    raise InvalidAction("没有待确认的延期申请。")
                c["due_round"] = c["extension"]["due_round"]
                c["extension"] = None
                c["status"] = "open"
                result = "双方确认新期限，历史迟延记录保留。"
            elif stance == "object":
                c["status"] = "disputed"
                result = "异议已登记，不自动认定违规或扣考核分。"
            else:
                raise InvalidAction("stance 必须为 accept、object 或 extend。")
        c["history"].append(
            {"actor": role, "round": w["round"], "type": kind, "message": a["message"]}
        )
    elif kind == "trust_review":
        if not cfg["trust"]["enabled"]:
            raise InvalidAction("信任机制当前关闭。")
        if target not in roles(w) or target == role:
            raise InvalidAction("评价对象须为其他岗位。")
        dim = a.get("dimension")
        delta = a.get("delta")
        limit = cfg["trust"]["review_delta_limit"]
        refs = evidence(w, a)
        if (
            dim not in ("facts", "promise", "competence")
            or type(delta) is not int
            or not -limit <= delta <= limit
        ):
            raise InvalidAction("评价维度或增减值超出当前配置。")
        if cfg["trust"]["require_evidence"] and not refs:
            raise InvalidAction("当前配置要求专业评价引用证据。")
        if refs and not any(
            e["id"] in refs and e["actor"] == target for e in w["events"]
        ):
            raise InvalidAction("证据必须包含被评价岗位的行为。")
        if refs and any(
            t["observer"] == role
            and t["subject"] == target
            and t["dimension"] == dim
            and sorted(t["evidence"]) == sorted(refs)
            and t.get("kind") == "review"
            for t in ledger["trust_history"]
        ):
            raise InvalidAction("相同证据与维度不能重复评价刷分。")
        before = len(ledger["trust_history"])
        change_trust(w, role, target, dim, delta, a["message"], refs)
        if len(ledger["trust_history"]) > before:
            ledger["trust_history"][-1]["kind"] = "review"
        result = "已记录本岗位的有据评价；这不是全局好感度或违规结论。"
    elif kind == "debt_create":
        if not cfg["debt"]["enabled"]:
            raise InvalidAction("维护债务机制当前关闭。")
        debt_kind = a.get("debt_kind")
        refs = evidence(w, a)
        if debt_kind not in cfg["debt"]["carrying_cost"] or not refs:
            raise InvalidAction("须选择配置中的债务类型，并引用实际事件。")
        if len(ledger["debts"]) >= 100:
            raise InvalidAction("本局维护债务已达上限。")
        d = {
            "id": "M" + str(len(ledger["debts"]) + 1),
            "owner": role,
            "kind": debt_kind,
            "title": require_text(a, "title", 100),
            "content": require_text(a, "content", 2000),
            "evidence": refs,
            "status": "open",
            "created_event": len(w["events"]) + 1,
            "resolution_evidence": [],
            "history": [],
            "configuration_version": w["governance"]["version"],
        }
        ledger["debts"].append(d)
        links["debt_id"] = d["id"]
        result = d["id"] + " 已登记，未核验消除前按配置占用未来工作点。"
    else:
        d = find(ledger["debts"], target, "维护债务")
        links["debt_id"] = d["id"]
        if d["status"] == "resolved":
            raise InvalidAction("此债务已核验消除。")
        if kind == "debt_report":
            if d["owner"] != role:
                raise InvalidAction("只有债务责任人可报告整改。")
            refs = evidence(w, a)
            if not refs or any(int(i[1:]) <= d["created_event"] for i in refs):
                raise InvalidAction("整改须引用登记之后的实际事件。")
            d["resolution_evidence"] = refs
            d["status"] = "reported"
            result = "整改证据已提交，维护占用仍待独立核验解除。"
        elif kind == "debt_review":
            if d["owner"] == role:
                raise InvalidAction("不能自行确认自己的债务已消除。")
            if d["status"] != "reported":
                raise InvalidAction("尚无待核验的整改报告。")
            stance = a.get("stance")
            if stance == "accept":
                d["status"] = "resolved"
                result = "独立岗位确认整改，后续动作不再承担此债务占用。"
            elif stance == "object":
                d["status"] = "open"
                result = "整改证据未被采纳，债务继续保留。"
            else:
                raise InvalidAction("stance 必须为 accept 或 object。")
        d["history"].append(
            {"actor": role, "round": w["round"], "type": kind, "message": a["message"]}
        )
    return event(
        w, role, kind, a["message"], action=a, result=result, source=source, **links
    )


def tick(w):
    from ..world import event

    if not settings(w)["commitments"]["enabled"]:
        return
    for c in w["relationships"]["commitments"]:
        if (
            c["status"] not in ("fulfilled", "waived")
            and c["due_round"] < w["round"]
            and not c["late_recorded"]
        ):
            ev = event(
                w,
                "system",
                "commitment_overdue",
                c["id"] + " 超过约定期限；记录履约风险，不自动认定违规。",
                commitment_id=c["id"],
            )
            q = w["scheduler"]["ready"]
            for r in (c["owner"], c["beneficiary"]):
                if r not in q:
                    q.append(r)
                w["agent_state"][r]["trigger"] = ev["id"] + " · 承诺到期"
            if w["scheduler"]["mode"] == "event" and q:
                from ..scenarios import order

                w["cursor"] = order(w).index(q[0])
            c["late_recorded"] = True
            if c["status"] != "reported":
                c["status"] = "overdue"
            if not settings(w)["trust"].get("auto_overdue_loss", False):
                continue
            change_trust(
                w,
                c["beneficiary"],
                c["owner"],
                "promise",
                -settings(w)["trust"]["overdue_loss"],
                "超过约定期限",
                [ev["id"]],
            )
