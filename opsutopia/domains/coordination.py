"""General collaboration domain: projects, tickets and shared artifacts, no rack assumptions."""

import copy


class Adapter:
    tools = {}

    def candidates(self, w, role):
        return []

    def initialize(self, w):
        pass

    def observe(self, w, actor):
        return copy.deepcopy(w)

    def execute(self, w, actor, action):
        raise ValueError("该领域没有此专属操作。")

    def summary(self, w):
        return {
            "delivered": sum(d["status"] == "agreed" for d in w["documents"]),
            "total": len(w["documents"]),
            "overloaded": [],
        }
