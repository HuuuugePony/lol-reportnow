"""Local Windows control panel for the phone report watcher."""
import argparse
import json
from pathlib import Path
import re
import sys
from time import monotonic, time
import tkinter as tk
from tkinter import ttk
import webbrowser

from app.panel_web import private_ipv4
from launcher.panel_watcher import MODES, read_settings

LABELS = ("仅本机", "可信局域网 · PIN 登录", "可信局域网 · 免 PIN")
STATES = {
    "disabled": "自动启动已关闭",
    "waiting": "后台已就绪，等待对局",
    "running": "战报正在运行",
    "reconnecting": "等待对局数据恢复",
    "replay": "复盘时段",
    "bind_error": "无法监听，请检查端口或 Wi-Fi 地址",
    "settings_error": "访问方式或端口无效，请检查设置",
    "updating": "正在应用设置",
}
README = "https://github.com/HuuuugePony/lol-reportnow#readme"


def read_status(folder):
    try:
        state = json.loads((folder / "status.json").read_bytes())
        if 0 <= time() - state["updated"] < 15 and state["state"] in STATES:
            return state
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def report_url(value):
    if not isinstance(value, str):
        return ""
    match = re.fullmatch(r"http://([0-9.]+):([0-9]{1,5})/", value)
    if match:
        host, port = match.groups()
        if 1 <= int(port) <= 65535 and (host == "127.0.0.1" or private_ipv4(host)):
            return value
    return ""


