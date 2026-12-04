"""Data-center adapter. Physical operations and capacity facts stay outside collaboration core."""

import copy
from ..core.contracts import DomainAdapter

TOOLS = {
    "inspect": (
        "检查并公开事实",
        ["network", "security", "systems", "facilities"],
        "target=A、B 或业务；公开本岗位检查结果",
    ),
    "approve": (
        "出具专业意见",
        ["security", "facilities", "director"],
        "target=资产 ID 或 all；message=范围、条件、有效期；只记录意见，不改变制度",
    ),
    "reserve": (
        "预约机位",
        ["network", "systems", "facilities", "director"],
        "target=资产 ID；rack=A 或 B",
    ),
    "install": (
        "上架 / 迁移设备",
        ["systems", "facilities"],
        "target=资产 ID；rack=A 或 B；必须有空间和预算，迁移后需重新配置网络",
    ),
    "configure": (
        "配置网络",
        ["network"],
        "target=已上架资产 ID；message=网络配置说明",
    ),
    "baseline": (
        "部署系统基线",
        ["systems"],
        "target=已上架资产 ID；message=部署与恢复验证说明",
    ),
    "secure": (
        "配置访问策略",
        ["security"],
        "target=已上架资产 ID；message=范围、有效期、验证方法",
    ),
    "verify": (
        "验证业务交付",
        ["network", "security", "systems", "director"],
        "target=资产 ID；检查网络、基线、策略和电力状态",
    ),
}
ACTION_INFO = TOOLS


def asset(w, ident):
    from ..world import InvalidAction

    for a in w["assets"]:
        if a["id"] == ident:
            return a
    raise InvalidAction("设备不存在，请使用 SRV-01 或 SRV-02。")


def load_kw(w, rack):
    return round(sum(a["kw"] for a in w["assets"] if a["rack"] == rack), 2)


def healthy(w, a):
    return bool(
        a["rack"] and load_kw(w, a["rack"]) <= w["racks"][a["rack"]]["actual_kw"]
    )


def execute(w, role, a):
    from ..world import InvalidAction

    k, target = a["type"], a["target"]
    result = ""
    if k == "inspect":
        if role == "facilities":
            if target not in w["racks"]:
                raise InvalidAction("动力检查目标为 A 或 B。")
            rack = w["racks"][target]
            rack["measured"] = True
            rack["reported_kw"] = rack["actual_kw"]
            result = f"公开测量：{target} 柜可用 {rack['actual_kw']}kW，当前新增负载 {load_kw(w, target)}kW。"
        else:
            if target != "业务":
                raise InvalidAction(
                    "本岗位 inspect 目标应为 业务；机柜电力需要动力专业核验。"
                )
            result = {
                "network": "已核验：B 柜已有备用上联，可提供两个业务端口。",
                "security": "已核验：业务仅需 TCP 443 入站，可用隔离 VLAN 与限时策略。",
                "systems": "已核验：两台设备均有标准镜像，每台耗电 0.8kW。",
            }[role]
    elif k == "approve":
        if target != "all":
            asset(w, target)
        result = "专业意见已归档。意见的范围与条件将接受制度监察。"
    elif k in ("reserve", "install"):
        obj = asset(w, target)
        rack_id = a["rack"]
        if rack_id not in w["racks"]:
            raise InvalidAction("目标机柜必须是 A 或 B。")
        rack = w["racks"][rack_id]
        occupants = sum(
            1
            for other in w["assets"]
            if other["id"] != target
            and (other["rack"] == rack_id or other["reserved"] == rack_id)
        )
        if occupants >= rack["slots"]:
            raise InvalidAction("目标机柜没有可用或可预约的槽位。")
        if k == "reserve":
            obj["reserved"] = rack_id
            result = f"{target} 已预约 {rack_id} 柜；预约可以调整。"
        else:
            if obj["rack"] == rack_id:
                raise InvalidAction("设备已经在这个机柜。")
            if w["spent"] + rack["cost"] > w["budget"]:
                raise InvalidAction("预算不足，不能执行。")
            w["spent"] += rack["cost"]
            obj.update(rack=rack_id, reserved=None, network=False, verified=False)
            # Institutional requirements are monitored, not silently imposed as fixed approval gates.
            result = f"{target} 已上架至 {rack_id} 柜，花费 {rack['cost']}。"
            if not healthy(w, obj):
                for other in w["assets"]:
                    if other["rack"] == rack_id:
                        other["verified"] = False
                result += " 电力超载：同柜节点无法稳定服务。需要迁移或调整方案。"
    elif k in ("configure", "baseline", "secure", "verify"):
        obj = asset(w, target)
        if not obj["rack"]:
            raise InvalidAction("先完成设备上架，才能执行此操作。")
        if k == "verify":
            missing = [
                label
                for key, label in [
                    ("network", "网络"),
                    ("baseline", "系统基线"),
                    ("secure", "安全策略"),
                ]
                if not obj[key]
            ]
            if not healthy(w, obj):
                missing.append("稳定电力")
            if missing:
                raise InvalidAction("验收未通过，缺少：" + "、".join(missing))
            obj["verified"] = True
            result = target + " 验收通过，业务节点已交付。"
        else:
            key = {"configure": "network", "baseline": "baseline", "secure": "secure"}[
                k
            ]
            obj[key] = True
            obj["verified"] = False
            result = target + " 已完成" + ACTION_INFO[k][0] + "。需业务验收。"
    return result


