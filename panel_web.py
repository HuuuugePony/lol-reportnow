"""Read-only phone view served on loopback or a chosen private IPv4 address."""
from getpass import GetPassWarning, getpass
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
import json
from pathlib import Path
from secrets import token_urlsafe
import socket
import warnings
from threading import Event, Lock, Thread

from panel_data import Match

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
    def __init__(self, patch):
        self.patch = patch
        self.lock = Lock()
        self.match = Match()
        self.game = None
        self.catalogue = {}
        self.version = "正在加载"
        self.view = {"connected": False}

    def publish(self, message):
        kind, payload = message
        with self.lock:
            if kind == "catalogue":
                self.version, self.catalogue = payload
            else:
                self.game = payload
            self.view = ({"connected": False} if self.game is None else
                         self.match.snapshot(self.game, self.catalogue, self.version, self.patch))

    def json(self):
        with self.lock:
            view = self.view
        return json.dumps(view, ensure_ascii=False, allow_nan=False).encode()


def make_server(address, port, report, password=None):
    expected = ("Bearer " + password).encode() if password else None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, body, content_type="text/plain; charset=utf-8", nonce=None):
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
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            port = self.server.server_port
            allowed = {f"{address}:{port}"}
            if address == "127.0.0.1":
                allowed.add(f"localhost:{port}")
            if port == 80:
                allowed.update(host.split(":")[0] for host in tuple(allowed))
            if self.headers.get("Host", "").lower() not in allowed:
                self.reply(400, b"Invalid Host")
            elif self.path == "/":
                nonce = token_urlsafe(18)
                body = PAGE.replace("__NONCE__", nonce)
                self.reply(200, body.encode(), "text/html; charset=utf-8", nonce)
            elif self.path == "/api/report":
                supplied = self.headers.get("Authorization", "").encode()
                if expected is not None and not compare_digest(supplied, expected):
                    self.reply(401, b"Access password required")
                else:
                    self.reply(200, report.json(), "application/json; charset=utf-8")
            else:
                self.reply(404, b"Not found")

    return ThreadingHTTPServer((address, port), Handler)


def serve(address, port, patch, lan, poll_game, load_catalogue):
    password = None
    if lan:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            try:
                password = getpass("设置本次手机访问口令（至少 16 个字符）: ")
            except (GetPassWarning, EOFError) as error:
                raise ValueError("请从支持隐藏输入的终端运行局域网模式") from error
    if lan and (len(password) < 16 or not password.isascii() or
                not all(33 <= ord(char) <= 126 for char in password)):
        raise ValueError("请使用至少 16 个可打印 ASCII 字符作为独立访问口令，不含空格")
    report = Report(patch)
    stop = Event()
    with make_server(address, port, report, password) as server:
        print(f"战报地址  http://{address}:{server.server_port}/", flush=True)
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
