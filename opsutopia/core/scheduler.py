"""Persistent event-ready queue with bounded starvation; simulation steps, not wall-clock polling."""


def advance(w, actor, order):
    q = w["scheduler"]["ready"]
    q[:] = [r for r in q if r != actor]
    e = w["events"][-1]
    action = e.get("action", {})
    kind = e["kind"]
    targets = []
    if kind == "say":
        targets = (
            order if action.get("target") in ("all", "") else [action.get("target")]
        )
    elif kind == "ticket_create":
        targets = [action.get("assignee")]
    elif kind in (
        "change_submit",
        "change_review",
        "change_revise",
        "draft",
        "revise",
        "review",
        "publish",
        "approve",
        "inspect",
        "install",
        "configure",
        "baseline",
        "secure",
        "verify",
        "ticket_update",
        "commitment_create",
        "commitment_report",
        "commitment_extend",
        "commitment_review",
        "trust_review",
        "debt_create",
        "debt_report",
        "debt_review",
    ):
        targets = order
    for role in targets:
        if role in order and role != actor:
            if role not in q:
                q.append(role)
            w["agent_state"][role]["status"] = "ready"
            w["agent_state"][role]["trigger"] = e["id"] + " · " + kind
    if kind in ("query", "draft", "ticket_create") and actor not in q:
        q.append(actor)
    if kind in ("say", "ticket_create") and len(targets) == 1 and targets[0] in q:
        q.remove(targets[0])
        q.insert(0, targets[0])
    steps = w["scheduler"]["steps"]
    w["agent_state"][actor]["last_step"] = steps
    # A frequently addressed actor must not starve other already-ready specialists.
    overdue = [
        r
        for r in q
        if steps - w["agent_state"][r].get("last_step", 0) >= 2 * len(order)
    ]
    if overdue:
        chosen = min(overdue, key=lambda r: w["agent_state"][r].get("last_step", 0))
        q.remove(chosen)
        q.insert(0, chosen)
    if q:
        w["cursor"] = order.index(q[0])
    w["round"] = steps // len(order) + 1


def signal(w, message):
    from ..scenarios import order
    from ..world import event

    e = event(w, "player", "signal", message)
    w["scheduler"]["ready"] = order(w)
    for state in w["agent_state"].values():
        state["status"] = "ready"
        state["trigger"] = e["id"] + " · 玩家指令"
