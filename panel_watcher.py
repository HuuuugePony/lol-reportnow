"""Run the phone report while the Pengu setting is enabled and a match is active."""
import argparse
import json
from pathlib import Path
import re
from secrets import randbelow
from threading import Thread
from time import monotonic, sleep, time
import tkinter as tk

from lol_panel import LOCAL, VERSION, load_catalogue, read_json
from panel_data import number
from panel_history import HISTORY_PATH, RECONNECT_SECONDS, Trends
from panel_web import Report, bind_address, make_server

REPLAY_SECONDS = 300
POLL_SECONDS = 2


def game_snapshot():
    try:
        data = read_json(LOCAL, local=True)
        seconds = number(data["gameData"]["gameTime"])
        if seconds is not None and seconds >= 0 and isinstance(data["allPlayers"], list):
            events = (data.get("events") or {}).get("Events") or []
            ended = any(event.get("EventName") == "GameEnd" for event in events)
            return data, ended
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None, False


def enabled(folder):
    try:
        with (folder / "settings.json").open("rb") as file:
            state = json.loads(file.read(1024))
        return isinstance(state, dict) and state.get("enabled") is True
    except (OSError, ValueError):
        return False


class Watcher:
    def __init__(self, args, address, pin_window=None):
        self.args = args
        self.address = address
        self.pin_window = pin_window
        self.server = None
        self.report = None
        self.last_active = self.replay_until = None
        self.url = None

    def start(self):
        pin = f"{randbelow(10000):04d}" if self.pin_window else None
        report = Report(self.args.patch)
        server = make_server(self.address, self.args.port, report, pin)
        report.trends = Trends(HISTORY_PATH)
        report.trends.initialize()
        self.server = server
        self.worker = Thread(target=server.serve_forever, daemon=True)
        self.report = report
        self.worker.start()
        Thread(target=load_catalogue, args=(self.args.patch, report.publish), daemon=True).start()
        self.url = f"http://{self.address}:{server.server_port}/"
        if self.pin_window:
            self.pin_label.configure(text=f"本次手机访问 PIN：{pin}")
            self.pin_window.deiconify()
            self.pin_window.lift()

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.worker.join()
            self.server = self.report = self.url = None
        if self.pin_window:
            self.pin_window.withdraw()
            self.pin_label.configure(text="")

    def tick(self, folder, now, observe):
        if not enabled(folder):
            self.stop()
            self.last_active = self.replay_until = None
            return "disabled"

        data, ended = observe()
        if not enabled(folder):
            self.stop()
            self.last_active = self.replay_until = None
            return "disabled"
        active = data is not None and not ended
        if active:
            self.last_active, self.replay_until = now, None
            if self.server is None:
                try:
                    self.start()
                except OSError:
                    return "bind_error"
        elif self.server is not None:
            if self.replay_until is None:
                if ended:
                    self.replay_until = now + REPLAY_SECONDS
                elif now - self.last_active >= RECONNECT_SECONDS:
                    self.replay_until = self.last_active + REPLAY_SECONDS
            if self.replay_until is not None and now >= self.replay_until:
                self.stop()

        if self.server is None:
            return "waiting"
        self.report.publish(("game", data))
        if self.replay_until is not None:
            return "replay"
        return "running" if active else "reconnecting"


def run(args, address, *, observe=game_snapshot, pause=sleep, clock=monotonic):
    folder = args.plugin_dir
    status_path = folder / "status.json"
    temporary = folder / "status.local.tmp"
    pin_window = None
    if args.lan and not args.no_pin:
        pin_window = tk.Tk()
        pin_window.title("峡谷数据 · 手机战报")
        pin_window.withdraw()
        pin_window.protocol("WM_DELETE_WINDOW", pin_window.iconify)
    watcher = Watcher(args, address, pin_window)
    if pin_window:
        watcher.pin_label = tk.Label(pin_window, padx=24, pady=18, font=("Segoe UI", 17))
        watcher.pin_label.pack()
    if args.lan and args.no_pin:
        print("免 PIN 模式：同一网络的任何设备均可读取战报和历史。请仅在可信局域网使用。", flush=True)
    try:
        while True:
            state = watcher.tick(folder, clock(), observe)
            payload = dict(state=state, url=watcher.url, lan=args.lan,
                           no_pin=args.no_pin, updated=time())
            try:
                temporary.write_text(json.dumps(payload), encoding="utf-8")
                temporary.replace(status_path)
            except OSError:
                # Pengu may be reading it, or the plugin folder has been removed.
                pass
            if pin_window:
                # Keep the local PIN window responsive between network polls.
                until = clock() + POLL_SECONDS
                while clock() < until:
                    pin_window.update()
                    pause(0.1)
            else:
                pause(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        watcher.stop()
        try:
            status_path.unlink(missing_ok=True)
        except OSError:
            pass
        if pin_window:
            pin_window.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--plugin-dir", type=Path, required=True, help="已安装的 phone-report 插件目录")
    parser.add_argument("--lan", action="store_true", help="通过可信局域网访问")
    parser.add_argument("--no-pin", action="store_true", help="配合 --lan 显式免登录")
    parser.add_argument("--bind", help="电脑 Wi-Fi 网卡的私有 IPv4 地址")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--patch")
    args = parser.parse_args()
    if args.no_pin and not args.lan:
        parser.error("--no-pin 只能与 --lan 一起使用")
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须在 1 至 65535 之间")
    if args.patch and not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", args.patch):
        parser.error("--patch 格式应为 16.24.1")
    args.plugin_dir = args.plugin_dir.resolve()
    if not (args.plugin_dir / "index.js").is_file():
        parser.error("--plugin-dir 必须指向已安装的 phone-report 插件目录")
    try:
        address = bind_address(args.lan, args.bind)
        from msvcrt import LK_NBLCK, locking

        with (args.plugin_dir / "watcher.lock").open("ab") as lock:
            try:
                locking(lock.fileno(), LK_NBLCK, 1)
            except OSError:
                parser.error("此插件目录已有战报后台运行")
            run(args, address)
    except (OSError, ValueError, tk.TclError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
