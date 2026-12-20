"""配置加载与命令行参数覆盖。"""

import json

import monitor
from src.browser_monitor.config import DEFAULTS, load_config


def write_config(tmp_path, **values):
    path = tmp_path / "sub" / "config.json"
    path.parent.mkdir()
    path.write_text(json.dumps(values), encoding="utf-8")
    return path


def test_missing_config_file_falls_back_to_defaults(tmp_path):
    config = load_config(tmp_path / "none.json")

    assert config["url"] == DEFAULTS["url"]
    assert config["login"]["fields"]["submit"] == "button[type=submit]"


def test_user_values_are_merged_over_defaults(tmp_path):
    path = write_config(tmp_path, selector="#price", login={"username": "alice"})

    config = load_config(path)

    assert config["selector"] == "#price"
    assert config["interval"] == DEFAULTS["interval"]
    assert config["login"]["username"] == "alice"  # 深合并：未覆盖的登录字段保留默认值
    assert config["login"]["fields"]["username"] == "#username"


def test_login_can_be_disabled(tmp_path):
    path = write_config(tmp_path, login=None)

    assert load_config(path)["login"] is None


def test_relative_paths_resolve_against_config_directory(tmp_path):
    path = write_config(tmp_path, changes_file="out/changes.jsonl", screenshots_dir="/abs/shots")

    config = load_config(path)

    assert config["changes_file"] == str(tmp_path / "sub" / "out" / "changes.jsonl")
    assert config["state_file"] == str(tmp_path / "sub" / "artifacts" / "state.json")
    assert config["screenshots_dir"] == "/abs/shots"


def test_cli_overrides_take_precedence(tmp_path):
    path = write_config(tmp_path, url="http://example.invalid/a", interval=60)

    config = load_config(path, {"url": "http://example.invalid/b", "interval": None})

    assert config["url"] == "http://example.invalid/b"
    assert config["interval"] == 60  # None 表示未在命令行指定，保留配置值


def test_parse_args_defaults():
    args = monitor.parse_args([])

    assert args.config.endswith("config.example.json")
    assert (args.once, args.url, args.selector, args.interval) == (False, None, None, None)


def test_parse_args_flags():
    args = monitor.parse_args(["--once", "--url", "http://x/", "--selector", "h1", "--interval", "5", "--retries", "1"])

    assert (args.once, args.url, args.selector, args.interval, args.retries) == (
        True, "http://x/", "h1", 5.0, 1,
    )
