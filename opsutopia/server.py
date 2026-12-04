"""Single-process HTTP application; no third-party runtime dependencies."""
from __future__ import annotations
import copy
import hmac
import json
import os
import re
import secrets
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from . import world
from .agents import DeepSeek, ModelError, actor_decision, audit_decision
from .storage import Store, Busy

ROOT = Path(__file__).resolve().parent.parent

class App:
    def __init__(self, db_path=None, provider_factory=None):
        self.store = Store(db_path or os.getenv('OPSUTOPIA_DB', str(ROOT / 'data' / 'opsutopia.sqlite')))
        self.configs = {}
        self.provider_factory = provider_factory
        self.token = os.getenv('OPSUTOPIA_ACCESS_TOKEN', '')

    def config(self, owner):
        cfg = self.configs.get(owner, {})
        return {'key': cfg.get('key', os.getenv('DEEPSEEK_API_KEY', '')), 'model': cfg.get('model', os.getenv('DEEPSEEK_MODEL', 'deepseek-flash'))}

    def provider(self, owner):
        cfg = self.config(owner)
        if self.provider_factory:
            return self.provider_factory(cfg)
        if not cfg['key']:
            raise ModelError('请先连接 DeepSeek，或将当前岗位切换为人工接管。')
        return DeepSeek(cfg['key'], cfg['model'])

    def public(self, owner, w):
        return {**w, 'summary': world.summary(w), 'next_role': world.ORDER[w['cursor']]}

    def api(self, owner, method, path, body):
        if path == '/api/bootstrap' and method == 'GET':
            cfg = self.config(owner)
            return {'roles': world.ROLES, 'actions': {k: {'label': v[0], 'roles': v[1], 'help': v[2]} for k, v in world.ACTION_INFO.items()},
                    'runs': self.store.list(owner), 'configured': bool(cfg['key']), 'model': cfg['model']}
        if path == '/api/config' and method == 'POST':
            key, model = body.get('key'), body.get('model', 'deepseek-flash')
            if not isinstance(model, str) or not re.fullmatch(r'[a-zA-Z0-9._-]{1,80}', model):
                raise ValueError('模型名称格式无效。')
            cfg = self.config(owner)
            if key is not None:
                if not isinstance(key, str) or not 8 <= len(key.strip()) <= 300 or '\n' in key or '\r' in key:
                    raise ValueError('密钥格式无效。')
                cfg['key'] = key.strip()
            cfg['model'] = model
            self.configs[owner] = cfg
            return {'configured': bool(cfg['key']), 'model': model}
        if path == '/api/runs' and method == 'POST':
            mode = body.get('mode', 'ai' if self.config(owner)['key'] else 'manual')
            if mode not in ('ai', 'manual'):
                raise ValueError('模式无效。')
            name = body.get('name', '周五的最后一次变更')
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
                raise ValueError('实验名称限 1—80 字。')
            w = world.new_world(name.strip(), mode)
            self.store.put(owner, w)
            return self.public(owner, w)
        match = re.fullmatch(r'/api/runs/([a-f0-9]{12})(?:/(step|action|policies|control|audit|decision|fork|finish))?', path)
        if not match:
            raise KeyError('接口不存在。')
        ident, op = match.groups()
        if not op and method == 'GET':
            return self.public(owner, self.store.get(owner, ident))
        if method != 'POST' or not op:
            raise KeyError('接口不存在。')
        with self.store.mutation(ident):
            w = self.store.get(owner, ident)
            try:
                if op == 'fork':
                    w['parent'] = ident
                    w['id'] = secrets.token_hex(6)
                    w['name'] = (w['name'][:65] + ' · 分支')
                    w['status'] = 'active'
                    w['calls'] = 0
                    w['tokens'] = 0
                    if w['round'] > 12:
                        w['round'] = 12
                    world.event(w, 'player', 'fork', '从保存状态创建实验分支。历史保留，原对局不受影响。')
                elif op == 'control':
                    humans = body.get('humans')
                    if not isinstance(humans, list) or any(r not in world.ROLES for r in humans):
                        raise ValueError('人工接管岗位无效。')
                    w['humans'] = list(dict.fromkeys(humans))
                    w['mode'] = 'mixed' if humans and len(humans) < 5 else ('manual' if len(humans) == 5 else 'ai')
                    world.event(w, 'player', 'control', '人工接管：' + ('、'.join(world.ROLES[r]['name'] for r in humans) or '无；五岗由 AI 执行'))
                elif op == 'policies':
                    world.revise_policies(w, body.get('policies'))
                elif op == 'decision':
                    world.adjudicate(w, body.get('id'), body.get('decision'), body.get('reason'))
                elif op == 'finish':
                    if w['status'] != 'active':
                        raise ValueError('此实验已经结束。')
                    w['status'] = 'ended'
                    world.event(w, 'player', 'end', '玩家结束实验，进入复盘。')
                elif op in ('step', 'action'):
                    if w['status'] != 'active':
                        raise ValueError('本局已结束，请创建分支继续实验。')
                    role = world.ORDER[w['cursor']]
                    if op == 'action':
                        if role not in w['humans']:
                            raise ValueError('请先接管当前岗位，再提交行动。')
                        action = body.get('action')
                        source = 'human'
                    else:
                        if role in w['humans']:
                            raise ValueError('当前岗位由人接管，请提交人工行动，或切换为 AI。')
                        provider = self.provider(owner)
                        self.consume(w)
                        action, tokens = actor_decision(provider, w, role)
                        w['tokens'] += tokens
                        source = 'ai'
                        # One bounded correction, with explicit tool feedback, never a scripted fallback.
                        try:
                            world.execute(copy.deepcopy(w), role, action, source)
                        except world.InvalidAction as rejected:
                            world.event(w, role, 'rejected', '模型行动被工具拒绝：' + str(rejected), source='ai', rejected_action=action)
                            self.consume(w)
                            action, tokens = actor_decision(provider, w, role)
                            w['tokens'] += tokens
                    world.execute(w, role, action, source)
                    w['roles'][role]['turns'] += 1
                    world.advance(w)
                elif op == 'audit':
                    until = len(w['events'])
                    if not any(e.get('source') in ('ai', 'human') for e in w['events'][w['audited_until']:]):
                        raise ValueError('没有新的岗位行动需要监察。')
                    provider = self.provider(owner)
                    self.consume(w)
                    report, tokens = audit_decision(provider, w)
                    w['tokens'] += tokens
                    world.register_findings(w, report, until)
            except (ModelError, world.InvalidAction, ValueError):
                # Persist attempts/token usage, but never partial invalid world mutations.
                original = self.store.get(owner, ident)
                original['calls'] = w['calls']
                original['tokens'] = w['tokens']
                self.store.put(owner, original)
                raise
            self.store.put(owner, w)
            return self.public(owner, w)

    @staticmethod
    def consume(w):
        if w['calls'] >= w['max_calls']:
            raise ValueError('本局已达到 80 次模型请求上限，可人工继续，或创建新实验。')
        w['calls'] += 1

