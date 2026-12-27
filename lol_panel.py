"""Command-line entry point for lol-reportnow."""
import argparse
import re

from app.panel import VERSION, load_catalogue, main, poll_game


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
        from app.panel_web import bind_address, serve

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
