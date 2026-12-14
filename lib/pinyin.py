"""无调拼音 -> 万象带调拼音。

复用万象自带的 zi.dict.yaml 做逐字匹配，不依赖 pypinyin。
"""

from __future__ import annotations

import unicodedata
from pathlib import Path


def strip_tone(syllable: str, variant: str = "v") -> str:
    """去掉声调符号，返回用于比对的裸拼音。

    variant="v":  ü -> v（搜狗风格）
    variant="u":  ü -> u（万象 zi.dict 剥调后的写法）
    """
    plain = "".join(
        ch
        for ch in unicodedata.normalize("NFD", syllable)
        if unicodedata.category(ch) != "Mn"
    )
    return plain.replace("ü", variant)


class ToneResolver:
    """用万象字表把无调拼音还原成带调拼音。"""

    def __init__(self, zi_dict: Path):
        self.char_map: dict[str, list[tuple[str, int]]] = {}
        self._load(zi_dict)

    def _load(self, zi_dict: Path) -> None:
        lines = zi_dict.read_text(encoding="utf-8").splitlines()
        try:
            start = next(i for i, line in enumerate(lines) if line == "...") + 1
        except StopIteration:
            start = 0
        for line in lines[start:]:
            parts = line.split("\t")
            if len(parts) < 3 or len(parts[0]) != 1:
                continue
            char, py, weight = parts[0], parts[1], parts[2]
            try:
                w = int(weight)
            except ValueError:
                w = 0
            self.char_map.setdefault(char, []).append((py, w))

    def resolve(self, char: str, plain: str) -> str | None:
        """按单字和无调拼音找最可能的带调拼音。"""
        candidates = self.char_map.get(char, [])
        if not candidates:
            return None
        plain = plain.strip()

        # 第一轮：ü/v 风格直接匹配
        for py, _ in sorted(candidates, key=lambda item: -item[1]):
            if strip_tone(py, "v") == plain:
                return py

        # 第二轮：把 v 当 u 再比一次（万象有时把 ü 写作 u）
        plain_as_u = plain.replace("v", "u")
        for py, _ in sorted(candidates, key=lambda item: -item[1]):
            if strip_tone(py, "u") == plain_as_u:
                return py

        return None


def parse_sogou_line(line: str) -> tuple[str, list[str]] | None:
    """解析搜狗词库行：`词 拼音'拼音`。"""
    parts = line.split(" ")
    if len(parts) != 2:
        return None
    word, raw_pinyin = parts
    syllables = [s for s in raw_pinyin.split("'") if s]
    if len(syllables) != len(word):
        return None
    return word, syllables


def detect_source_format(lines: list[str]) -> str:
    """粗略判断源词库格式，返回 'sogou' / 'rime' / 'unknown'。"""
    sample = [line for line in lines[:50] if line.strip()]
    if not sample:
        return "unknown"
    if any(line.startswith("# Rime dictionary") for line in sample):
        return "rime"
    if any(" " in line and "'" in line for line in sample):
        return "sogou"
    if any("\t" in line for line in sample):
        return "rime"
    return "unknown"
