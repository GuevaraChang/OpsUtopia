"""Deprecated stdlib HTTP adapter retained for backwards compatibility tests only."""

from .origins import origin_allowed

import hmac, json, os, re, secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from .server import App, ROOT
from . import world
from .agents import ModelError
from .storage import Busy


class Handler(BaseHTTPRequestHandler):
    server_version = "OpsUtopia/0.1"

    def log_message(self, fmt, *args):
        # Do not log query strings, bodies, provider responses or authorization headers.
        pass

    def session(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except Exception:
            pass
        sid = cookies.get("ops_session")
        sid = sid.value if sid else ""
        app = self.server.app
        # Signed, unguessable owner cookie. Never trust arbitrary client-supplied run ownership.
        if "." in sid:
            owner, sig = sid.split(".", 1)
            expected = hmac.digest(
                self.server.cookie_key, owner.encode(), "sha256"
            ).hex()
            if re.fullmatch(r"[a-f0-9]{48}", owner) and hmac.compare_digest(
                sig, expected
            ):
                return owner, None
        owner = secrets.token_hex(24)
        sig = hmac.digest(self.server.cookie_key, owner.encode(), "sha256").hex()
        return owner, owner + "." + sig

    def send(
        self, status, content, kind="application/json; charset=utf-8", cookie=None
    ):
        raw = (
            json.dumps(content, ensure_ascii=False).encode()
            if kind.startswith("application/json")
            else content
        )
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        if cookie:
            secure = (
                "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            )
            self.send_header(
                "Set-Cookie",
                "ops_session="
                + cookie
                + "; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"
                + secure,
            )
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        path = urlparse(self.path).path
        owner, cookie = self.session()
        try:
            if path == "/health" and self.command == "GET":
                return self.send(
                    200, {"status": "ok", "application": "OpsUtopia"}, cookie=cookie
                )
            app = self.server.app
            if app.token:
                provided = self.headers.get("Authorization", "").removeprefix("Bearer ")
                auth_cookie = SimpleCookie()
                auth_cookie.load(self.headers.get("Cookie", ""))
                saved = auth_cookie.get("ops_access")
                authorized = hmac.compare_digest(provided, app.token) or (
                    saved
                    and hmac.compare_digest(
                        saved.value,
                        hmac.digest(
                            self.server.cookie_key, app.token.encode(), "sha256"
                        ).hex(),
                    )
                )
                if path == "/api/login" and self.command == "POST":
                    b = self.read_body()
                    if not isinstance(b.get("token"), str) or not hmac.compare_digest(
                        b["token"], app.token
                    ):
                        return self.send(
                            401, {"error": "访问口令不正确。"}, cookie=cookie
                        )
                    access = hmac.digest(
                        self.server.cookie_key, app.token.encode(), "sha256"
                    ).hex()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header(
                        "Set-Cookie",
                        "ops_access=" + access + "; HttpOnly; SameSite=Strict; Path=/",
                    )
                    if cookie:
                        self.send_header(
                            "Set-Cookie",
                            "ops_session="
                            + cookie
                            + "; HttpOnly; SameSite=Strict; Path=/",
                        )
                    self.send_header("Content-Length", "11")
                    self.end_headers()
                    self.wfile.write(b'{"ok":true}')
                    return
                if path.startswith("/api/") and not authorized:
                    return self.send(
                        401,
                        {"error": "需要部署访问口令。", "login": True},
                        cookie=cookie,
                    )
            if path.startswith("/api/"):
                if self.command == "POST":
                    origin = self.headers.get("Origin")
                    if not origin_allowed(origin, self.headers.get("Host")):
                        return self.send(
                            403, {"error": "拒绝跨站写入。"}, cookie=cookie
                        )
                    body = self.read_body()
                else:
                    body = {}
                return self.send(
                    200, app.api(owner, self.command, path, body), cookie=cookie
                )
            files = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/village.js": ("village.js", "text/javascript; charset=utf-8"),
                "/governance.js": ("governance.js", "text/javascript; charset=utf-8"),
                "/style.css": ("style.css", "text/css; charset=utf-8"),
            }
            if self.command == "GET" and path in files:
                name, kind = files[path]
                return self.send(200, (ROOT / "web" / name).read_bytes(), kind, cookie)
            self.send(404, {"error": "页面不存在。"}, cookie=cookie)
        except Busy as e:
            self.send(409, {"error": str(e)}, cookie=cookie)
        except KeyError:
            self.send(404, {"error": "对局或接口不存在。"}, cookie=cookie)
        except (ValueError, world.InvalidAction) as e:
            self.send(400, {"error": str(e)}, cookie=cookie)
        except ModelError as e:
            self.send(502, {"error": str(e)}, cookie=cookie)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.send(
                500,
                {"error": "服务器内部错误，未公开敏感信息。请检查服务运行状态。"},
                cookie=cookie,
            )

    def read_body(self):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise ValueError("只接受 application/json。")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32_768:
            raise ValueError("请求体为空或超过 32KB。")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError("请求必须为 JSON 对象。")
        return data


def make_server(host="127.0.0.1", port=3001, app=None):
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.app = app or App()
    # Persist signing secret alongside DB so browser-owned saves survive server restarts.
    secret_path = Path(server.app.store.path).with_suffix(".secret")
    try:
        server.cookie_key = secret_path.read_bytes()
    except FileNotFoundError:
        with secret_path.open("xb") as f:
            os.chmod(secret_path, 0o600)
            f.write(secrets.token_bytes(32))
        server.cookie_key = secret_path.read_bytes()
    return server
