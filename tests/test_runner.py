"""重试、失败截图与变化记录（fake adapter，不需要浏览器）。"""

import logging
import threading


def test_check_writes_initial_then_change_records(make_monitor):
    monitor, _, change_log, state_store = make_monitor(["100", "100", "101"])

    assert monitor.check() == "100"
    assert monitor.check() == "100"
    assert monitor.check() == "101"

    records = change_log.read()
    assert [r["event"] for r in records] == ["initial", "change"]
    change = records[1]
    assert set(change) == {"timestamp", "event", "url", "selector", "old_value", "new_value"}
    assert (change["old_value"], change["new_value"]) == ("100", "101")
    assert change["url"] == monitor.url
    assert change["selector"] == "#metric"
    assert records[0]["timestamp"] <= change["timestamp"]
    assert state_store.load()["last_value"] == "101"


def test_transient_failure_is_retried_without_logging_failure(make_monitor, caplog):
    monitor, adapter, change_log, _ = make_monitor([RuntimeError("boom"), "100"])

    with caplog.at_level(logging.INFO, logger="browser_monitor"):
        assert monitor.check() == "100"

    assert adapter.open_count == 2  # 失败后重新打开页面
    assert adapter.reset_count == 1
    assert change_log.read()[0]["new_value"] == "100"
    assert monitor.failures == []
    assert adapter.screenshots == []


def test_persistent_failure_saves_screenshot_and_log(make_monitor, caplog, tmp_path):
    monitor, adapter, change_log, state_store = make_monitor([RuntimeError("selector not found")] * 3)
    state_store.save({"url": monitor.url, "selector": "#metric", "last_value": "100"})

    with caplog.at_level(logging.INFO, logger="browser_monitor"):
        assert monitor.check() is None

    assert adapter.open_count == 3
    assert adapter.reset_count == 2  # 仅在重试之间重建上下文，最后一次失败保留现场供截图

    (screenshot,) = adapter.screenshots
    assert screenshot.startswith(str(tmp_path / "screenshots" / "failure-"))
    assert screenshot.endswith(".png")

    (failure,) = monitor.failures
    assert failure["error_type"] == "RuntimeError"
    assert failure["error"] == "selector not found"
    assert failure["screenshot"] == screenshot
    assert state_store.load()["last_value"] == "100"  # 失败不覆盖已保存的状态
    assert change_log.read() == []

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(warnings) == 3  # 每次失败一条告警日志
    assert len(errors) == 1
    assert "读取失败（已重试 3 次）" in errors[0].getMessage()
    assert screenshot in errors[0].getMessage()


def test_failure_when_screenshot_itself_fails_still_logs(make_monitor, caplog):
    monitor, adapter, _, _ = make_monitor([RuntimeError("page crashed")] * 2, retries=2)

    def broken_screenshot(path):
        raise RuntimeError("target page, context or browser has been closed")

    adapter.screenshot = broken_screenshot  # type: ignore[method-assign]

    with caplog.at_level(logging.INFO, logger="browser_monitor"):
        assert monitor.check() is None

    assert monitor.failures[0]["screenshot"] is None
    messages = [r.getMessage() for r in caplog.records]
    assert any("失败截图未能保存" in m for m in messages)
    assert any("读取失败（已重试 2 次）" in m for m in messages)


def test_switching_target_resets_baseline(make_monitor):
    monitor, _, change_log, _ = make_monitor(["100", "100"])

    assert monitor.check() == "100"
    monitor.selector = "#other"
    assert monitor.check() == "100"

    # 监控目标变了，旧值不能拿来比较，应重新记录一条 initial
    assert [r["event"] for r in change_log.read()] == ["initial", "initial"]
    assert change_log.read()[1]["selector"] == "#other"


def test_run_forever_polls_until_stopped(make_monitor):
    monitor, _, change_log, _ = make_monitor(["100", "100", "105", "105"])
    stop = threading.Event()
    original_check = monitor.check
    ticks = []

    def check():
        value = original_check()
        ticks.append(value)
        if len(ticks) == 4:
            stop.set()
        return value

    monitor.check = check  # type: ignore[method-assign]
    monitor.run_forever(interval=0, stop_event=stop)

    assert ticks == ["100", "100", "105", "105"]
    assert [r["event"] for r in change_log.read()] == ["initial", "change"]


def test_run_once_closes_adapter(make_monitor):
    monitor, adapter, _, _ = make_monitor(["7"])

    assert monitor.run_once() == "7"
    assert adapter.closed


def test_corrupt_state_file_does_not_break_monitoring(make_monitor):
    monitor, _, change_log, state_store = make_monitor(["100"])
    state_store.path.write_text("{broken", encoding="utf-8")

    assert monitor.check() == "100"
    assert [r["event"] for r in change_log.read()] == ["initial"]


def test_retries_count_is_at_least_one(make_monitor):
    monitor, adapter, _, _ = make_monitor([RuntimeError("x")], retries=0)

    assert monitor.check() is None
    assert adapter.open_count == 1
