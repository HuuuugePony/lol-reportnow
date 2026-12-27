# 峡谷数据面板 1.0.0

Windows 上运行 `python lol_panel.py`。需要带 Tk 的 Python 3，无需 pip 依赖。面板每两秒读取本机对局数据，展示英雄、等级、K/D/A、补刀、当前装备和装备估值。

可用 `python lol_panel.py --patch 16.24.1` 指定与对局匹配的 Data Dragon 目录版本。默认加载最新目录，可能与对局版本不同。装备估值不等于真实总经济。

对局信息只在本地展示。程序只读官方 Live Client Data API，另从官方 Data Dragon 下载静态装备目录，不上传对局数据，不提供实时决策建议，不操作游戏。

[Riot API 文档](https://developer.riotgames.com/docs/lol#live-client-data-api) · [Riot 使用规则](https://developer.riotgames.com/policies/general)
