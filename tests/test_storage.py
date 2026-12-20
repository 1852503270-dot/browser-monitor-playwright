"""状态存储与变更日志（state.json / changes.jsonl）。"""

import json

import pytest

from src.browser_monitor.storage import ChangeLog, StateStore


def test_state_store_roundtrip(tmp_path):
    store = StateStore(tmp_path / "nested" / "state.json")
    assert store.load() is None

    store.save({"last_value": "100"})
    assert store.load() == {"last_value": "100"}


def test_state_store_overwrite_is_atomic_and_leaves_no_temp_files(tmp_path):
    path = tmp_path / "state.json"
    store = StateStore(path)
    store.save({"last_value": "100"})
    store.save({"last_value": "101"})

    assert store.load() == {"last_value": "101"}
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]


@pytest.mark.parametrize("content", ["", "{not json", "[1, 2]"])
def test_corrupt_state_is_treated_as_missing(tmp_path, content):
    path = tmp_path / "state.json"
    path.write_text(content, encoding="utf-8")

    assert StateStore(path).load() is None


def test_change_log_appends_one_json_per_line(tmp_path):
    log = ChangeLog(tmp_path / "changes.jsonl")
    log.append({"old_value": "100", "new_value": "101", "note": "中文 ✓"})
    log.append({"old_value": "101", "new_value": "102"})

    lines = log.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert [json.loads(line) for line in lines] == log.read()
    assert log.read()[0]["note"] == "中文 ✓"


def test_change_log_missing_file_is_empty(tmp_path):
    assert ChangeLog(tmp_path / "none.jsonl").read() == []
