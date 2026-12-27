"""LoL 本地只读数据面板 | Python 3，无需 pip 安装依赖。
运行: python lol_panel.py
可选指定与游戏匹配的 Data Dragon 版本: python lol_panel.py --patch 16.24.1
仅展示接口数据；装备价格为估算，不等于真实总经济或战斗力。
"""
import argparse
import json
import queue
import re
import ssl
import threading
import tkinter as tk
from tkinter import ttk

from panel_data import Match, TEAMS, fmt, team_stat_text, timestamp, value_text
from urllib.request import (HTTPRedirectHandler, HTTPSHandler, ProxyHandler,
                            Request, build_opener, urlopen)

VERSION = "1.3.2"
LOCAL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
DD = "https://ddragon.leagueoflegends.com"
BG, CARD, TEXT, MUTED = "#101620", "#1b2532", "#e5ecf5", "#9aa8b9"
BLUE, RED = "#66b8ff", "#ff8189"


class NoLocalRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


LOCAL_OPENER = build_opener(ProxyHandler({}), NoLocalRedirect(),
                            HTTPSHandler(context=ssl._create_unverified_context()))


def read_json(url, local=False):
    req = Request(url, headers={"Accept": "application/json", "User-Agent": f"LoL-Local-Panel/{VERSION}"})
    opener = LOCAL_OPENER.open if local else urlopen
    with opener(req, timeout=2 if local else 8) as r:
        return json.load(r)


def poll_game(stop, publish):
    while not stop.is_set():
        try:
            data = read_json(LOCAL, local=True)
        except (OSError, ValueError):
            data = None
        publish(("game", data))
        stop.wait(2)


def load_catalogue(patch, publish):
    try:
        version = patch or read_json(f"{DD}/api/versions.json")[0]
        catalogue = read_json(f"{DD}/cdn/{version}/data/zh_CN/item.json")["data"]
        if not isinstance(version, str) or not isinstance(catalogue, dict) or not catalogue:
            raise ValueError("invalid catalogue")
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        version, catalogue = "加载失败", {}
    publish(("catalogue", (version, catalogue)))


def draw_chart(canvas, history):
    canvas.delete("all")
    width, height = max(canvas.winfo_width(), 100), max(canvas.winfo_height(), 100)
    valid = [value for _, value in history if value is not None]
    if not valid:
        canvas.create_text(width / 2, height / 2, text="暂无可比较的装备估值", fill=MUTED)
        return
    scale = max(1, max(map(abs, valid)))
    start, end = history[0][0], history[-1][0]
    middle = height / 2
    canvas.create_line(75, middle, width - 12, middle, fill=MUTED, dash=(3, 4))
    for y, value in ((12, scale), (middle, 0), (height - 22, -scale)):
        canvas.create_text(68, y, text=fmt(value), fill=MUTED, anchor="e")
    canvas.create_text(75, height - 5, text=timestamp(start), fill=MUTED, anchor="sw")
    if end != start and width > 160:
        canvas.create_text(width - 12, height - 5, text=timestamp(end), fill=MUTED, anchor="se")
    previous = None
    for seconds, value in history:
        if value is None:
            previous = None
            continue
        x = 75 + (width - 87) * (seconds - start) / max(1, end - start)
        y = middle - value * (middle - 22) / scale
        color = BLUE if value >= 0 else RED
        if previous:
            canvas.create_line(*previous, x, y, fill=color, width=2)
        else:
            canvas.create_oval(x-2, y-2, x+2, y+2, fill=color, outline="")
        previous = (x, y)


