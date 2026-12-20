"""监控循环：轮询选择器文本，检测变化并告警，失败时重试、截图并记录日志。

Monitor 只依赖一个很小的 adapter 接口（open / read_text / screenshot / reset / close），
因此测试可以用 fake adapter 覆盖重试、截图等分支，无需真实浏览器。
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Protocol

from .diff import detect_change


class BrowserAdapter(Protocol):
    def open(self, url: str) -> None: ...

    def read_text(self, selector: str, timeout_ms: int) -> str: ...

    def screenshot(self, path: str) -> None: ...

    def reset(self) -> None: ...

    def close(self) -> None: ...


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timestamp_slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")[:-3] + "Z"


class Monitor:
    """针对单个 URL + 选择器的监控器。"""

    def __init__(
        self,
        adapter: BrowserAdapter,
        state_store: Any,
        change_log: Any,
        *,
        url: str,
        selector: str,
        retries: int = 3,
        retry_delay: float = 2.0,
        timeout_ms: int = 10000,
        screenshots_dir: str = "artifacts/screenshots",
        logger: logging.Logger | None = None,
    ) -> None:
        self.adapter = adapter
        self.state_store = state_store
        self.change_log = change_log
        self.url = url
        self.selector = selector
        self.retries = max(1, int(retries))
        self.retry_delay = retry_delay
        self.timeout_ms = timeout_ms
        self.screenshots_dir = screenshots_dir
        self.logger = logger or logging.getLogger("browser_monitor")
        self.failures: list[dict[str, Any]] = []

    # 对外：执行一轮检查，返回本轮读到的值；失败返回 None。
    def check(self) -> str | None:
        value = self._read_with_retries()
        if value is None:
            return None
        self._record_value(value)
        return value

    def run_once(self) -> str | None:
        try:
            return self.check()
        finally:
            self.adapter.close()

    def run_forever(self, interval: float, stop_event: threading.Event | None = None) -> None:
        """按 interval 秒轮询，直到 stop_event 被置位（为 None 时一直运行）。"""
        while stop_event is None or not stop_event.is_set():
            self.check()
            if stop_event is None:
                time.sleep(interval)
            else:
                stop_event.wait(interval)

    def _read_once(self) -> str:
        self.adapter.open(self.url)
        return self.adapter.read_text(self.selector, self.timeout_ms)

    def _read_with_retries(self) -> str | None:
        last_error: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                return self._read_once()
            except Exception as exc:  # 浏览器/页面/网络的各类异常都按失败处理
                last_error = exc
                self.logger.warning("第 %d/%d 次读取失败：%s: %s", attempt, self.retries, type(exc).__name__, exc)
                if attempt < self.retries:
                    # 重建页面上下文，避免坏掉的页面拖累后续重试；
                    # 最后一次失败保留现场，用于失败截图
                    self.adapter.reset()
                    time.sleep(self.retry_delay)
        self._record_failure(last_error)
        return None

    def _record_value(self, value: str) -> None:
        state = self.state_store.load() or {}
        same_target = state.get("url") == self.url and state.get("selector") == self.selector
        previous = state.get("last_value") if same_target else None
        change = detect_change(previous, value)
        now = utc_now()
        if change is not None:
            self.change_log.append(
                {
                    "timestamp": now,
                    "event": change.kind,
                    "url": self.url,
                    "selector": self.selector,
                    "old_value": change.old,
                    "new_value": change.new,
                }
            )
            self.logger.info("检测到变化（%s）：%r -> %r", change.kind, change.old, change.new)
        self.state_store.save(
            {"url": self.url, "selector": self.selector, "last_value": value, "checked_at": now}
        )

    def _record_failure(self, error: Exception | None) -> None:
        record: dict[str, Any] = {
            "timestamp": utc_now(),
            "url": self.url,
            "selector": self.selector,
            "error_type": type(error).__name__ if error else "UnknownError",
            "error": str(error) if error else "",
            "screenshot": None,
        }
        try:
            self._save_screenshot(record)
        except Exception as exc:
            self.logger.error("失败截图未能保存：%s: %s", type(exc).__name__, exc)
        self.failures.append(record)
        self.logger.error("读取失败（已重试 %d 次）：%s | 截图：%s", self.retries, record["error"], record["screenshot"])

    def _save_screenshot(self, record: dict[str, Any]) -> None:
        path = f"{self.screenshots_dir.rstrip('/')}/failure-{_timestamp_slug()}.png"
        self.adapter.screenshot(path)
        record["screenshot"] = path
