"""LoL 本地只读数据面板 | Python 3，无需 pip 安装依赖。
运行: python lol_panel.py
可选指定与游戏匹配的 Data Dragon 版本: python lol_panel.py --patch 16.24.1
仅展示接口数据；装备价格为估算，不等于真实总经济或战斗力。
"""
import argparse
import json
import queue
import ssl
import threading
import time
import tkinter as tk
from tkinter import ttk
from urllib.request import Request, build_opener, HTTPSHandler, ProxyHandler, urlopen

LOCAL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
DD = "https://ddragon.leagueoflegends.com"
LOCAL_OPENER = build_opener(ProxyHandler({}),
                            HTTPSHandler(context=ssl._create_unverified_context()))
BG, CARD, TEXT, MUTED = "#101620", "#1b2532", "#e5ecf5", "#9aa8b9"
BLUE, RED = "#66b8ff", "#ff8189"


def read_json(url, local=False):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "LoL-Local-Panel/1.0"})
    opener = LOCAL_OPENER.open if local else urlopen
    with opener(req, timeout=2 if local else 8) as r:
        return json.load(r)


def inventory(items, catalogue):
    names, total, unknown = [], 0, 0
    for item in items or []:
        iid = str(item.get("itemID", 0))
        if iid == "0":
            continue
        count = max(1, int(item.get("count") or 1))
        ref = catalogue.get(iid, {})
        name = ref.get("name") or item.get("displayName") or iid
        names.append(name + (f" ×{count}" if count > 1 else ""))
        price = ref.get("gold", {}).get("total")
        if isinstance(price, (int, float)):
            total += price * count
        else:
            unknown += count
    return "、".join(names) or "—", int(total), unknown


def value_text(total, unknown):
    return f"{total:,}" if not unknown else f"{total:,}+?"