def main(patch=None):
    root = tk.Tk()
    root.title(f"峡谷数据 · {VERSION}")
    root.geometry("1120x690")
    root.minsize(740, 570)
    root.configure(bg=BG)
    messages = queue.Queue()
    stop = threading.Event()
    catalogue = {}
    version = "正在加载"
    last_data = None
    match = Match()
    history = []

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
        detail = tk.Label(box, bg=CARD, fg=TEXT, justify="left", anchor="w")
        detail.pack(fill="x")
        return val, detail

    blue, blue_stats = card(0, "蓝方 · 装备价值", BLUE)
    red, red_stats = card(1, "红方 · 装备价值", RED)
    delta, _ = card(2, "装备价值差 · 蓝减红", TEXT)
    own = tk.Label(root, bg=BG, fg=TEXT, anchor="w", justify="left")
    own.pack(fill="x", padx=20, pady=(0, 8))

    style.configure("TNotebook", background=BG, borderwidth=0)
    style.configure("TNotebook.Tab", background=CARD, foreground=TEXT, padding=(12, 5))
    style.map("TNotebook.Tab", background=[("selected", "#34465c")])
    tabs = ttk.Notebook(root)
    tabs.pack(fill="both", expand=True, padx=20)
    wrapper, trends, feed = [tk.Frame(tabs, bg=CARD) for _ in range(3)]
    for frame, label in zip((wrapper, trends, feed), ("选手数据", "装备价值差", "最近事件")):
        tabs.add(frame, text=label)
    columns = ("team", "champion", "position", "level", "kda", "cs", "rate",
               "vision", "state", "count", "gold", "items")
    table = ttk.Treeview(wrapper, columns=columns, show="headings", height=10)
    for key, title, width in zip(columns,
            ("队伍", "英雄", "位置", "等级", "K / D / A", "补刀", "刀/分",
             "视野", "状态", "装备数", "装备估值", "当前装备"),
            (55, 90, 75, 45, 95, 50, 55, 50, 85, 65, 85, 330)):
        table.heading(key, text=title)
        table.column(key, width=width, minwidth=width, anchor="center", stretch=key == "items")
    for axis, side, fill in (("y", "right", "y"), ("x", "bottom", "x")):
        bar = ttk.Scrollbar(wrapper, orient="vertical" if axis == "y" else "horizontal",
                            command=getattr(table, axis + "view"))
        table.configure(**{axis + "scrollcommand": bar.set})
        bar.pack(side=side, fill=fill)
    table.pack(fill="both", expand=True)
    table.tag_configure("ORDER", foreground=BLUE)
    table.tag_configure("CHAOS", foreground=RED)
    chart = tk.Canvas(trends, bg=CARD, highlightthickness=0)
    chart.pack(fill="both", expand=True)
    chart.bind("<Configure>", lambda _: draw_chart(chart, history))
    timeline = tk.Listbox(feed, bg=CARD, fg=TEXT, borderwidth=0,
                          highlightthickness=0, font=("Microsoft YaHei UI", 11))
    scrollbar = ttk.Scrollbar(feed, orient="vertical", command=timeline.yview)
    timeline.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    timeline.pack(fill="both", expand=True, padx=10, pady=6)
    foot = tk.Label(root, bg=BG, fg=MUTED, anchor="w", justify="left")
    foot.pack(fill="x", padx=20, pady=(6, 10))
    foot.bind("<Configure>", lambda event: foot.configure(wraplength=event.width))

    def render(data):
        nonlocal history
        table.delete(*table.get_children())
        timeline.delete(0, "end")
        view = match.report(data, catalogue, version, patch)
        if not view["connected"]:
            status.config(text="● 对局数据暂时不可用 · 正在重试" if view.get("unavailable") else
                          "● 未连接 · 等待对局", fg=MUTED)
            for label in (blue, red, delta, blue_stats, red_stats, own):
                label.config(text="—")
            history = []
            draw_chart(chart, history)
            foot.config(text=f"等待 127.0.0.1:2999 · 装备目录 {version}")
            return
        for team, value, details in (("ORDER", blue, blue_stats), ("CHAOS", red, red_stats)):
            summary = view["teams"].get(team, {})
            value.config(text=value_text(summary.get("item_value")))
            kda = "/".join(team_stat_text(summary, key) for key in ("kills", "deaths", "assists"))
            cs = team_stat_text(summary, "creepScore")
            level = team_stat_text(summary, "level")
            vision = team_stat_text(summary, "wardScore")
            complete, members = summary.get("item_coverage", (0, 0))
            coverage = f"估值完整 {complete}/{members} 成员\n" if members else ""
            details.config(text=coverage + f"K/D/A {kda}   补刀 {cs}\n"
                                f"平均等级 {level}   视野 {vision}")
        difference = view["delta"]
        delta.config(text="—" if difference is None else f"{difference:+,}")
        for row in view["players"]:
            team = row["team"]
            table.insert("", "end", values=(
                TEAMS.get(team, team), row["champion"], row["position"], fmt(row["level"]),
                " / ".join(fmt(row[key]) for key in ("kills", "deaths", "assists")),
                fmt(row["creepScore"]), fmt(row["cs_per_min"]), fmt(row["wardScore"]),
                row["status"], fmt(row["item_count"]), value_text(row["item_value"]),
                row["items"]), tags=(team,))
        active = view["active"]
        own.config(text=f"可用金币 {fmt(active['currentGold'])}   "
                        f"生命 {fmt(active['currentHealth'])}/{fmt(active['maxHealth'])}   "
                        f"{active['resourceType']} {fmt(active['resourceValue'])}/{fmt(active['resourceMax'])}\n"
                        f"攻击 {fmt(active['attackDamage'])}   法强 {fmt(active['abilityPower'])}   "
                        f"护甲 {fmt(active['armor'])}   魔抗 {fmt(active['magicResist'])}")
        for seconds, label, detail in view["events"]:
            timeline.insert("end", f"{timestamp(seconds)}   {label}   {detail}")
        if not view["events"]:
            timeline.insert("end", "暂无可显示事件")
        history = view["history"]
        draw_chart(chart, history)
        status.config(text=f"● 已连接  ·  {timestamp(view['seconds'])}", fg="#8ee4af")
        foot.config(text=view["price_note"] + " · +? 表示数据不完整\n"
                         "装备估值仅计当前持有装备，与真实总经济有别。")

    def update():
        nonlocal catalogue, version, last_data
        while True:
            try:
                event, payload = messages.get_nowait()
            except queue.Empty:
                break
            if event == "catalogue":
                version, catalogue = payload
            else:
                last_data = payload
            render(last_data)
        if not stop.is_set():
            root.after(200, update)

    def close():
        stop.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    threading.Thread(target=poll_game, args=(stop, messages.put), daemon=True).start()
    threading.Thread(target=load_catalogue, args=(patch, messages.put), daemon=True).start()
    render(None)
    update()
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--patch", help="与对局匹配的 Data Dragon 版本（如 16.24.1）")
    parser.add_argument("--web", action="store_true", help="启动浏览器战报")
    parser.add_argument("--lan", action="store_true", help="允许可信局域网访问，需要设置四位 PIN")
    parser.add_argument("--no-pin", action="store_true", help="可信私人局域网免登录，须配合 --lan")
    parser.add_argument("--bind", help="选择局域网网卡的私有 IPv4 地址")
    parser.add_argument("--port", type=int, default=8765, help="网页端口（默认 8765）")
    args = parser.parse_args()
    if args.patch and not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", args.patch):
        parser.error("--patch 格式应为 16.24.1")
    if args.no_pin and not args.lan:
        parser.error("--no-pin 只能与 --lan 一起使用")
    if args.lan or args.web or args.bind:
        from panel_web import bind_address, serve

        if not 1 <= args.port <= 65535:
            parser.error("--port 必须在 1 至 65535 之间")
        try:
            address = bind_address(args.lan, args.bind)
            serve(address, args.port, args.patch, args.lan, poll_game, load_catalogue,
                  no_pin=args.no_pin)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    else:
        main(args.patch)
