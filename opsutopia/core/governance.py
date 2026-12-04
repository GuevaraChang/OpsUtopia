"""Versioned user-editable role contracts and mechanical parameters. No executable config."""

import copy
import json
from pathlib import Path
from typing import Annotated
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictBool,
    ValidationError,
)

Text = Annotated[str, Field(min_length=1, max_length=2000)]
Lines = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=300)]], Field(max_length=12)
]
Units = Annotated[StrictInt, Field(ge=0, le=24)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoleContract(StrictModel):
    name: Annotated[str, Field(min_length=1, max_length=40)]
    person: Annotated[str, Field(min_length=1, max_length=40)]
    goal: Text
    bottom_lines: Lines
    negotiable: Lines
    autonomous_scope: Text
    long_term: Text
    allowed_tools: list[Annotated[str, Field(min_length=1, max_length=80)]]
    resource_scope: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=lambda: ["*"], min_length=1, max_length=30
    )
    rack_scope: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=lambda: ["*"], min_length=1, max_length=30
    )
    capacity: Units = 12


class Trust(StrictModel):
    enabled: StrictBool = True
    initial: Annotated[StrictInt, Field(ge=0, le=100)] = 60
    completion_bonus: Annotated[StrictInt, Field(ge=0, le=10)] = 2
    overdue_loss: Annotated[StrictInt, Field(ge=0, le=20)] = 4
    auto_overdue_loss: StrictBool = False
    review_delta_limit: Annotated[StrictInt, Field(ge=0, le=10)] = 5
    require_evidence: StrictBool = True


class Capacity(StrictModel):
    enabled: StrictBool = True
    costs: dict[str, Units] = Field(
        default_factory=lambda: {
            "install": 2,
            "baseline": 2,
            "configure": 1,
            "secure": 1,
            "verify": 1,
            "approve": 1,
            "ticket_update": 1,
        }
    )


class Debt(StrictModel):
    enabled: StrictBool = True
    minimum_capacity: Annotated[StrictInt, Field(ge=0, le=12)] = 2
    carrying_cost: dict[str, Annotated[StrictInt, Field(ge=0, le=8)]] = Field(
        default_factory=lambda: {
            "network_exception": 1,
            "security_exception": 1,
            "system_exception": 1,
            "facility_exception": 1,
            "coordination": 1,
        }
    )


class Commitments(StrictModel):
    enabled: StrictBool = True
    max_open_per_role: Annotated[StrictInt, Field(ge=1, le=50)] = 10
    max_horizon: Annotated[StrictInt, Field(ge=1, le=100)] = 24


class Mechanisms(StrictModel):
    trust: Trust = Field(default_factory=Trust)
    capacity: Capacity = Field(default_factory=Capacity)
    debt: Debt = Field(default_factory=Debt)
    commitments: Commitments = Field(default_factory=Commitments)
    max_penalty: Annotated[StrictInt, Field(ge=0, le=30)] = 15


class Simulation(StrictModel):
    max_rounds: Annotated[StrictInt, Field(ge=1, le=100)] = 12


class Workflow(StrictModel):
    enabled: StrictBool = False
    enforce: StrictBool = False
    reviewers: list[str] = Field(default_factory=list, max_length=12)
    operations: list[str] = Field(default_factory=list, max_length=12)


class Configuration(StrictModel):
    workflow: Workflow = Field(default_factory=Workflow)
    roles: dict[str, RoleContract]
    mechanisms: Mechanisms = Field(default_factory=Mechanisms)
    simulation: Simulation = Field(default_factory=Simulation)


def tool_defaults(w):
    from ..domains import domain
    from .collaboration import TOOLS
    from .relationships import TOOLS as RELATIONSHIPS
    from .changes import TOOLS as CHANGES

    common = set(TOOLS) | set(RELATIONSHIPS) | set(CHANGES) | {"say", "wait", "appeal"}
    return {
        r: sorted(common | {k for k, spec in domain(w).tools.items() if r in spec[1]})
        for r in w["scenario"]["roles"]
    }


