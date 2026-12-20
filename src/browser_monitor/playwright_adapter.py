"""Playwright 适配器：负责打开页面、登录态的保存与复用、读取文本和截图。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class LoginError(RuntimeError):
    """登录后仍停留在登录页（账号密码错误或登录流程变化）。"""


class PlaywrightAdapter:
    """一个适配器实例对应一个浏览器进程；页面上下文可按需重建。"""

    def __init__(self, config: dict[str, Any], headless: bool | None = None) -> None:
        from playwright.sync_api import sync_playwright

        self.config = config
        self.storage_state_path = Path(config["storage_state"])
        self.login = config.get("login")
        self.headless = config.get("browser", {}).get("headless", True) if headless is None else headless
        self.navigation_timeout_ms = int(config.get("timeout_ms", 10000))

        self._playwright = sync_playwright().start()
        launch_options: dict[str, Any] = {"headless": self.headless, "args": list(config.get("browser", {}).get("args", []))}
        channel = config.get("browser", {}).get("channel")
        if channel:
            launch_options["channel"] = channel
        self._browser = self._playwright.chromium.launch(**launch_options)
        self._context = None
        self._page = None

    # 浏览器不可用时给出可操作的提示，而不是一长串 Playwright 堆栈
    @staticmethod
    def launch_hint(exc: Exception) -> str:
        message = str(exc)
        if "Executable doesn't exist" in message or "playwright install" in message:
            return "未找到 Chromium，请先执行：python -m playwright install chromium"
        return message

    def open(self, url: str) -> None:
        """打开目标 URL；若被跳转到登录页则登录、保存登录态并回到目标页。"""
        if self._page is None:
            self._new_context()
        page = self._page
        page.goto(url, wait_until="load", timeout=self.navigation_timeout_ms)
        if self._on_login_page():
            self._login()
            page.goto(url, wait_until="load", timeout=self.navigation_timeout_ms)

    def read_text(self, selector: str, timeout_ms: int) -> str:
        locator = self._page.locator(selector)
        locator.wait_for(timeout=timeout_ms)
        return locator.inner_text()

    def screenshot(self, path: str) -> None:
        if self._page is None:
            raise RuntimeError("页面尚未打开，无法截图")
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._page.screenshot(path=str(target), full_page=True)

    def reset(self) -> None:
        """丢弃当前页面上下文；下次 open 时基于已保存的登录态重建。"""
        self._page = None
        if self._context is not None:
            try:
                self._context.close()
            finally:
                self._context = None

    def close(self) -> None:
        try:
            self.reset()
        finally:
            if self._browser is not None:
                self._browser.close()
                self._browser = None
            if self._playwright is not None:
                self._playwright.stop()
                self._playwright = None

    def _new_context(self) -> None:
        # 已有 storage_state 文件时直接复用其中的 cookie 与 localStorage，免去重复登录
        options: dict[str, Any] = {}
        if self.storage_state_path.exists():
            options["storage_state"] = str(self.storage_state_path)
        self._context = self._browser.new_context(**options)
        self._page = self._context.new_page()

    def _on_login_page(self) -> bool:
        return bool(self.login) and self.login["url_includes"] in self._page.url

    def _login(self) -> None:
        assert self.login is not None
        fields = self.login["fields"]
        page = self._page
        page.fill(fields["username"], self.login["username"])
        page.fill(fields["password"], self.login["password"])
        page.click(fields["submit"])
        marker = self.login["url_includes"]
        try:
            page.wait_for_url(lambda url: marker not in url, timeout=self.navigation_timeout_ms)
        except Exception as exc:
            raise LoginError("登录后仍停留在登录页，请检查账号、密码或登录字段配置") from exc
        self.storage_state_path.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(self.storage_state_path))