def main(folder, activation=None):
    stored = read_settings(folder)
    initial = read_status(folder)
    root = tk.Tk()
    root.title("手机战报设置")
    root.configure(bg="#10171d")
    root.resizable(False, False)
    root.option_add("*Font", ("Segoe UI", 10))

    bg, surface = "#10171d", "#172229"
    ink, muted, accent = "#e7eef0", "#a4b5bc", "#a1dbcd"
    outline, field, button = "#304049", "#111b21", "#22323a"
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=surface, foreground=ink, fieldbackground=field,
                    bordercolor=outline, lightcolor=outline, darkcolor=outline,
                    selectbackground="#2c514e", selectforeground=ink)
    style.configure("TButton", background=button, padding=(11, 5), borderwidth=1)
    style.configure("Primary.TButton", background=accent, foreground=bg,
                    bordercolor=accent, lightcolor=accent, darkcolor=accent)
    style.map("TButton", background=[("disabled", surface), ("active", "#2e444d")],
              foreground=[("disabled", "#81939b")])
    style.map("Primary.TButton", background=[("disabled", button), ("active", "#c1e9df")],
              foreground=[("disabled", "#81939b")],
              bordercolor=[("disabled", outline)], lightcolor=[("disabled", outline)],
              darkcolor=[("disabled", outline)])
    style.map("TCheckbutton", background=[("active", surface)])
    style.map("TCombobox", fieldbackground=[("readonly", field)],
              foreground=[("readonly", ink)])
    root.option_add("*TCombobox*Listbox.background", field)
    root.option_add("*TCombobox*Listbox.foreground", ink)

    def label(parent, text="", *, color=ink, size=10, bold=False, **options):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                        justify="left", font=("Segoe UI", size, "bold" if bold else "normal"),
                        **options)

    def section(name):
        frame = tk.Frame(root, bg=surface, padx=15, pady=11, highlightthickness=1,
                         highlightbackground=outline)
        frame.pack(fill="x", padx=16, pady=(0, 9))
        label(frame, name, color=muted, bold=True).pack(fill="x", pady=(0, 5))
        return frame

    header = tk.Frame(root, bg=bg)
    header.pack(fill="x", padx=17, pady=(15, 12))
    label(header, "手机战报", size=21, bold=True).pack(side="left")
    keycap = tk.Frame(header, bg=surface, padx=7, pady=2, highlightthickness=1,
                      highlightbackground=outline)
    keycap.pack(side="right", padx=(16, 0))
    shortcut = label(keycap, "大厅 F6", color=accent, bold=True)
    shortcut.pack()

    connection = section("战报访问")
    status = label(connection, size=12, bold=True)
    status.pack(fill="x")
    address = tk.StringVar()
    address_bar = tk.Frame(connection, bg=field, highlightthickness=1, highlightbackground=outline)
    address_bar.pack(fill="x", pady=(7, 8))
    tk.Entry(address_bar, textvariable=address, state="readonly", width=41, bd=0,
             highlightthickness=0, fg=accent, readonlybackground=field, bg=field,
             font=("Consolas", 11), selectbackground="#2c514e", selectforeground=ink).pack(
                 fill="x", padx=9, pady=7)
    actions = tk.Frame(connection, bg=surface)
    actions.pack(fill="x")
    current_url = ""

    def copy():
        root.clipboard_clear()
        root.clipboard_append(address.get())
        feedback.configure(text="地址已复制。")

    open_button = ttk.Button(actions, text="打开网页", style="Primary.TButton",
                             command=lambda: webbrowser.open(current_url))
    open_button.pack(side="left")
    copy_button = ttk.Button(actions, text="复制地址", command=copy)
    copy_button.pack(side="left", padx=(6, 0))

    config = section("自动启动与网络")
    enabled = tk.BooleanVar(value=stored.get("enabled") is True)
    ttk.Checkbutton(config, text="对局开始时自动启动战报", variable=enabled).pack(anchor="w")
    fields = tk.Frame(config, bg=surface)
    fields.pack(fill="x", pady=(6, 4))
    fields.columnconfigure(0, weight=1)
    label(fields, "访问方式").grid(row=0, column=0, sticky="w")
    label(fields, "端口（默认 8765）").grid(row=0, column=1, sticky="w", padx=(9, 0))
    mode = ttk.Combobox(fields, values=LABELS, state="readonly")
    mode.grid(row=1, column=0, sticky="ew")
    saved_mode = stored.get("mode", initial.get("default_mode"))
    mode.current(MODES.index(saved_mode) if saved_mode in MODES else 0)
    port = ttk.Entry(fields, width=12)
    port.insert(0, str(stored.get("port", initial.get("default_port", 8765))))
    port.grid(row=1, column=1, sticky="ew", padx=(9, 0))
    warning = label(config, color=muted, wraplength=355)
    warning.pack(fill="x")

    def show_warning(_event=None):
        message = (
            "仅此电脑可以访问。",
            "手机与电脑须在同一可信 Wi-Fi。PIN 在电脑窗口显示。",
            "同一网络的任何设备都可读取战报和历史。",
        )[mode.current()]
        if mode.current() == 2 and not read_status(folder).get("guest_allowed"):
            message += " 请先按详细说明显式授权免 PIN。"
        warning.configure(text=message)

    def save():
        raw_port = port.get()
        if not re.fullmatch(r"[0-9]{1,5}", raw_port) or not 1 <= int(raw_port) <= 65535:
            feedback.configure(text="请输入 1 至 65535 的端口。")
            return
        selected = MODES[mode.current()]
        if selected == "no_pin" and not read_status(folder).get("guest_allowed"):
            feedback.configure(text="请先按详细说明授权免 PIN 并启动后台。")
            return
        payload = dict(enabled=enabled.get(), mode=selected, port=int(raw_port))
        try:
            temporary = folder / "settings.local.tmp"
            temporary.write_text(json.dumps(payload), encoding="utf-8")
            temporary.replace(folder / "settings.json")
        except OSError:
            feedback.configure(text="无法保存，请检查插件目录。")
        else:
            feedback.configure(text="已保存，后台会自动读取设置。")

    footer = tk.Frame(config, bg=surface)
    footer.pack(fill="x", pady=(6, 0))
    feedback = label(footer, color=muted, wraplength=260)
    feedback.pack(side="left", fill="x", expand=True)
    ttk.Button(footer, style="Primary.TButton", text="保存设置", command=save).pack(side="right")

    help_card = section("使用说明")
    label(help_card, "开局后打开网页，手机须连接同一可信 Wi-Fi。\n"
          "2999 本机对局数据源  ·  8765 默认战报端口\n"
          "/api/report  ·  /api/trends  ·  /api/history", color=muted).pack(fill="x")
    links = tk.Frame(help_card, bg=surface)
    links.pack(fill="x", pady=(6, 0))
    ttk.Button(links, text="详细说明", command=lambda: webbrowser.open(
        "https://github.com/HuuuugePony/lol-reportnow/blob/main/docs/USAGE.md")).pack(side="left")
    ttk.Button(links, text="README", command=lambda: webbrowser.open(README)).pack(side="left", padx=6)

    def refresh():
        nonlocal current_url
        state = read_status(folder)
        current_url = report_url(state.get("url"))
        planned = report_url(state.get("planned_url"))
        caption = STATES.get(state.get("state"), "未收到后台状态，请检查 Windows 战报后台")
        url = current_url or planned
        if url:
            audience = "电脑" if url.startswith("http://127.0.0.1:") else "电脑 / 手机"
            caption += f"  ·  {audience}" if current_url else f"  ·  {audience}服务就绪后可访问"
        tone = "#edb7a0" if state.get("state") in {"bind_error", "settings_error"} else (
            accent if current_url else ink)
        status.configure(text=caption, fg=tone)
        address.set(url or "地址待后台确认")
        copy_button.state(["!disabled" if url else "disabled"])
        open_button.state(["!disabled" if current_url else "disabled"])
        shortcut_text = {"ready": "大厅 F6", "conflict": "F6 被占用", "error": "F6 启动失败"}
        shortcut.configure(text=shortcut_text.get(state.get("hotkey"), "F6 需要新版后台"),
                           fg=accent if state.get("hotkey") == "ready" else muted)
        show_warning()
        root.after(1000, refresh)

    def check_activation():
        nonlocal last_activation
        try:
            modified = activation.stat().st_mtime_ns
        except OSError:
            modified = None
        if modified is not None and modified != last_activation:
            root.deiconify()
            root.lift()
            root.focus_force()
        last_activation = modified
        root.after(100, check_activation)

    mode.bind("<<ComboboxSelected>>", show_warning)
    opened_at = monotonic()
    root.bind("<F6>", lambda _event: root.destroy() if monotonic() - opened_at > 0.7 else None)
    root.after_idle(root.focus_force)
    if activation is not None:
        last_activation = activation.stat().st_mtime_ns
        root.after(100, check_activation)
    refresh()
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin-dir", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform == "win32":
        from msvcrt import LK_NBLCK, locking

        activation = args.plugin_dir / "panel.local.activate"
        activation.touch()
        with (args.plugin_dir / "panel.local.lock").open("ab") as lock:
            try:
                locking(lock.fileno(), LK_NBLCK, 1)
            except OSError:
                pass
            else:
                main(args.plugin_dir, activation)
    else:
        main(args.plugin_dir)