def main(patch=None):
    root = tk.Tk()
    root.title("峡谷数据 · 本地只读面板")
    root.geometry("1120x690")
    root.minsize(840, 540)
    root.configure(bg=BG)
    messages = queue.Queue()
    stop = threading.Event()
    catalogue = {}
    version = "正在加载"
    last_data = None

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Treeview", background=CARD, fieldbackground=CARD,
                    foreground=TEXT, rowheight=32, font=("Microsoft YaHei UI", 10),
                    borderwidth=0)
    style.configure("Treeview.Heading", background="#253244", foreground=TEXT,
                    font=("Microsoft YaHei UI", 10, "bold"), padding=6, relief="flat")
    style.map("Treeview", background=[("selected", "#34465c")])
    header = tk.Frame(root, bg=BG)
    header.pack(fill="x", padx=20, pady=(16, 6))
    tk.Label(header, text="峡谷数据", font=("Microsoft YaHei UI", 22, "bold"),
             bg=BG, fg=TEXT).pack(side="left")
    status = tk.Label(header, text="等待连接…", font=("Microsoft YaHei UI", 10), bg=BG, fg=MUTED)
    status.pack(side="right")

    cards = tk.Frame(root, bg=BG)
    cards.pack(fill="x", padx=20, pady=10)
    cards.columnconfigure((0, 1, 2), weight=1, uniform="a")

    def card(col, title, color):
        box = tk.Frame(cards, bg=CARD, padx=18, pady=13)
        box.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col != 2 else 0)
        tk.Label(box, text=title, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 10)).pack(anchor="w")
        val = tk.Label(box, text="—", bg=CARD, fg=color, font=("Microsoft YaHei UI", 23, "bold"))
        val.pack(anchor="w")
        return val

    blue = card(0, "蓝方 · 装备价值", BLUE)
    red = card(1, "红方 · 装备价值", RED)
    delta = card(2, "装备价值差 · 蓝减红", TEXT)

    columns = ("team", "champion", "level", "kda", "cs", "gold", "items")
    table = ttk.Treeview(root, columns=columns, show="headings", height=10)
    for key, title, width in zip(columns,
            ("队伍", "英雄", "等级", "K / D / A", "补刀", "装备估值", "当前装备"),
            (62, 108, 56, 100, 60, 90, 550)):
        table.heading(key, text=title)
        table.column(key, width=width, minwidth=width if key != "items" else 180,
                     anchor="w" if key in ("champion", "items") else "center",
                     stretch=key == "items")
    table.tag_configure("ORDER", foreground=BLUE)
    table.tag_configure("CHAOS", foreground=RED)
    wrapper = tk.Frame(root, bg=BG)
    wrapper.pack(fill="both", expand=True, padx=20, pady=(0, 6))
    # Treeview has root as parent; place it in wrapper using the geometry manager.
    table.pack(in_=wrapper, fill="both", expand=True)
    foot = tk.Label(root, bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 10),
                    anchor="w", justify="left")
    foot.pack(fill="x", padx=20, pady=(0, 13))

    def render(data):
        totals = {}
        players = data.get("allPlayers") or []
        table.delete(*table.get_children())
        for player in sorted(players, key=lambda p: (p.get("team") != "ORDER", p.get("team", ""))):
            team = player.get("team", "?")
            scores = player.get("scores") or {}
            items, val, missing = inventory(player.get("items"), catalogue)
            t, m = totals.get(team, (0, 0))
            totals[team] = (t + val, m + missing)
            gold = value_text(val, missing) if catalogue else "—"
            table.insert("", "end", values=(
                {"ORDER": "蓝方", "CHAOS": "红方"}.get(team, team),
                player.get("championName", "?"), player.get("level", "—"),
                f'{scores.get("kills", 0)} / {scores.get("deaths", 0)} / {scores.get("assists", 0)}',
                scores.get("creepScore", "—"), gold, items), tags=(team,))
        b, bu = totals.get("ORDER", (0, 0))
        r, ru = totals.get("CHAOS", (0, 0))
        valid_teams = set(totals) == {"ORDER", "CHAOS"}
        blue.config(text=value_text(b, bu) if catalogue and valid_teams else "—")
        red.config(text=value_text(r, ru) if catalogue and valid_teams else "—")
        delta.config(text=f"{b-r:+,}" if catalogue and valid_teams and not bu and not ru else "—",
                     fg=BLUE if b > r else RED if b < r else TEXT)
        seconds = int((data.get("gameData") or {}).get("gameTime", 0))
        status.config(text=f"● 已连接  ·  {seconds//60:02d}:{seconds%60:02d}", fg="#8ee4af")
        foot.config(text=f"装备价格来源：Data Dragon {version}  |  +? 表示未识别装备，差值暂不计算\n"
                         "请使用匹配游戏版本的价格。估值不含未花金币，也不是战斗力。"
                         "仅本地显示，每 2 秒刷新。")

    def poll():
        while not stop.is_set():
            try:
                messages.put(("game", read_json(LOCAL, local=True)))
            except Exception as exc:
                messages.put(("error", type(exc).__name__))
            stop.wait(2)

    def load_catalogue():
        try:
            v = patch or read_json(f"{DD}/api/versions.json")[0]
            result = read_json(f"{DD}/cdn/{v}/data/zh_CN/item.json")
            messages.put(("catalogue", (v, result["data"])))
        except Exception:
            messages.put(("catalogue", ("加载失败，装备不估值", {})))

    def update():
        nonlocal catalogue, version, last_data
        while True:
            try:
                event, payload = messages.get_nowait()
            except queue.Empty:
                break
            if event == "catalogue":
                version, catalogue = payload
                if last_data is not None:
                    render(last_data)
            elif event == "game":
                last_data = payload
                render(payload)
            else:
                last_data = None
                status.config(text="● 未连接 · 请进入对局", fg=MUTED)
                table.delete(*table.get_children())
                for label in (blue, red, delta):
                    label.config(text="—")
                foot.config(text=f"等待 127.0.0.1:2999  ·  价格：{version}")
        if not stop.is_set():
            root.after(200, update)

    def close():
        stop.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    threading.Thread(target=poll, daemon=True).start()
    threading.Thread(target=load_catalogue, daemon=True).start()
    update()
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--patch", help="与对局匹配的 Data Dragon 版本（如 16.24.1）")
    main(parser.parse_args().patch)
