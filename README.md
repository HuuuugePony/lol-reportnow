# lol-reportnow

简体中文 | [English](README.en.md)

英雄联盟实时战报与赛后复盘工具。用手机快速查看双方数据，支持电脑桌面观看。

## 功能

- 蓝红双方 K/D/A、等级、补刀、视野、装备估值与英雄排行。
- 实时趋势曲线及关键事件，SQLite 本地历史复盘。
- 手机友好的紧凑网页，支持可信局域网访问。
- Windows 可选 Pengu 配套插件与对局自动启停。运行新版后台后，在英雄联盟大厅按 F6 打开控制面板，在面板中按 F6 关闭。支持 Pengu 1.1.6。

## 快速开始

Windows，安装带 Tk 的 Python 3；无需额外 pip 依赖。

~~~powershell
git clone https://github.com/HuuuugePony/lol-reportnow.git
cd lol-reportnow
python lol_panel.py --lan
~~~

手机连接同一可信局域网，打开终端显示的地址并输入本次 PIN。

| 模式 | 命令 |
| --- | --- |
| 桌面 | `python lol_panel.py` |
| 本机网页 | `python lol_panel.py --web` |
| 手机网页 | `python lol_panel.py --lan` |

### 网页地址与 API

- 电脑：运行 `python lol_panel.py --web` 后打开 **http://127.0.0.1:8765/**。
- 手机：运行 `python lol_panel.py --lan`，与电脑连接同一局域网，打开终端显示的地址（例如 **http://192.168.1.23:8765/**）。`192.168.1.23` 是示例，使用 `ipconfig` 查看电脑实际 IPv4；多网卡时可用 `--bind <实际私有 IPv4>` 指定。
- 战报接口：`GET /api/report`、`GET /api/trends`、`GET /api/history`（默认端口 8765，PIN 模式需会话令牌）。
- 原始数据来源：游戏运行时电脑本机的 `GET https://127.0.0.1:2999/liveclientdata/allgamedata`；手机访问 8765 战报服务，而非游戏的 2999 端口。

控制面板可设置自动启动、访问方式与端口，并复制待对局地址或打开已启动的战报。F6 被占用时仍可用开始菜单快捷方式。自动启动配置、免 PIN 授权、API 和历史数据说明见 [详细使用说明](docs/USAGE.md)。

## 数据来源与限制

仅使用 Riot 的 [官方 Live Client Data API](https://developer.riotgames.com/docs/lol#live-client-data-api) 和 Data Dragon 静态装备目录，不操作游戏，不上传对局数据。装备估值不是实际总经济，补刀等指标以接口公开值为准；保持服务在可信局域网内使用。历史和个人设置不会提交到 Git。

本项目是非官方个人工具，与 Riot Games 无隶属关系或官方背书。

## 项目目录

- v1.5.6 的战报入口为 `lol_panel.py`。桌面和网页模块位于 `app/`，自动启动与 Windows 设置位于 `launcher/`。
- `pengu/phone-report/` 存放插件源码，`docs/` 存放使用文档，`tests/` 存放模拟测试。

Pengu 插件仍可使用 `phone-report-v1.5.2.zip`。后台和设置的启动命令见[详细使用说明](docs/USAGE.md#pengu-手机战报自动启动windows)。

在项目根目录运行模拟测试 `python -m unittest -v`。
