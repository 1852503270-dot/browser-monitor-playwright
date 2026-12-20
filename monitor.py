#!/usr/bin/env python3
"""监控入口：打开页面（自动登录并复用登录态），轮询选择器文本，变化时写 changes.jsonl。

快速演示（先启动 demo_site/server.py）：
    python monitor.py --once
    python monitor.py --interval 10
    python monitor.py --url https://example.com --selector h1 --config examples/no_login.json --once
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.browser_monitor.config import load_config  # noqa: E402
from src.browser_monitor.playwright_adapter import PlaywrightAdapter  # noqa: E402
from src.browser_monitor.runner import BrowserAdapter, Monitor  # noqa: E402
from src.browser_monitor.storage import ChangeLog, StateStore  # noqa: E402

logger = logging.getLogger("browser_monitor")


def setup_logging(log_file: str) -> None:
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for handler in (logging.StreamHandler(sys.stderr), logging.FileHandler(log_file, encoding="utf-8")):
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def build_monitor(config: dict, adapter: Monitor | None = None) -> Monitor:
    """根据配置组装 Monitor；adapter 可注入以便测试。"""
    browser: BrowserAdapter = adapter if adapter is not None else PlaywrightAdapter(config)
    return Monitor(
        browser,
        StateStore(config["state_file"]),
        ChangeLog(config["changes_file"]),
        url=config["url"],
        selector=config["selector"],
        retries=config["retries"],
        retry_delay=config["retry_delay"],
        timeout_ms=config["timeout_ms"],
        screenshots_dir=config["screenshots_dir"],
        logger=logger,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="登录态复用 + 定时监控 + 变化告警 + 失败截图")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config.example.json"), help="JSON 配置文件路径")
    parser.add_argument("--url", help="覆盖配置中的监控 URL")
    parser.add_argument("--selector", help="覆盖配置中要监控的 CSS 选择器")
    parser.add_argument("--once", action="store_true", help="只检查一次后退出")
    parser.add_argument("--interval", type=float, help="覆盖轮询间隔（秒）")
    parser.add_argument("--retries", type=int, help="覆盖每轮失败后的重试次数")
    parser.add_argument("--show-browser", action="store_true", help="显示浏览器窗口（默认无头）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = load_config(args.config, {"url": args.url, "selector": args.selector, "interval": args.interval, "retries": args.retries})
    if args.show_browser:
        config["browser"]["headless"] = False
    setup_logging(config["log_file"])

    try:
        monitor = build_monitor(config)
    except Exception as exc:  # 最常见的原因是未安装 Chromium
        logger.error("无法启动浏览器：%s", PlaywrightAdapter.launch_hint(exc))
        return 2

    logger.info("开始监控 %s（选择器 %s）", config["url"], config["selector"])
    try:
        if args.once:
            return 0 if monitor.run_once() is not None else 1
        monitor.run_forever(config["interval"])
        return 0
    except KeyboardInterrupt:
        logger.info("收到中断，监控结束")
        return 0
    finally:
        monitor.adapter.close()


if __name__ == "__main__":
    sys.exit(main())
