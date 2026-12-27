"""Read-only phone view served on loopback or a chosen private IPv4 address."""
from getpass import GetPassWarning, getpass
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
import json
from pathlib import Path
import re
from secrets import token_urlsafe
import socket
import warnings
from threading import Event, Lock, Thread
from time import monotonic

from app.panel_data import Match
from app.panel_history import HISTORY_PATH, Trends

PRIVATE_NETWORKS = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
PAGE = Path(__file__).with_name("panel_web.html").read_text(encoding="utf-8-sig")


def private_ipv4(address):
    try:
        return any(ip_address(address) in network for network in PRIVATE_NETWORKS)
    except ValueError:
        return False


def bind_address(lan, interface):
    if not lan:
        if interface:
            raise ValueError("--bind 需要和 --lan 一起使用")
        return "127.0.0.1"
    if interface is None:
        candidates = {entry[4][0] for entry in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM
        ) if private_ipv4(entry[4][0])}
        if len(candidates) != 1:
            raise ValueError("无法唯一确定局域网地址，请用 --bind 指定电脑 Wi-Fi 的 IPv4 地址")
        interface = candidates.pop()
    if not private_ipv4(interface):
        raise ValueError("--bind 只接受私有 IPv4 地址")
    return interface


class Report:
    def __init__(self, patch, history_path=None):
        self.patch = patch
        self.lock = Lock()
        self.match = Match()
        self.game = None
        self.catalogue = {}
        self.version = "正在加载"
        self.view = {"connected": False}
        self.trends = Trends(history_path) if history_path is not None else None
        if self.trends:
            self.trends.initialize()

    def publish(self, message):
        kind, payload = message
        with self.lock:
            if kind == "catalogue":
                self.version, self.catalogue = payload
            else:
                self.game = payload
            self.view = self.match.report(self.game, self.catalogue, self.version, self.patch)
            if kind == "game" and self.trends:
                self.trends.observe(self.game, self.view, self.match.history_events)

    def json(self):
        with self.lock:
            view = self.view
        return json.dumps(view, ensure_ascii=False, allow_nan=False).encode()

    def trend_json(self, path, match_id):
        with self.lock:
            if self.trends is None:
                return None
            view = self.trends.live() if path == "/api/trends" else self.trends.history(match_id)
            return None if view is None else json.dumps(view, ensure_ascii=False, allow_nan=False).encode()


def valid_pin(pin):
    return len(pin) == 4 and pin.isascii() and pin.isdecimal()


class ReportServer(ThreadingHTTPServer):
    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(address, port, report, pin=None):
    if pin is not None and not valid_pin(pin):
        raise ValueError("PIN 必须是 4 位 ASCII 数字")
    token = token_urlsafe(32) if pin is not None else None
    expected = ("Bearer " + token).encode() if token else None
    attempts = 0
    deadline = 0
    login_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, body, content_type="text/plain; charset=utf-8",
                  nonce=None, retry_after=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; connect-src 'self'; frame-ancestors 'none'; "
                             f"base-uri 'none'; form-action 'none'; script-src 'nonce-{nonce}'; "
                             f"style-src 'nonce-{nonce}'" if nonce else "default-src 'none'")
            if retry_after is not None:
                self.send_header("Retry-After", str(retry_after))
            self.end_headers()
            self.wfile.write(body)

        def valid_host(self):
            port = self.server.server_port
            allowed = {f"{address}:{port}"}
            if address == "127.0.0.1":
                allowed.add(f"localhost:{port}")
            if port == 80:
                allowed.update(host.split(":")[0] for host in tuple(allowed))
            return self.headers.get("Host", "").lower() in allowed

        def do_GET(self):
            replay = re.fullmatch(r"/api/history/([0-9a-f]{32})", self.path)
            if not self.valid_host():
                self.reply(400, b"Invalid Host")
            elif self.path == "/":
                nonce = token_urlsafe(18)
                body = PAGE.replace("__NONCE__", nonce)
                self.reply(200, body.encode(), "text/html; charset=utf-8", nonce)
            elif self.path in ("/api/report", "/api/trends", "/api/history") or replay:
                supplied = self.headers.get("Authorization", "").encode()
                if expected is not None and not compare_digest(supplied, expected):
                    self.reply(401, b"Session token required")
                else:
                    body = (report.json() if self.path == "/api/report"
                            else report.trend_json(self.path, replay[1] if replay else None))
                    if body is None:
                        self.reply(404, b"Not found")
                    else:
                        self.reply(200, body, "application/json; charset=utf-8")
            else:
                self.reply(404, b"Not found")

        def do_POST(self):
            nonlocal attempts, deadline
            if not self.valid_host():
                self.reply(400, b"Invalid Host")
                return
            if self.path != "/api/session" or pin is None:
                self.reply(404, b"Not found")
                return
            origin = self.headers.get("Origin")
            if origin is not None and origin != "http://" + self.headers["Host"]:
                self.reply(403, b"Invalid Origin")
                return
            if (self.headers.get("Content-Type") != "application/octet-stream"
                    or self.headers.get("Content-Length") != "4"
                    or self.headers.get("Transfer-Encoding")):
                self.reply(400, b"Expected four PIN digits")
                return
            self.connection.settimeout(3)
            supplied = self.rfile.read(4)
            retry_after = None
            with login_lock:
                now = monotonic()
                if now >= deadline:
                    attempts = 0
                authenticated = attempts < 5 and compare_digest(supplied, pin.encode("ascii"))
                if not authenticated:
                    if attempts < 5:
                        attempts += 1
                        if attempts in (1, 5):
                            deadline = now + 30
                    if attempts >= 5:
                        retry_after = max(1, int(deadline - now + 0.999))
            if authenticated:
                self.reply(200, json.dumps({"token": token}).encode(), "application/json")
            elif retry_after is not None:
                self.reply(429, b"PIN attempts temporarily limited", retry_after=retry_after)
            else:
                self.reply(401, b"Incorrect PIN")

    return ReportServer((address, port), Handler)


def serve(address, port, patch, lan, poll_game, load_catalogue, *, no_pin=False):
    pin = None
    if lan and not no_pin:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            try:
                pin = getpass("设置本次手机访问 PIN（4 位数字）: ")
            except (GetPassWarning, EOFError) as error:
                raise ValueError("请从支持隐藏输入的终端运行局域网模式") from error
    if pin is not None and not valid_pin(pin):
        raise ValueError("PIN 必须是 4 位 ASCII 数字，可使用前导 0")
    report = Report(patch, HISTORY_PATH)
    stop = Event()
    with make_server(address, port, report, pin) as server:
        print(f"战报地址  http://{address}:{server.server_port}/", flush=True)
        if lan and no_pin:
            print("免 PIN 模式：同网络任何设备均可读取战报和历史。请勿在公共 Wi-Fi 使用。", flush=True)
        if lan:
            print("仅在可信局域网使用。按 Ctrl+C 关闭。", flush=True)
        Thread(target=poll_game, args=(stop, report.publish), daemon=True).start()
        Thread(target=load_catalogue, args=(patch, report.publish), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
