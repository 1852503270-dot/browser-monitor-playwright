"""tests 公共夹具：fake adapter 与临时目录下的存储。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.browser_monitor.runner import Monitor  # noqa: E402
from src.browser_monitor.storage import ChangeLog, StateStore  # noqa: E402


class FakeAdapter:
    """按脚本依次响应的假浏览器：每次调用 open() 后弹出下一条动作。"""

    def __init__(self, actions: list) -> None:
        self.actions = list(actions)
        self.open_count = 0
        self.reset_count = 0
        self.closed = False
        self.screenshots: list[str] = []
        self.current_url = "http://fake.local/"

    def open(self, url: str) -> None:
        self.current_url = url
        self.open_count += 1

    def read_text(self, selector: str, timeout_ms: int) -> str:
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action

    def screenshot(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(b"\x89PNG")
        self.screenshots.append(path)

    def reset(self) -> None:
        self.reset_count += 1

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def make_monitor(tmp_path):
    """工厂：make_monitor(actions, **kwargs) 返回 (monitor, adapter, change_log, state_store)。"""
    def factory(actions: list, **kwargs) -> tuple:
        adapter = FakeAdapter(actions)
        change_log = ChangeLog(tmp_path / "changes.jsonl")
        state_store = StateStore(tmp_path / "state.json")
        params = {
            "url": "http://fake.local/dashboard",
            "selector": "#metric",
            "retries": 3,
            "retry_delay": 0,
            "screenshots_dir": str(tmp_path / "screenshots"),
        }
        params.update(kwargs)
        monitor = Monitor(adapter, state_store, change_log, **params)
        return monitor, adapter, change_log, state_store

    return factory