class Handler(BaseHTTPRequestHandler):
    server_version = 'OpsUtopia/0.1'

    def log_message(self, fmt, *args):
        # Do not log query strings, bodies, provider responses or authorization headers.
        pass

    def session(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get('Cookie', ''))
        except Exception:
            pass
        sid = cookies.get('ops_session')
        sid = sid.value if sid else ''
        app = self.server.app
        # Signed, unguessable owner cookie. Never trust arbitrary client-supplied run ownership.
        if '.' in sid:
            owner, sig = sid.split('.', 1)
            expected = hmac.digest(self.server.cookie_key, owner.encode(), 'sha256').hex()
            if re.fullmatch(r'[a-f0-9]{48}', owner) and hmac.compare_digest(sig, expected):
                return owner, None
        owner = secrets.token_hex(24)
        sig = hmac.digest(self.server.cookie_key, owner.encode(), 'sha256').hex()
        return owner, owner + '.' + sig

    def send(self, status, content, kind='application/json; charset=utf-8', cookie=None):
        raw = json.dumps(content, ensure_ascii=False).encode() if kind.startswith('application/json') else content
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie:
            secure = '; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' else ''
            self.send_header('Set-Cookie', 'ops_session=' + cookie + '; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000' + secure)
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
            if path == '/health' and self.command == 'GET':
                return self.send(200, {'status': 'ok', 'application': 'OpsUtopia'}, cookie=cookie)
            app = self.server.app
            if app.token:
                provided = self.headers.get('Authorization', '').removeprefix('Bearer ')
                auth_cookie = SimpleCookie()
                auth_cookie.load(self.headers.get('Cookie', ''))
                saved = auth_cookie.get('ops_access')
                authorized = hmac.compare_digest(provided, app.token) or (saved and hmac.compare_digest(saved.value, hmac.digest(self.server.cookie_key, app.token.encode(), 'sha256').hex()))
                if path == '/api/login' and self.command == 'POST':
                    b = self.read_body()
                    if not isinstance(b.get('token'), str) or not hmac.compare_digest(b['token'], app.token):
                        return self.send(401, {'error': '访问口令不正确。'}, cookie=cookie)
                    access = hmac.digest(self.server.cookie_key, app.token.encode(), 'sha256').hex()
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Set-Cookie', 'ops_access=' + access + '; HttpOnly; SameSite=Strict; Path=/')
                    if cookie:
                        self.send_header('Set-Cookie', 'ops_session=' + cookie + '; HttpOnly; SameSite=Strict; Path=/')
                    self.send_header('Content-Length', '11')
                    self.end_headers()
                    self.wfile.write(b'{"ok":true}')
                    return
                if path.startswith('/api/') and not authorized:
                    return self.send(401, {'error': '需要部署访问口令。', 'login': True}, cookie=cookie)
            if path.startswith('/api/'):
                if self.command == 'POST':
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        return self.send(403, {'error': '拒绝跨站写入。'}, cookie=cookie)
                    body = self.read_body()
                else:
                    body = {}
                return self.send(200, app.api(owner, self.command, path, body), cookie=cookie)
            files = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
            if self.command == 'GET' and path in files:
                name, kind = files[path]
                return self.send(200, (ROOT / 'web' / name).read_bytes(), kind, cookie)
            self.send(404, {'error': '页面不存在。'}, cookie=cookie)
        except Busy as e:
            self.send(409, {'error': str(e)}, cookie=cookie)
        except KeyError:
            self.send(404, {'error': '对局或接口不存在。'}, cookie=cookie)
        except (ValueError, world.InvalidAction) as e:
            self.send(400, {'error': str(e)}, cookie=cookie)
        except ModelError as e:
            self.send(502, {'error': str(e)}, cookie=cookie)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            self.send(500, {'error': '服务器内部错误，未公开敏感信息。请检查服务运行状态。'}, cookie=cookie)

    def read_body(self):
        if not self.headers.get('Content-Type', '').startswith('application/json'):
            raise ValueError('只接受 application/json。')
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 32_768:
            raise ValueError('请求体为空或超过 32KB。')
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError('请求必须为 JSON 对象。')
        return data

def make_server(host='127.0.0.1', port=3001, app=None):
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.app = app or App()
    # Persist signing secret alongside DB so browser-owned saves survive server restarts.
    secret_path = Path(server.app.store.path).with_suffix('.secret')
    try:
        server.cookie_key = secret_path.read_bytes()
    except FileNotFoundError:
        with secret_path.open('xb') as f:
            os.chmod(secret_path, 0o600)
            f.write(secrets.token_bytes(32))
        server.cookie_key = secret_path.read_bytes()
    return server

def main():
    host = os.getenv('HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '3001'))
    server = make_server(host, port)
    print(f'OpsUtopia listening on {host}:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
