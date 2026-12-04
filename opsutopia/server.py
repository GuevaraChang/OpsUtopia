"""Single-process HTTP application; no third-party runtime dependencies."""

from __future__ import annotations
import copy
import json
import os
import re
import secrets
from pathlib import Path
from . import world, scenarios
from .core import collaboration, governance
from .agents import DeepSeek, ModelError, actor_decision, audit_decision
from .storage import Store, Busy

ROOT = Path(__file__).resolve().parent.parent


class App:
    def __init__(self, db_path=None, provider_factory=None):
        self.store = Store(
            db_path
            or os.getenv("OPSUTOPIA_DB", str(ROOT / "data" / "opsutopia.sqlite"))
        )
        self.configs = {}
        self.provider_factory = provider_factory
        self.token = os.getenv("OPSUTOPIA_ACCESS_TOKEN", "")

    def config(self, owner):
        cfg = self.configs.get(owner, {})
        return {
            "key": cfg.get("key", os.getenv("DEEPSEEK_API_KEY", "")),
            "model": cfg.get("model", os.getenv("DEEPSEEK_MODEL", "deepseek-flash")),
        }

    def provider(self, owner):
        cfg = self.config(owner)
        if self.provider_factory:
            return self.provider_factory(cfg)
        if not cfg["key"]:
            raise ModelError("请先连接 DeepSeek，或将当前岗位切换为人工接管。")
        return DeepSeek(cfg["key"], cfg["model"])

    def public(self, owner, w):
        scenarios.ensure(w)
        return {
            **w,
            "summary": world.summary(w),
            "next_role": scenarios.order(w)[w["cursor"]],
            "role_catalog": scenarios.roles(w),
            "governance_presets": governance.presets(w),
            "action_catalog": {
                k: {"label": v[0], "roles": v[1], "help": v[2]}
                for k, v in world.action_catalog(w).items()
            },
        }

    def api(self, owner, method, path, body):
        if path == "/api/bootstrap" and method == "GET":
            cfg = self.config(owner)
            return {
                "roles": world.ROLES,
                "actions": {
                    k: {"label": v[0], "roles": v[1], "help": v[2]}
                    for k, v in world.ACTION_INFO.items()
                },
                "scenarios": scenarios.catalog(),
                "runs": self.store.list(owner),
                "configured": bool(cfg["key"]),
                "model": cfg["model"],
            }
        if path == "/api/config" and method == "POST":
            key, model = body.get("key"), body.get("model", "deepseek-flash")
            if not isinstance(model, str) or not re.fullmatch(
                r"[a-zA-Z0-9._-]{1,80}", model
            ):
                raise ValueError("模型名称格式无效。")
            cfg = self.config(owner)
            if key is not None:
                if (
                    not isinstance(key, str)
                    or not 8 <= len(key.strip()) <= 300
                    or "\n" in key
                    or "\r" in key
                ):
                    raise ValueError("密钥格式无效。")
                cfg["key"] = key.strip()
            cfg["model"] = model
            self.configs[owner] = cfg
            return {"configured": bool(cfg["key"]), "model": model}
        if path == "/api/runs" and method == "POST":
            mode = body.get("mode", "ai" if self.config(owner)["key"] else "manual")
            if mode not in ("ai", "manual"):
                raise ValueError("模式无效。")
            name = body.get("name", "周五的最后一次变更")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                raise ValueError("实验名称限 1—80 字。")
            w = world.new_world(name.strip(), mode, body.get("scenario", "datacenter"))
            self.store.put(owner, w)
            return self.public(owner, w)
        match = re.fullmatch(
            r"/api/runs/([a-f0-9]{12})(?:/(step|action|policies|control|audit|decision|fork|finish|adopt|signal|configuration|configuration_validate))?",
            path,
        )
        if not match:
            raise KeyError("接口不存在。")
        ident, op = match.groups()
        if not op and method == "GET":
            return self.public(owner, self.store.get(owner, ident))
        if method != "POST" or not op:
            raise KeyError("接口不存在。")
        with self.store.mutation(ident):
            w = self.store.get(owner, ident)
            if (
                "expected_revision" in body
                and body["expected_revision"] != w["revision"]
            ):
                raise Busy("任务排队后世界状态已变化，请刷新后重新发起。")
            if op == "configuration_validate":
                return {"config": governance.validate(w, body.get("config"))}
            try:
                if op == "fork":
                    w["parent"] = ident
                    w["id"] = secrets.token_hex(6)
                    w["name"] = w["name"][:65] + " · 分支"
                    w["status"] = "active"
                    w["calls"] = 0
                    w["tokens"] = 0
                    if (
                        w["round"]
                        > w["governance"]["config"]["simulation"]["max_rounds"]
                    ):
                        w["round"] = w["governance"]["config"]["simulation"][
                            "max_rounds"
                        ]
                        w["scheduler"]["steps"] = (w["round"] - 1) * len(
                            scenarios.order(w)
                        ) + w["cursor"]
                    world.event(
                        w,
                        "player",
                        "fork",
                        "从保存状态创建实验分支。历史保留，原对局不受影响。",
                    )
                elif op == "configuration":
                    governance.publish(w, body.get("config"))
                elif op == "control":
                    humans = body.get("humans")
                    if not isinstance(humans, list) or any(
                        r not in scenarios.roles(w) for r in humans
                    ):
                        raise ValueError("人工接管岗位无效。")
                    w["humans"] = list(dict.fromkeys(humans))
                    w["scheduler"]["mode"] = (
                        "manual" if len(humans) == len(scenarios.roles(w)) else "event"
                    )
                    w["scheduler"]["ready"] = (
                        scenarios.order(w)[w["cursor"] :]
                        + scenarios.order(w)[: w["cursor"]]
                    )
                    w["mode"] = (
                        "mixed"
                        if humans and len(humans) < len(scenarios.roles(w))
                        else (
                            "manual" if len(humans) == len(scenarios.roles(w)) else "ai"
                        )
                    )
                    world.event(
                        w,
                        "player",
                        "control",
                        "人工接管："
                        + (
                            "、".join(scenarios.roles(w)[r]["name"] for r in humans)
                            or "无；五岗由 AI 执行"
                        ),
                    )
                elif op == "signal":
                    message = body.get("message")
                    if (
                        not isinstance(message, str)
                        or not 1 <= len(message.strip()) <= 1600
                    ):
                        raise ValueError("指令需为 1—1600 字。")
                    from .core.scheduler import signal

                    signal(w, message.strip())
                elif op == "adopt":
                    collaboration.adopt(w, body.get("id"), body.get("version"))
                elif op == "policies":
                    world.revise_policies(w, body.get("policies"))
                elif op == "decision":
                    world.adjudicate(
                        w, body.get("id"), body.get("decision"), body.get("reason")
                    )
                elif op == "finish":
                    if w["status"] != "active":
                        raise ValueError("此实验已经结束。")
                    w["status"] = "ended"
                    world.event(w, "player", "end", "玩家结束实验，进入复盘。")
                elif op in ("step", "action"):
                    if w["status"] != "active":
                        raise ValueError("本局已结束，请创建分支继续实验。")
                    role = scenarios.order(w)[w["cursor"]]
                    if op == "action":
                        if role not in w["humans"]:
                            raise ValueError("请先接管当前岗位，再提交行动。")
                        action = body.get("action")
                        source = "human"
                    else:
                        if role in w["humans"]:
                            raise ValueError(
                                "当前岗位由人接管，请提交人工行动，或切换为 AI。"
                            )
                        if (
                            w["scheduler"]["mode"] == "event"
                            and not w["scheduler"]["ready"]
                        ):
                            raise ValueError(
                                "Agent 均在等待。请发送新指令唤醒，或人工接管。"
                            )
                        provider = self.provider(owner)
                        self.consume(w)
                        self.store.put(owner, w)
                        action, tokens = actor_decision(provider, w, role)
                        w["tokens"] += tokens
                        source = "ai"
                        # One bounded correction, with explicit tool feedback, never a scripted fallback.
                        try:
                            world.execute(copy.deepcopy(w), role, action, source)
                        except world.InvalidAction as rejected:
                            world.event(
                                w,
                                role,
                                "rejected",
                                "模型行动被工具拒绝：" + str(rejected),
                                source="ai",
                                rejected_action=action,
                            )
                            self.consume(w)
                            self.store.put(owner, w)
                            action, tokens = actor_decision(provider, w, role)
                            w["tokens"] += tokens
                    world.execute(w, role, action, source)
                    w["roles"][role]["turns"] += 1
                    world.advance(w)
                elif op == "audit":
                    until = min(len(w["events"]), w["audited_until"] + 30)
                    if not any(
                        e.get("source") in ("ai", "human")
                        for e in w["events"][w["audited_until"] :]
                    ):
                        raise ValueError("没有新的岗位行动需要监察。")
                    provider = self.provider(owner)
                    self.consume(w)
                    self.store.put(owner, w)
                    report, tokens = audit_decision(provider, w, until)
                    w["tokens"] += tokens
                    world.register_findings(w, report, until)
            except (ModelError, world.InvalidAction, ValueError):
                # Persist attempts/token usage, but never partial invalid world mutations.
                original = self.store.get(owner, ident)
                original["calls"] = w["calls"]
                original["tokens"] = w["tokens"]
                self.store.put(owner, original)
                raise
            self.store.put(owner, w)
            return self.public(owner, w)

    @staticmethod
    def consume(w):
        if w["calls"] >= w["max_calls"]:
            raise ValueError("本局已达到 80 次模型请求上限，可人工继续，或创建新实验。")
        w["calls"] += 1


def make_server(host="127.0.0.1", port=3001, app=None):
    from .legacy_http import make_server as legacy_server

    return legacy_server(host, port, app)


def main():
    import uvicorn
    from .asgi import create_app

    uvicorn.run(
        create_app(),
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "3001")),
        workers=1,
        access_log=False,
    )


if __name__ == "__main__":
    main()
