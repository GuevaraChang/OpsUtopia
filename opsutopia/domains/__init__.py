"""Trusted adapter registry; manifests select installed adapters, never execute uploaded code."""

from .datacenter import Adapter as DataCenter
from .coordination import Adapter as Coordination

REGISTRY = {"datacenter": DataCenter(), "coordination": Coordination()}


def register(name, adapter):
    if name in REGISTRY:
        raise ValueError("领域已注册。")
    for attr in ("tools", "initialize", "observe", "execute", "summary", "candidates"):
        if not hasattr(adapter, attr):
            raise ValueError("领域适配器不完整。")
    REGISTRY[name] = adapter


def domain(w):
    return REGISTRY[w["scenario"]["domain"]]
