"""Local Windows settings for the phone report watcher."""
import argparse
import json
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk
from time import time

from launcher.panel_watcher import MODES, read_settings

LABELS = ("仅本机", "可信局域网 · PIN 登录", "可信局域网 · 免 PIN")
STATES = {
    "disabled": "自动启动已关闭",
    "waiting": "后台已就绪，等待对局",
    "running": "战报正在运行",
    "reconnecting": "等待对局数据恢复",
    "replay": "复盘时段",
    "bind_error": "无法监听，请检查端口或 Wi-Fi 地址",
    "settings_error": "设置无效，请检查端口或免 PIN 启动参数",
    "updating": "正在应用设置",
}


def main(folder):
    stored = read_settings(folder)
    root = tk.Tk()
    root.title("手机战报设置")
    root.configure(bg="#101824")
    root.resizable(False, False)
    card = tk.Frame(root, bg="#192638", padx=22, pady=18)
    card.pack(fill="both", expand=True, padx=14, pady=14)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCheckbutton", background="#192638", foreground="#f2f5fa")
    style.map("TCheckbutton", background=[("active", "#233950")])

    def label(text="", **options):
        return tk.Label(card, text=text, bg="#192638", fg="#f2f5fa", anchor="w",
                        justify="left", **options)

    label("手机战报", font=("Segoe UI", 18, "bold")).pack(fill="x")
    status = label(font=("Segoe UI", 11))
    status.pack(fill="x", pady=(7, 3))
    address = tk.StringVar()
    ttk.Entry(card, textvariable=address, state="readonly", width=40).pack(fill="x")
    enabled = tk.BooleanVar(value=stored.get("enabled") is True)
    ttk.Checkbutton(card, text="对局开始时自动启动手机战报", variable=enabled).pack(
        anchor="w", pady=(18, 10))
    label("访问方式").pack(fill="x")
    mode = ttk.Combobox(card, values=LABELS, state="readonly")
    mode.pack(fill="x", pady=(3, 6))
    saved_mode = stored.get("mode")
    mode.current(MODES.index(saved_mode) if saved_mode in MODES else 0)
    warning = label(wraplength=320)
    warning.pack(fill="x", pady=(0, 8))
    label("端口").pack(fill="x")
    port = ttk.Entry(card, width=10)
    port.insert(0, str(stored.get("port", 8765)))
    port.pack(anchor="w", pady=(3, 10))
    feedback = label(wraplength=320)
    feedback.pack(fill="x", pady=(4, 0))

    def show_warning(_event=None):
        warnings = ("仅此电脑可以访问。", "每次启动的 PIN 在电脑窗口显示。",
                    "同一网络的任何设备均可读取战报和历史。请仅在可信局域网使用。")
        warning.configure(text=warnings[mode.current()])

    def save():
        raw_port = port.get()
        if not re.fullmatch(r"[0-9]{1,5}", raw_port) or not 1 <= int(raw_port) <= 65535:
            feedback.configure(text="请输入 1 至 65535 的端口。")
            return
        payload = dict(enabled=enabled.get(), mode=MODES[mode.current()], port=int(raw_port))
        try:
            temporary = folder / "settings.local.tmp"
            temporary.write_text(json.dumps(payload), encoding="utf-8")
            temporary.replace(folder / "settings.json")
        except OSError:
            feedback.configure(text="无法保存，请检查插件目录。")
        else:
            feedback.configure(text="已保存。更改正在应用。")

    def refresh():
        text, url = "未收到 Windows 后台状态", ""
        try:
            state = json.loads((folder / "status.json").read_bytes())
            if 0 <= time() - state["updated"] < 15:
                text = STATES.get(state["state"], text)
                url = state.get("url") or ""
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        status.configure(text=text)
        address.set(url)
        root.after(2000, refresh)

    ttk.Button(card, text="保存设置", command=save).pack(anchor="e")
    mode.bind("<<ComboboxSelected>>", show_warning)
    show_warning()
    refresh()
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin-dir", type=Path, required=True)
    main(parser.parse_args().plugin_dir)
