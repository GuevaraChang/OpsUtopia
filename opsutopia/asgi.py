"""FastAPI transport adapter. Domain and scenarios do not depend on ASGI."""

import hmac
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool
from .server import App, ROOT
from .agents import ModelError
from .origins import origin_allowed
from .storage import Busy
from .core.jobs import JobRunner


class JobCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["step", "audit", "autoplay"]
    expected_revision: int | None = Field(default=None, ge=0)
    max_steps: int = Field(default=80, ge=1, le=80)


class RunCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(default="新的协作实验", min_length=1, max_length=80)
    mode: Literal["ai", "manual"] = "manual"
    scenario: str = Field(default="datacenter", max_length=61)


def create_app(service=None):
    service = service or App()
    keypath = Path(service.store.path).with_suffix(".secret")
    try:
        secret = keypath.read_bytes()
    except FileNotFoundError:
        secret = secrets.token_bytes(32)
        fd = os.open(keypath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secret)

    @asynccontextmanager
    async def lifespan(app):
        app.state.runner = JobRunner(service)
        yield
        app.state.runner.close()

    app = FastAPI(
        title="OpsUtopia",
        version="0.4",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.state.service = service

    def signature(s):
        return hmac.digest(secret, s.encode(), "sha256").hex()

    @app.middleware("http")
    async def boundary(request, call_next):
        if request.method == "POST":
            origin = request.headers.get("origin")
            if not origin_allowed(origin, request.headers.get("host")):
                return JSONResponse({"error": "拒绝跨站写入。"}, 403)
            try:
                length = int(request.headers.get("content-length", "0"))
            except ValueError:
                length = -1
            if (
                not 0
                < length
                <= (
                    262144
                    if request.url.path.endswith(
                        ("/configuration", "/configuration_validate")
                    )
                    else 32768
                )
            ):
                return JSONResponse({"error": "请求体为空或超过 32KB。"}, 413)
        cookie = request.cookies.get("ops_session", "")
        parts = cookie.split(".")
        valid = (
            len(parts) == 2
            and re.fullmatch(r"[a-f0-9]{48}", parts[0])
            and hmac.compare_digest(parts[1], signature(parts[0]))
        )
        owner = parts[0] if valid else secrets.token_hex(24)
        request.state.owner = owner
        token = service.token
        authorized = (
            not token
            or hmac.compare_digest(
                request.headers.get("authorization", "").removeprefix("Bearer "), token
            )
            or hmac.compare_digest(
                request.cookies.get("ops_access", ""), signature(token)
            )
        )
        if (
            (
                request.url.path.startswith("/api/")
                or request.url.path == "/openapi.json"
            )
            and request.url.path != "/api/login"
            and not authorized
        ):
            response = JSONResponse({"error": "需要部署访问口令。", "login": True}, 401)
        else:
            try:
                response = await call_next(request)
            except Exception:
                response = JSONResponse(
                    {"error": "服务器内部错误，未公开敏感信息。"}, 500
                )
        if not valid:
            response.set_cookie(
                "ops_session",
                owner + "." + signature(owner),
                httponly=True,
                samesite="strict",
                secure=request.headers.get("x-forwarded-proto") == "https",
                max_age=31536000,
            )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        return response

    async def body(request):
        if not request.headers.get("content-type", "").startswith("application/json"):
            raise ValueError("只接受 application/json。")
        value = await request.json()
        if not isinstance(value, dict):
            raise ValueError("请求必须是 JSON 对象。")
        return value

    @app.exception_handler(ValueError)
    async def invalid(request, error):
        return JSONResponse({"error": str(error)}, 400)

    @app.exception_handler(KeyError)
    async def missing(request, error):
        return JSONResponse({"error": "对局或接口不存在。"}, 404)

    @app.exception_handler(Busy)
    async def conflict(request, error):
        return JSONResponse({"error": str(error)}, 409)

    @app.exception_handler(ModelError)
    async def provider_error(request, error):
        return JSONResponse({"error": str(error)}, 502)

    @app.get("/health")
    async def health():
        return {"status": "ok", "application": "OpsUtopia", "version": "0.4"}

    @app.post("/api/login")
    async def login(request: Request):
        b = await body(request)
        if (
            not isinstance(b.get("token"), str)
            or not service.token
            or not hmac.compare_digest(b["token"], service.token)
        ):
            return JSONResponse({"error": "访问口令不正确。"}, 401)
        response = JSONResponse({"ok": True})
        response.set_cookie(
            "ops_access",
            signature(service.token),
            httponly=True,
            samesite="strict",
            secure=request.headers.get("x-forwarded-proto") == "https",
        )
        return response

    @app.post("/api/runs/{ident}/jobs")
    async def enqueue(ident: str, command: JobCommand, request: Request):
        b = command.model_dump(exclude_none=True)
        key = request.headers.get("idempotency-key", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{8,100}", key):
            raise ValueError("请提供 8—100 字符的 Idempotency-Key。")
        result = await run_in_threadpool(
            service.store.enqueue,
            request.state.owner,
            ident,
            b["operation"],
            {k: v for k, v in b.items() if k != "operation"},
            key,
        )
        return JSONResponse(result, 202)

    @app.get("/api/runs/{ident}/jobs")
    async def jobs(ident: str, request: Request):
        return {
            "jobs": await run_in_threadpool(
                service.store.jobs, request.state.owner, ident
            )
        }

    @app.post("/api/jobs/{jid}/pause")
    async def pause_job(jid: str, request: Request):
        return await run_in_threadpool(
            service.store.request_pause, request.state.owner, jid
        )

    @app.get("/api/jobs/{jid}")
    async def job(jid: str, request: Request):
        return await run_in_threadpool(service.store.job, request.state.owner, jid)

    @app.get("/api/runs/{ident}/events")
    async def events(ident: str, request: Request, after: int = 0):
        if after < 0:
            raise ValueError("事件游标不能为负数。")
        return {
            "events": await run_in_threadpool(
                service.store.events, request.state.owner, ident, after, 100
            )
        }

    @app.post("/api/runs")
    async def create_run(command: RunCommand, request: Request):
        return await run_in_threadpool(
            service.api, request.state.owner, "POST", "/api/runs", command.model_dump()
        )

    @app.get("/api/{path:path}", operation_id="read_simulation_resource")
    @app.post("/api/{path:path}", operation_id="execute_simulation_command")
    async def api(path: str, request: Request):
        if request.method == "POST" and path.rsplit("/", 1)[-1] in ("step", "audit"):
            raise ValueError("模型操作请使用 jobs 接口，避免长连接与无界 HTTP 并发。")
        b = await body(request) if request.method == "POST" else {}
        return await run_in_threadpool(
            service.api, request.state.owner, request.method, "/api/" + path, b
        )

    @app.get("/")
    async def index():
        return FileResponse(ROOT / "web" / "index.html")

    @app.get("/app.js")
    async def javascript():
        return FileResponse(ROOT / "web" / "app.js", media_type="text/javascript")

    @app.get("/village.js")
    async def village_script():
        return FileResponse(ROOT / "web" / "village.js", media_type="text/javascript")

    @app.get("/governance.js")
    async def governance_script():
        return FileResponse(
            ROOT / "web" / "governance.js", media_type="text/javascript"
        )

    @app.get("/style.css")
    async def css():
        return FileResponse(ROOT / "web" / "style.css", media_type="text/css")

    return app