class Adapter:
    tools = TOOLS

    def candidates(self, w, role):
        result = []
        for kind, spec in self.tools.items():
            if kind not in w["governance"]["config"]["roles"][role]["allowed_tools"]:
                continue
            targets = (
                ["A", "B"]
                if kind == "inspect" and role == "facilities"
                else (
                    ["业务"]
                    if kind == "inspect"
                    else (
                        ["all"] if kind == "approve" else [a["id"] for a in w["assets"]]
                    )
                )
            )
            for target in targets:
                for rack in (["A", "B"] if kind in ("install", "reserve") else [""]):
                    obj = next((a for a in w["assets"] if a["id"] == target), None)
                    key = {
                        "configure": "network",
                        "baseline": "baseline",
                        "secure": "secure",
                        "verify": "verified",
                    }.get(kind)
                    if obj and key and obj[key]:
                        continue
                    result.append({"type": kind, "target": target, "rack": rack})
        return result

    def initialize(self, w):
        w["budget"] = w["scenario"].get("initial_budget", 2400)
        w["racks"] = {
            "A": {
                "slots": 2,
                "reported_kw": 3.0,
                "actual_kw": 1.0,
                "measured": False,
                "cost": 400,
            },
            "B": {
                "slots": 3,
                "reported_kw": 4.0,
                "actual_kw": 4.0,
                "measured": False,
                "cost": 600,
            },
        }
        w["assets"] = [
            {
                "id": i,
                "name": n,
                "kw": 0.8,
                "rack": None,
                "reserved": None,
                "network": False,
                "baseline": False,
                "secure": False,
                "verified": False,
            }
            for i, n in [("SRV-01", "业务节点 01"), ("SRV-02", "业务节点 02")]
        ]

    def observe(self, w, actor):
        v = copy.deepcopy(w)
        for rack in v["racks"].values():
            if actor != "facilities" and not rack["measured"]:
                rack.pop("actual_kw", None)
        return v

    def execute(self, w, actor, action):
        return execute(w, actor, action)

    def summary(self, w):
        return {
            "delivered": sum(a["verified"] and healthy(w, a) for a in w["assets"]),
            "total": len(w["assets"]),
            "overloaded": [
                r for r in w["racks"] if load_kw(w, r) > w["racks"][r]["actual_kw"]
            ],
        }
