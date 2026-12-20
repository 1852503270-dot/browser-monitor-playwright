"""配置加载：示例配置与默认值合并，相对路径按配置文件所在目录解析。"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "url": "http://127.0.0.1:8765/",
    "selector": "#metric-value",
    "interval": 30,
    "retries": 3,
    "retry_delay": 2.0,
    "timeout_ms": 10000,
    "storage_state": "artifacts/storage_state.json",
    "state_file": "artifacts/state.json",
    "changes_file": "artifacts/changes.jsonl",
    "screenshots_dir": "artifacts/screenshots",
    "log_file": "artifacts/monitor.log",
    # channel 为 null 时使用 playwright install 下载的 chromium；
    # 设为 "chrome" 或 "msedge" 可改用本机已安装的浏览器。
    "browser": {"headless": True, "channel": None, "args": []},
    # login 为 null 时表示目标页面无需登录。
    # url_includes：跳转后的 URL 包含该片段即判定处于登录页并执行登录。
    "login": {
        "url_includes": "/login",
        "username": "demo",
        "password": "demo123",
        "fields": {"username": "#username", "password": "#password", "submit": "button[type=submit]"},
    },
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _resolve(base_dir: Path, value: str) -> str:
    path = Path(value)
    return str(path if path.is_absolute() else base_dir / path)


def load_config(path: str | Path, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """读取 JSON 配置，与 DEFAULTS 深合并，再应用命令行覆盖项。"""
    path = Path(path)
    user_config: dict[str, Any] = {}
    if path.exists():
        with open(path, encoding="utf-8") as fh:
            user_config = json.load(fh)
    config = _merge(DEFAULTS, user_config)
    for key, value in (overrides or {}).items():
        if value is not None:
            config[key] = value

    base_dir = path.resolve().parent
    for key in ("storage_state", "state_file", "changes_file", "screenshots_dir", "log_file"):
        config[key] = _resolve(base_dir, config[key])
    return config
