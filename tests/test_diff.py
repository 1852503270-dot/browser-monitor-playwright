"""变化检测（diff）逻辑。"""

import pytest

from src.browser_monitor.diff import detect_change, normalize_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  42  ", "42"),
        ("今日\n  订单数:\t100 ", "今日 订单数: 100"),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


def test_first_observation_is_initial_event():
    change = detect_change(None, "100")
    assert change is not None
    assert (change.kind, change.old, change.new) == ("initial", None, "100")


@pytest.mark.parametrize("value", ["100", "1,204", "无库存", ""])
def test_same_value_means_no_change(value):
    assert detect_change(value, value) is None


def test_whitespace_only_difference_is_not_a_change():
    assert detect_change("1 204", " 1\n 204 ") is None


def test_changed_value_reports_old_and_new():
    change = detect_change("100", "101")
    assert change is not None
    assert change.kind == "change"
    assert change.old == "100"
    assert change.new == "101"


def test_recovered_value_is_reported_again():
    """值先变化再变回原值，应作为一次新的变化（旧值=变化后的值）。"""
    history = ["100", "101"]
    first = detect_change(history[0], history[1])
    back = detect_change(first.new, "100")
    assert first is not None and first.new == "101"
    assert back is not None and (back.old, back.new) == ("101", "100")
