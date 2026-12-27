# 峡谷数据面板 1.2.3

Windows 上运行 `python lol_panel.py`。需要带 Tk 的 Python 3，无需 pip 依赖。面板每两秒读取本机对局数据，展示英雄、等级、K/D/A、补刀、当前装备和装备估值。

可用 `python lol_panel.py --patch 16.24.1` 指定与对局匹配的 Data Dragon 目录版本。默认尝试加载最新目录。客户端未报告版本时仍用该目录估算，并标明对局版本未核实。装备估值不等于真实总经济。

对局信息只在本地展示。程序只读官方 Live Client Data API，另从官方 Data Dragon 下载静态装备目录，不上传对局数据，不提供实时决策建议，不操作游戏。

[Riot API 文档](https://developer.riotgames.com/docs/lol#live-client-data-api) · [Riot 使用规则](https://developer.riotgames.com/policies/general)

## 1.1.0 桌面战报

- 蓝红双方汇总 K/D/A、补刀、平均等级和视野分。选手表显示位置、状态与复活时间、每分钟补刀、视野和装备数量。表格可横向和纵向滚动。
- 显示自己的可用金币、生命、资源、攻击、法强、护甲和魔抗，以及近期击杀、防御塔、小龙、先锋和大龙事件。
- 装备差曲线从打开面板后开始采样，口径为蓝方减红方。装备价格未知时以 +? 标出已知部分，并暂停差值。缺失字段显示为 —，非蓝红两队阵容不计算差值。
- 装备列表也支持数字 ID 或数字字符串。空列表表示当前没有装备，缺失或无法识别的装备数据按未知处理。对局数据暂时无法解析时会继续轮询，有效数据返回后恢复显示。
- 对局报告的版本与目录大版本或小版本不符时暂停估值，可用 `--patch` 指定匹配目录。客户端未报告版本且手动指定目录时，面板会标明目录由用户指定。估值只计算当前持有装备。
- 断线时清空当前展示并继续等待。识别到新局后清空上一局曲线。

## 手机战报和 JSON API

手机页面每两秒刷新。首屏集中展示游戏时间、蓝红双方汇总、装备价值差和十位英雄的等级、K/D/A、补刀及装备估值。点按折叠栏可查看装备差走势、个人属性、最近事件和选手装备详情。

1. 让手机与运行面板的电脑连接同一个可信 Wi-Fi。
2. 在电脑终端运行 `python lol_panel.py --lan`。按提示设置本次专用的 4 位 ASCII 数字 PIN，可使用前导 0，例如 0123。
3. 在手机浏览器打开终端显示的 HTTP 地址并输入 PIN。按 Ctrl+C 停止服务。

电脑有多块网卡时，可用 `python lol_panel.py --lan --bind 192.168.1.23` 指定电脑的 Wi-Fi IPv4 地址，示例地址需替换。只在电脑浏览器看时，运行 `python lol_panel.py --web` 并打开 `http://127.0.0.1:8765/`。可用 `--port` 改端口，`--patch` 同样适用。

若在可信私人局域网内想直接查看，可运行 `python lol_panel.py --lan --no-pin`。同一网络的任何设备都可读取页面和战报 API，请勿在公共 Wi-Fi 使用。单独使用 `--no-pin` 无效。

JSON 接口为 `GET /api/report`。设置 PIN 的局域网模式先向 `POST /api/session` 提交 4 位 PIN，正文类型为 `application/octet-stream`。再用返回的 `token` 构造 `Authorization: Bearer <token>` 请求头读取战报。30 秒内输错 5 次会暂停新登录 30 秒，已登录的页面仍可刷新。断线时返回 `{"connected": false}`，对局数据暂时无法解析时额外返回 `"unavailable": true`。接口只返回战报展示字段，不包含原始对局数据、玩家 Riot ID 或召唤师名。HTTP 仅用于可信局域网，PIN 和令牌通过 HTTP 明文传输，请使用本次专用的 PIN，勿将服务暴露到互联网。

模拟测试运行 `python -m unittest -v`。
