"""离线演示站点：登录页 + 会话 cookie + 含变化数值的仪表盘。

只依赖 Python 标准库，默认只监听 127.0.0.1，供 monitor.py 本地演示与集成测试使用。

运行：
    python demo_site/server.py            # http://127.0.0.1:8765
    python demo_site/server.py --port 9000 --username alice --password secret

接口：
    GET  /                 未登录时跳转到 /login，已登录显示仪表盘
    GET  /login            登录页
    POST /login            校验账号密码，成功后下发会话 cookie（sid）
    POST /logout           注销当前会话
    GET|POST /change       让仪表盘数值发生变化：?to=150 指定值，?by=5 增量，默认 +1
"""

from __future__ import annotations

import argparse
import html
import json
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = 8765
SESSION_COOKIE = "sid"

LOGIN_PAGE = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>登录 - Demo Monitor</title></head>
<body>
  <h1>登录</h1>
  {error}
  <form method="post" action="/login">
    <label>用户名 <input id="username" name="username" autocomplete="username"></label>
    <label>密码 <input id="password" name="password" type="password" autocomplete="current-password"></label>
    <button type="submit">登录</button>
  </form>
</body>
</html>
"""

DASHBOARD_PAGE = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>仪表盘 - Demo Monitor</title></head>
<body>
  <h1>仪表盘</h1>
  <p>今日订单数：<span id="metric-value">{value}</span></p>
  <form method="post" action="/logout"><button type="submit">退出登录</button></form>
</body>
</html>
"""


class DemoState:
    """站点内存状态：账号、会话与被监控的数值。"""

    def __init__(self, username: str = "demo", password: str = "demo123") -> None:
        self.username = username
        self.password = password
        self.value = 100
        self.sessions: set[str] = set()
        self.login_count = 0
        self.lock = threading.Lock()

    def login(self, username: str, password: str) -> str | None:
        with self.lock:
            if (username, password) != (self.username, self.password):
                return None
            self.login_count += 1
            token = secrets.token_urlsafe(24)
            self.sessions.add(token)
            return token

    def logout(self, token: str | None) -> None:
        with self.lock:
            self.sessions.discard(token or "")

    def is_logged_in(self, token: str | None) -> bool:
        with self.lock:
            return token is not None and token in self.sessions

    def change(self, query: str) -> dict:
        """根据查询串修改变量值，返回 {"value": ...}。"""
        params = parse_qs(query)
        with self.lock:
            if "to" in params:
                self.value = int(params["to"][0])
            elif "by" in params:
                self.value += int(params["by"][0])
            else:
                self.value += 1
            return {"value": self.value}


def _session_token(handler: BaseHTTPRequestHandler) -> str | None:
    raw = handler.headers.get("Cookie", "")
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == SESSION_COOKIE:
            return value
    return None


def make_handler(state: DemoState):
    class DemoHandler(BaseHTTPRequestHandler):
        server_version = "DemoMonitor/1.0"

        def log_message(self, format, *args):  # noqa: A002 - stdlib 签名
            print("[demo-site] %s - %s" % (self.address_string(), format % args), flush=True)

        def _send_html(self, body: str, status: HTTPStatus = HTTPStatus.OK, headers=()):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, payload: dict, status: HTTPStatus = HTTPStatus.OK):
            data = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _render_login(self, status=HTTPStatus.OK, error: str = ""):
            error_html = f'<p style="color:red">{html.escape(error)}</p>' if error else ""
            self._send_html(LOGIN_PAGE.format(error=error_html), status)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/login":
                self._render_login()
            elif path == "/change":
                self._send_json(state.change(urlparse(self.path).query))
            elif path == "/":
                if state.is_logged_in(_session_token(self)):
                    self._send_html(DASHBOARD_PAGE.format(value=state.value))
                else:
                    self._send_html(
                        "", HTTPStatus.FOUND, [("Location", "/login")]
                    )
            else:
                self._send_html("Not Found", HTTPStatus.NOT_FOUND)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            path = urlparse(self.path).path
            if path == "/change":
                self._send_json(state.change(urlparse(self.path).query))
            elif path == "/login":
                form = parse_qs(self.rfile.read(length).decode("utf-8"))
                username = form.get("username", [""])[0]
                password = form.get("password", [""])[0]
                token = state.login(username, password)
                if token is None:
                    self._render_login(HTTPStatus.UNAUTHORIZED, "用户名或密码错误")
                else:
                    cookie = f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax"
                    self._send_html("", HTTPStatus.SEE_OTHER, [("Location", "/"), ("Set-Cookie", cookie)])
            elif path == "/logout":
                state.logout(_session_token(self))
                self._send_html("", HTTPStatus.SEE_OTHER, [("Location", "/login")])
            else:
                self._send_html("Not Found", HTTPStatus.NOT_FOUND)

    return DemoHandler


def create_server(host: str = HOST, port: int = 0, state: DemoState | None = None) -> ThreadingHTTPServer:
    """创建已绑定端口的演示站点服务器；port=0 表示随机可用端口。"""
    server = ThreadingHTTPServer((host, port), make_handler(state or DemoState()))
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="离线演示站点（登录 + 仪表盘 + /change）")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--username", default="demo")
    parser.add_argument("--password", default="demo123")
    args = parser.parse_args()

    server = create_server(args.host, args.port, DemoState(args.username, args.password))
    host, port = server.server_address[:2]
    print(f"演示站点已启动：http://{host}:{port}/  （账号 {args.username} / 密码 {args.password}）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
