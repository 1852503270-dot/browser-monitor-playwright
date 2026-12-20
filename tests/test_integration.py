"""本地演示站点 + 真实 Playwright 的端到端测试。

浏览器不可用时整组跳过；CI 会安装 chromium，因此必须全部通过。
"""

import json
import os
import threading
import urllib.request
from pathlib import Path

import pytest

from demo_site.server import DemoState, create_server
from src.browser_monitor.runner import Monitor
from src.browser_monitor.storage import ChangeLog, StateStore

pytestmark = pytest.mark.integration


@pytest.fixture()
def site():
    """每个测试使用全新的站点状态，避免登录次数与数值在测试间串扰。"""
    state = DemoState("demo", "demo123")
    server = create_server("127.0.0.1", 0, state)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def chromium_available():
    """探测浏览器是否可用；不可用时跳过整组集成测试。

    本机没有下载 chromium 但装有 Chrome 时，可用 BROWSER_MONITOR_TEST_CHANNEL=chrome 指定使用。
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("未安装 playwright")
    launch_options = {"headless": True}
    channel = os.environ.get("BROWSER_MONITOR_TEST_CHANNEL")
    if channel:
        launch_options["channel"] = channel
    try:
        manager = sync_playwright().start()
        browser = manager.chromium.launch(**launch_options)
    except Exception as exc:  # 最常见原因是未执行 playwright install chromium
        message = f"浏览器不可用：{type(exc).__name__}"
        if os.environ.get("BROWSER_MONITOR_REQUIRE_BROWSER"):
            pytest.fail(message + "（CI 已安装 chromium，此处不允许跳过）")
        pytest.skip(message + "，跳过集成测试")
    browser.close()
    manager.stop()


def browser_options():
    options: dict = {"headless": True}
    channel = os.environ.get("BROWSER_MONITOR_TEST_CHANNEL")
    if channel:
        options["channel"] = channel
        options["args"] = ["--no-sandbox"]
    return options


def make_monitor(browser_check, site, tmp_path, **config):
    _, base = site
    params = {
        "url": base + "/",
        "selector": "#metric-value",
        "retries": 2,
        "retry_delay": 0,
        "timeout_ms": 5000,
        "screenshots_dir": str(tmp_path / "shots"),
    }
    params.update(config)
    from src.browser_monitor.playwright_adapter import PlaywrightAdapter

    full_config = {
        **params,
        "storage_state": str(tmp_path / "storage_state.json"),
        "login": {
            "url_includes": "/login",
            "username": "demo",
            "password": "demo123",
            "fields": {"username": "#username", "password": "#password", "submit": "button[type=submit]"},
        },
        "browser": browser_options(),
    }
    adapter = PlaywrightAdapter(full_config)
    monitor = Monitor(adapter, StateStore(tmp_path / "state.json"), ChangeLog(tmp_path / "changes.jsonl"),
                      url=params["url"], selector=params["selector"], retries=params["retries"],
                      retry_delay=params["retry_delay"], timeout_ms=params["timeout_ms"],
                      screenshots_dir=params["screenshots_dir"])
    return monitor


def trigger_change(site, query=""):
    _, base = site
    with urllib.request.urlopen(f"{base}/change{query}", timeout=5) as response:
        return json.loads(response.read())["value"]


def test_login_saves_storage_state_with_session_cookie(chromium_available, site, tmp_path):
    state, base = site
    monitor = make_monitor(chromium_available, site, tmp_path)

    monitor.adapter.open(base + "/")
    monitor.adapter.close()

    saved = json.loads((tmp_path / "storage_state.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in saved["cookies"]] == ["sid"]
    assert state.login_count == 1


def test_storage_state_is_reused_without_logging_in_again(chromium_available, site, tmp_path):
    state, base = site
    monitor = make_monitor(chromium_available, site, tmp_path)
    monitor.adapter.open(base + "/")
    monitor.adapter.close()

    second = make_monitor(chromium_available, site, tmp_path)
    second.adapter.open(base + "/")
    value = second.adapter.read_text("#metric-value", 5000)
    second.adapter.close()

    assert state.login_count == 1  # 第二次直接复用 cookie，没有再次提交登录表单
    assert value == str(state.value)


def test_monitor_records_change_from_dashboard(chromium_available, site, tmp_path):
    state, _ = site
    initial = str(state.value)
    monitor = make_monitor(chromium_available, site, tmp_path)

    before = monitor.check()
    new_value = trigger_change(site, "?to=4242")
    after = monitor.check()
    monitor.adapter.close()

    assert (before, new_value, after) == (initial, 4242, "4242")
    events = [(r["event"], r["old_value"], r["new_value"], r["url"]) for r in monitor.change_log.read()]
    assert events == [("initial", None, before, monitor.url), ("change", before, "4242", monitor.url)]


def test_relogin_when_saved_session_is_invalidated(chromium_available, site, tmp_path):
    state, base = site
    monitor = make_monitor(chromium_available, site, tmp_path)
    monitor.adapter.open(base + "/")
    monitor.adapter.close()
    assert state.login_count == 1

    state.sessions.clear()  # 模拟服务端让会话过期
    second = make_monitor(chromium_available, site, tmp_path)
    second.adapter.open(base + "/")
    value = second.adapter.read_text("#metric-value", 5000)
    second.adapter.close()

    assert state.login_count == 2  # 旧的 storage_state 失效后自动重新登录
    assert value == str(state.value)
    assert json.loads((tmp_path / "storage_state.json").read_text(encoding="utf-8"))["cookies"]


def test_wrong_password_fails_with_screenshot(chromium_available, site, tmp_path):
    monitor = make_monitor(chromium_available, site, tmp_path)
    monitor.adapter.login = dict(monitor.adapter.login, password="wrong-password")

    assert monitor.check() is None
    monitor.adapter.close()

    (failure,) = monitor.failures
    assert failure["error_type"] == "LoginError"
    assert Path(failure["screenshot"]).read_bytes()[:4] == b"\x89PNG"


def test_missing_selector_fails_with_screenshot(chromium_available, site, tmp_path):
    monitor = make_monitor(chromium_available, site, tmp_path, selector="#does-not-exist", timeout_ms=500)

    assert monitor.check() is None
    monitor.adapter.close()

    (failure,) = monitor.failures
    assert failure["error_type"] == "TimeoutError"
    assert Path(failure["screenshot"]).read_bytes()[:4] == b"\x89PNG"
