# lol-reportnow

英雄联盟实时战报与赛后复盘工具。用手机快速查看双方数据，支持电脑桌面观看。

## 功能

- 蓝红双方 K/D/A、等级、补刀、视野、装备估值与英雄排行。
- 实时趋势曲线及关键事件，SQLite 本地历史复盘。
- 手机友好的紧凑网页，支持可信局域网访问。
- Windows 可选 Pengu 配套插件与对局自动启停。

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

自动启动配置、免 PIN 模式、API 和历史数据说明见 [详细使用说明](docs/USAGE.md)。

## 数据来源与限制

仅使用 Riot 的 [官方 Live Client Data API](https://developer.riotgames.com/docs/lol#live-client-data-api) 和 Data Dragon 静态装备目录，不操作游戏，不上传对局数据。装备估值不是实际总经济，补刀等指标以接口公开值为准；保持服务在可信局域网内使用。历史和个人设置不会提交到 Git。

本项目是非官方个人工具，与 Riot Games 无隶属关系或官方背书。

## 项目目录

- 根目录保留战报入口 `lol_panel.py`、自动启动入口 `panel_watcher.py` 和 Windows 设置入口 `panel_settings.pyw`。
- `pengu/phone-report/` 存放插件源码，`docs/` 存放使用文档，`tests/` 存放模拟测试。

v1.5.2 的 Pengu 插件附件名为 `phone-report-v1.5.2.zip`。解压后按[详细使用说明](docs/USAGE.md#pengu-手机战报自动启动windows)安装，插件仍需配合本项目的 Python 脚本运行。

在项目根目录运行模拟测试 `python -m unittest -v`。
