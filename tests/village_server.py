"""Isolated UI fixture. No real model calls or production database access."""

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from opsutopia.server import App
from opsutopia.asgi import create_app


class Provider:
    def complete(self, system, payload):
        time.sleep(0.6)
        return {
            "public_plan": "观察并协调条件。",
            "action": {
                "type": "say",
                "target": "all",
                "message": "请动力核实余量，安全提出最小权限条件，系统确认执行与回滚。",
            },
        }, 3


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        service = App(Path(root) / "test.sqlite", lambda cfg: Provider())
        service.config = lambda owner: {
            "key": "test-provider-only",
            "model": "test-provider",
        }
        uvicorn.run(create_app(service), host="127.0.0.1", port=3003, access_log=False)