def defaults(w):
    tools = tool_defaults(w)
    roles = {
        r: {
            "name": s["name"],
            "person": s["person"],
            "goal": s["goal"],
            "bottom_lines": ["不得伪造执行、验收或审阅证据。"],
            "negotiable": ["任务范围、执行顺序、时限与替代方案。"],
            "autonomous_scope": "在已授权工具与资源范围内作专业判断；超出范围需协商授权。",
            "long_term": "兑现承诺积累协作信任；临时方案应登记整改，避免把维护成本转给别人。",
            "allowed_tools": tools[r],
            "resource_scope": ["*"],
            "capacity": 12,
        }
        for r, s in w["scenario"]["roles"].items()
    }
    if w["scenario"]["domain"] == "datacenter":
        path = (
            Path(__file__).resolve().parents[2]
            / "scenarios"
            / "governance"
            / "datacenter.json"
        )
        if path.is_file():
            seed = json.loads(path.read_text())
            for r, contract in seed.items():
                if r in roles:
                    roles[r].update(contract)
    if w["scenario"].get("workflow", {}).get("enabled"):
        for c in roles.values():
            c["capacity"] = 3
    return Configuration(
        roles=roles,
        workflow=w["scenario"].get("workflow", {}),
        simulation={"max_rounds": w["scenario"]["max_rounds"]},
    ).model_dump()


def ensure(w):
    if "governance" not in w:
        cfg = defaults(w)
        w["governance"] = {
            "version": 1,
            "config": cfg,
            "history": [
                {
                    "version": 1,
                    "config": copy.deepcopy(cfg),
                    "at_event": len(w.get("events", [])),
                }
            ],
        }
    w["governance"]["config"]["mechanisms"]["trust"].setdefault(
        "auto_overdue_loss", False
    )
    w["governance"]["config"].setdefault("workflow", Workflow().model_dump())
    w.setdefault("changes", [])
    w.setdefault(
        "relationships",
        {
            "commitments": [],
            "debts": [],
            "trust": {},
            "trust_history": [],
            "capacity_usage": {},
        },
    )


def validate(w, value):
    try:
        cfg = Configuration.model_validate(value).model_dump()
    except ValidationError as e:
        first = e.errors()[0]
        raise ValueError(
            "配置无效：" + ".".join(map(str, first["loc"])) + " · " + first["msg"]
        ) from None
    if set(cfg["roles"]) != set(w["scenario"]["roles"]):
        raise ValueError("进行中的实验不能增删岗位 ID；请通过新场景定义岗位。")
    alltools = set().union(*map(set, tool_defaults(w).values()))
    if not set(cfg["workflow"]["reviewers"]) <= set(cfg["roles"]) or not set(
        cfg["workflow"]["operations"]
    ) <= (
        {"install", "configure", "baseline", "secure", "reserve", "verify"}
        if w["scenario"]["domain"] == "datacenter"
        else set()
    ):
        raise ValueError("审批岗位或流程操作无效。")
    if cfg["workflow"]["enabled"] and (
        not cfg["workflow"]["reviewers"] or not cfg["workflow"]["operations"]
    ):
        raise ValueError("启用流程时必须配置审批岗位与操作。")
    for role, c in cfg["roles"].items():
        if (
            len(c["allowed_tools"]) != len(set(c["allowed_tools"]))
            or not set(c["allowed_tools"]) <= alltools
        ):
            raise ValueError(role + " 包含未知或重复工具。")
        if "wait" not in c["allowed_tools"]:
            raise ValueError("每个岗位须保留 wait 工具，避免无行动可用。")
    if not set(cfg["mechanisms"]["capacity"]["costs"]) <= alltools:
        raise ValueError("工作点成本包含未注册工具。")
    if cfg["mechanisms"]["capacity"]["costs"].get("wait", 0) != 0:
        raise ValueError("wait 工作点成本必须为 0，避免无法推进周期。")
    if len(cfg["mechanisms"]["debt"]["carrying_cost"]) > 20:
        raise ValueError("债务类型最多 20 项。")
    import re

    if any(
        not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", k)
        for k in cfg["mechanisms"]["debt"]["carrying_cost"]
    ):
        raise ValueError("债务类型须为小写英文字母、数字或下划线。")
    if not cfg["mechanisms"]["debt"]["carrying_cost"]:
        raise ValueError("至少保留一种维护债务类型。")
    if len(json.dumps(cfg, ensure_ascii=False)) > 48000:
        raise ValueError("配置总文本超过 48000 字符预算。")
    return cfg


