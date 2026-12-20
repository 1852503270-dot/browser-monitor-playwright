"""变化检测：把页面文本归一化后与上一次的值比较。"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WHITESPACE = re.compile(r"\s+")


def normalize_text(text: str | None) -> str:
    """折叠空白并去掉首尾空白，避免纯排版变化被误判为变化。"""
    return _WHITESPACE.sub(" ", text or "").strip()


@dataclass(frozen=True)
class Change:
    kind: str  # "initial"（首次观测）或 "change"（值发生变化）
    old: str | None
    new: str


def detect_change(old: str | None, new: str) -> Change | None:
    """比较归一化后的新旧值；无变化返回 None。old 为 None 表示首次观测。"""
    new_norm = normalize_text(new)
    if old is None:
        return Change("initial", None, new_norm)
    old_norm = normalize_text(old)
    if old_norm == new_norm:
        return None
    return Change("change", old_norm, new_norm)
