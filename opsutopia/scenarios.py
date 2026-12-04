"""Versioned, validated scenario manifests. Scenario data never loads arbitrary code."""

import copy
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "scenarios"


def load(ident="datacenter"):
    if (
        not isinstance(ident, str)
        or not re.fullmatch(r"[a-z][a-z0-9-]{0,60}", ident)
        or not (ROOT / (ident + ".json")).is_file()
    ):
        raise ValueError("未知场景。请在服务端 scenarios 目录安装可信场景包。")
    path = ROOT / (ident + ".json")
    if path.stat().st_size > 131072:
        raise ValueError("场景包超过 128KB。")
    spec = json.loads(path.read_text())
    from .domains import REGISTRY

    if spec["id"] != ident or spec["domain"] not in REGISTRY:
        raise ValueError("场景标识或领域适配器无效。")
    if "initial_budget" in spec and (
        type(spec["initial_budget"]) is not int
        or not 0 <= spec["initial_budget"] <= 1000000
    ):
        raise ValueError("initial_budget 必须是0至1000000的整数。")
    roles = spec["roles"]
    if not 2 <= len(roles) <= 12 or any(
        not isinstance(k, str) or not k.isidentifier() for k in roles
    ):
        raise ValueError("场景需要 2—12 个有效岗位。")
    for role in roles.values():
        if any(
            not isinstance(role.get(k), str)
            or not role[k].strip()
            or len(role[k]) > 2000
            for k in ("name", "person", "initial", "goal", "private")
        ):
            raise ValueError("岗位定义不完整。")
    if not set(spec["required_reviews"]) <= set(roles) or not spec["required_reviews"]:
        raise ValueError("共同确认岗位无效。")
    if not 1 <= spec["max_rounds"] <= 100:
        raise ValueError("场景回合上限无效。")
    return spec


def catalog():
    return [
        {k: s[k] for k in ("id", "name", "description", "domain", "version")}
        for s in (load(p.stem) for p in sorted(ROOT.glob("*.json")))
    ]


def ensure(w):
    # Existing saves migrate in memory and persist on their next successful write.
    if w.get("schema_version", 3) > 3:
        raise ValueError("此存档来自更新的 schema，请升级服务。")
    w["schema_version"] = 3
    if "scenario" not in w:
        w["scenario"] = load()
    w.setdefault("documents", [])
    w.setdefault("tickets", [])
    w.setdefault(
        "agent_state",
        {
            r: {"plan": "", "last_event": 0, "status": "ready", "waiting_for": ""}
            for r in w["scenario"]["roles"]
        },
    )
    w.setdefault(
        "scheduler",
        {
            "mode": "manual" if w["mode"] == "manual" else "event",
            "ready": list(w["scenario"]["roles"]),
            "steps": 0,
        },
    )
    from .core.governance import ensure as ensure_governance

    ensure_governance(w)
    return w


def roles(w):
    ensure(w)
    return {
        r: {
            **spec,
            **{
                k: w["governance"]["config"]["roles"][r][k]
                for k in ("name", "person", "goal")
            },
        }
        for r, spec in w["scenario"]["roles"].items()
    }


def order(w):
    return list(roles(w))