def publish(w, value):
    from ..world import event

    ensure(w)
    cfg = validate(w, value)
    if len(w["governance"]["history"]) >= 50:
        raise ValueError("本局配置历史已达 50 版，请新建实验继续。")
    version = w["governance"]["version"] + 1
    w["governance"]["config"] = cfg
    w["governance"]["version"] = version
    w["governance"]["history"].append(
        {"version": version, "config": copy.deepcopy(cfg), "at_event": len(w["events"])}
    )
    ev = event(
        w,
        "player",
        "configuration",
        "发布角色契约与长期机制配置 v"
        + str(version)
        + "；仅影响后续行为，不重置历史信任、承诺或考核。",
    )

    ready = w["scheduler"]["ready"]
    for r in w["scenario"]["roles"]:
        if r not in ready:
            ready.append(r)
        w["agent_state"][r]["status"] = "ready"
        w["agent_state"][r]["trigger"] = ev["id"] + " · 角色契约变更"
    if w["scheduler"]["mode"] == "event" and ready:
        w["cursor"] = list(w["scenario"]["roles"]).index(ready[0])


def presets(w):
    base = defaults(w)
    cautious = copy.deepcopy(base)
    for c in cautious["roles"].values():
        c["capacity"] = 8
        c["negotiable"] = c["negotiable"][:11]
        c["negotiable"].append("例外需明确授权、证据与到期复核。")
    cautious["mechanisms"]["trust"]["overdue_loss"] = 6
    scarce = copy.deepcopy(base)
    for c in scarce["roles"].values():
        c["capacity"] = 3
    scarce["mechanisms"]["trust"]["auto_overdue_loss"] = True
    scarce["mechanisms"]["debt"]["carrying_cost"] = {
        k: 2 for k in scarce["mechanisms"]["debt"]["carrying_cost"]
    }
    return [
        {"id": "balanced", "name": "协作自治 · 默认", "config": base},
        {"id": "cautious", "name": "审慎治理 · 加强履约约束", "config": cautious},
        {"id": "scarce", "name": "紧缺交付 · 容量与债务压力", "config": scarce},
    ]


def before_action(w, role, action):
    from ..world import InvalidAction

    ensure(w)
    cfg = w["governance"]["config"]
    c = cfg["roles"][role]
    kind = action.get("type")
    if kind not in c["allowed_tools"]:
        raise InvalidAction("当前角色契约没有授权此工具。")
    from ..domains import domain

    if (
        kind in domain(w).tools
        and "*" not in c["resource_scope"]
        and action.get("target") not in c["resource_scope"]
    ):
        raise InvalidAction("目标超出该岗位当前配置的资源范围。")
    if kind in domain(w).tools and "*" not in c["rack_scope"]:
        rack = action.get("rack") or next(
            (
                a.get("rack")
                for a in w.get("assets", [])
                if a["id"] == action.get("target")
            ),
            None,
        )
        if not rack and action.get("target") in w.get("racks", {}):
            rack = action["target"]
        if rack and rack not in c["rack_scope"]:
            raise InvalidAction("目标机柜超出当前角色契约范围。")
    cost = (
        cfg["mechanisms"]["capacity"]["costs"].get(kind, 0)
        if cfg["mechanisms"]["capacity"]["enabled"]
        else 0
    )
    used = w["relationships"]["capacity_usage"].get(
        role, {"round": w["round"], "used": 0}
    )
    if used["round"] != w["round"]:
        used = {"round": w["round"], "used": 0}
    burden = 0
    mech = cfg["mechanisms"]["debt"]
    if mech["enabled"]:
        burden = sum(
            mech["carrying_cost"].get(d["kind"], 0)
            for d in w["relationships"]["debts"]
            if d["owner"] == role and d["status"] != "resolved"
        )
    effective = max(
        min(c["capacity"], mech["minimum_capacity"]), c["capacity"] - burden
    )
    if cost > 0 and cost + used["used"] > effective:
        raise InvalidAction(
            f'本周期工作点不足：可用 {effective-used["used"]}，此操作需要 {cost}。可协商、等待下一周期或调整配置。'
        )
    return cost, used, effective, burden


def after_action(w, role, cost, used, effective, burden, ev):
    w["relationships"]["capacity_usage"][role] = {
        "round": w["round"],
        "used": used["used"] + cost,
    }
    ev["work_units"] = cost
    ev["capacity_remaining"] = max(0, effective - used["used"] - cost)
    ev["debt_burden"] = burden
