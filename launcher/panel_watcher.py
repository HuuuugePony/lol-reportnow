"""Run the phone report while the Pengu setting is enabled and a match is active."""
import argparse
import json
from pathlib import Path
import re
from secrets import randbelow
from threading import Event, Thread
from time import monotonic, sleep, time
import tkinter as tk

from app.panel import LOCAL, VERSION, load_catalogue, read_json
from app.panel_data import number
from app.panel_history import HISTORY_PATH, RECONNECT_SECONDS, Trends
from app.panel_web import Report, bind_address, make_server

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


MODES = ("local", "pin", "no_pin")


def read_settings(folder):
    try:
        with (folder / "settings.json").open("rb") as file:
            state = json.loads(file.read(1025))
            if file.tell() > 1024:
                raise ValueError("settings too large")
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def settings(args):
    state = read_settings(args.plugin_dir)
    mode = state.get("mode", "no_pin" if args.no_pin else "pin" if args.lan else "local")
    port = state.get("port", args.port)
    if mode not in MODES or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("检查访问方式与端口")
    if mode == "no_pin" and not args.no_pin:
        raise ValueError("免 PIN 需要明确使用 --lan --no-pin")
    return state.get("enabled") is True, mode, port


class Watcher:
    def __init__(self, args):
        self.args = args
        self.pin_window = None
        self.mode = "local"
        self.port = args.port
        self.server = None
        self.report = None
        self.last_active = self.replay_until = None
        self.url = None

    def start(self):
        pin = f"{randbelow(10000):04d}" if self.mode == "pin" else None
        if pin is not None and self.pin_window is None:
            self.pin_window = tk.Tk()
            self.pin_window.title("峡谷数据 · 手机战报")
            self.pin_window.withdraw()
            self.pin_window.protocol("WM_DELETE_WINDOW", self.pin_window.iconify)
            self.pin_label = tk.Label(self.pin_window, padx=24, pady=18, font=("Segoe UI", 17))
            self.pin_label.pack()
        report = Report(self.args.patch)
        address = bind_address(self.mode != "local", self.args.bind if self.mode != "local" else None)
        server = make_server(address, self.port, report, pin)
        report.trends = Trends(HISTORY_PATH)
        report.trends.initialize()
        self.server = server
        self.worker = Thread(target=server.serve_forever, daemon=True)
        self.report = report
        self.worker.start()
        Thread(target=load_catalogue, args=(self.args.patch, report.publish), daemon=True).start()
        self.url = f"http://{address}:{server.server_port}/"
        if pin is not None:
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

    def tick(self, now, observe):
        try:
            enabled, mode, port = settings(self.args)
        except ValueError:
            self.stop()
            self.last_active = self.replay_until = None
            return "settings_error"
        if not enabled or (mode, port) != (self.mode, self.port):
            self.stop()
            self.last_active = self.replay_until = None
        self.mode, self.port = mode, port
        if not enabled:
            return "disabled"

        data, ended = observe()
        try:
            current = settings(self.args)
        except ValueError:
            current = None
        if current != (enabled, mode, port):
            self.stop()
            self.last_active = self.replay_until = None
            return "updating"
        active = data is not None and not ended
        if active:
            self.last_active, self.replay_until = now, None
            if self.server is None:
                try:
                    self.start()
                except (OSError, ValueError, tk.TclError):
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


def run(args, *, observe=game_snapshot, pause=sleep, clock=monotonic, shortcut_enabled=False):
    folder = args.plugin_dir
    status_path = folder / "status.json"
    temporary = folder / "status.local.tmp"
    watcher = Watcher(args)
    hotkey = "ready"
    stop_hotkey = Event()
    shortcut = None

    def publish(value):
        nonlocal hotkey
        hotkey = value

    if shortcut_enabled:
        from launcher.panel_hotkey import watch

        shortcut = Thread(target=watch, args=(folder, stop_hotkey, publish), daemon=True)
        shortcut.start()
    if args.lan and args.no_pin:
        print("免 PIN 模式：同一网络的任何设备均可读取战报和历史。请仅在可信局域网使用。", flush=True)
    try:
        while True:
            if not (folder / "index.js").is_file():
                break
            state = watcher.tick(clock(), observe)
            planned_url = None
            try:
                _, mode, port = settings(args)
                address = bind_address(mode != "local", args.bind if mode != "local" else None)
                planned_url = f"http://{address}:{port}/"
            except (OSError, ValueError):
                pass
            payload = dict(state=state, url=watcher.url, lan=watcher.mode != "local",
                           no_pin=watcher.mode == "no_pin", updated=time(),
                           planned_url=planned_url, default_mode="no_pin" if args.no_pin else
                           "pin" if args.lan else "local", default_port=args.port,
                           guest_allowed=args.lan and args.no_pin, hotkey=hotkey)
            try:
                temporary.write_text(json.dumps(payload), encoding="utf-8")
                temporary.replace(status_path)
            except OSError:
                # Pengu may be reading it, or the plugin folder has been removed.
                pass
            if watcher.pin_window:
                # Keep the local PIN window responsive between network polls.
                until = clock() + POLL_SECONDS
                while clock() < until:
                    watcher.pin_window.update()
                    pause(0.1)
            else:
                pause(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    finally:
        stop_hotkey.set()
        if shortcut is not None:
            shortcut.join()
        watcher.stop()
        try:
            status_path.unlink(missing_ok=True)
        except OSError:
            pass
        if watcher.pin_window:
            watcher.pin_window.destroy()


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
    if args.bind and not args.lan:
        parser.error("--bind 需要和 --lan 一起使用")
    if args.patch and not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", args.patch):
        parser.error("--patch 格式应为 16.24.1")
    args.plugin_dir = args.plugin_dir.resolve()
    if not (args.plugin_dir / "index.js").is_file():
        parser.error("--plugin-dir 必须指向已安装的 phone-report 插件目录")
    try:
        if args.bind:
            bind_address(True, args.bind)
        from msvcrt import LK_NBLCK, locking

        with (args.plugin_dir / "watcher.lock").open("ab") as lock:
            try:
                locking(lock.fileno(), LK_NBLCK, 1)
            except OSError:
                parser.error("此插件目录已有战报后台运行")
            run(args, shortcut_enabled=True)
    except (OSError, ValueError, tk.TclError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
