"""Rime custom.yaml 的安全行级读写。

关键原则：绝不用通用 YAML 库整文件 dump，因为这些文件里有 __patch / __include
等 Rime 专用结构，整文件重写会破坏升级兼容性和原有注释。
这里只做“行级修改”：找到目标行就改那一行，找不到就追加，其余原样保留。
"""

from __future__ import annotations

import re
from pathlib import Path

PATCH_HEADER = "patch:\n"


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def ensure_patch_file(path: Path) -> str:
    """读取文件；若不存在或没有 patch: 头，则补一个最小骨架。"""
    text = read_text(path)
    if not text.strip():
        return PATCH_HEADER
    if not re.search(r"^patch:\s*$", text, flags=re.MULTILINE):
        text = text.rstrip() + "\n\n" + PATCH_HEADER
    return text


def _key_pattern(key: str) -> re.Pattern[str]:
    # key 可能写成 "switches/@0/reset" 或 menu/page_size
    escaped = re.escape(key)
    return re.compile(rf'^(\s*)(?:"{escaped}"|{escaped}):\s*(.*)$')


def get_scalar(path: Path, key: str, default: str = "") -> str:
    """读取 patch 下的一个标量值（保留原始文本）。"""
    text = read_text(path)
    pattern = _key_pattern(key)
    for line in text.splitlines():
        match = pattern.match(line)
        if match:
            value = match.group(2).strip()
            # 去掉行尾注释，避免读到 `1  # 说明`
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
            return value
    return default


def set_scalar(path: Path, key: str, value: str) -> None:
    """设置 patch 下的一个标量值；不存在则在 patch 块末尾追加。"""
    text = ensure_patch_file(path)
    lines = text.splitlines(keepends=True)
    pattern = _key_pattern(key)

    for index, line in enumerate(lines):
        match = pattern.match(line.rstrip("\n"))
        if match:
            newline = "\n" if line.endswith("\n") else ""
            lines[index] = f"{match.group(1)}{key}: {value}{newline}"
            write_text(path, "".join(lines))
            return

    # 未找到：在文件末尾追加（缩进两格，属于 patch 块）
    if not text.endswith("\n"):
        text += "\n"
    write_text(path, f"{text}  {key}: {value}\n")


def get_bool(path: Path, key: str, default: bool = False) -> bool:
    raw = get_scalar(path, key, "true" if default else "false").lower()
    return raw in {"true", "1", "yes"}


def set_bool(path: Path, key: str, value: bool) -> None:
    set_scalar(path, key, "true" if value else "false")


def get_list(path: Path, key: str) -> list[str]:
    """读取 patch 下某个键的 YAML 列表。

    支持 `key:` 后出现 `- item` 的形式，直到遇到同级或更少缩进的其他键。
    """
    text = read_text(path)
    lines = text.splitlines()
    pattern = _key_pattern(key)
    items: list[str] = []

    for index, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        base_indent = len(match.group(1))
        for next_line in lines[index + 1:]:
            stripped = next_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = len(next_line) - len(next_line.lstrip())
            if indent <= base_indent:
                break
            if stripped.startswith("- "):
                items.append(stripped[2:].strip())
        break

    return items


def set_list(path: Path, key: str, items: list[str]) -> None:
    """整体替换 patch 下某个键的列表，保留其余内容。"""
    text = ensure_patch_file(path)
    lines = text.splitlines(keepends=True)
    pattern = _key_pattern(key)

    for index, line in enumerate(lines):
        match = pattern.match(line.rstrip("\n"))
        if not match:
            continue
        base_indent = len(match.group(1))
        end = index + 1
        while end < len(lines):
            stripped = lines[end].strip()
            if not stripped or stripped.startswith("#"):
                end += 1
                continue
            indent = len(lines[end]) - len(lines[end].lstrip())
            if indent <= base_indent:
                break
            end += 1

        item_indent = " " * (base_indent + 2)
        block = "".join(f"{item_indent}- {item}\n" for item in items)
        if not lines[index].endswith("\n"):
            lines[index] += "\n"
        lines[index:end] = [lines[index], block]
        write_text(path, "".join(lines))
        return

    if not text.endswith("\n"):
        text += "\n"
    block = f"  {key}:\n" + "".join(f"    - {item}\n" for item in items)
    write_text(path, text + block)


def toggle_list_item(path: Path, key: str, item: str, enabled: bool) -> None:
    """启用或禁用列表中的一项，保留其他项及注释。"""
    items = get_list(path, key)
    if enabled and item not in items:
        items.append(item)
    if not enabled and item in items:
        items.remove(item)
    set_list(path, key, items)


# 万象 algebra 选项：模板里以注释行形式列出，勾选=取消注释
ALGERBRA_LINE = re.compile(r"^(\s*)(#\s*)?(-?\s*wanxiang_algebra:/.+?)\s*$")


def get_algebra_options(path: Path) -> list[tuple[str, bool]]:
    """返回模板里所有 wanxiang_algebra 选项及其启用状态。"""
    result: list[tuple[str, bool]] = []
    for line in read_text(path).splitlines():
        match = ALGERBRA_LINE.match(line)
        if not match:
            continue
        # 只收集选项行（以 - 开头，忽略注释掉的说明行）
        option = match.group(3).strip().lstrip("-").strip()
        if option.startswith("wanxiang_algebra:/"):
            result.append((option, match.group(2) is None))
    return result


def set_algebra_options(path: Path, enabled: list[str]) -> None:
    """按启用列表切换 algebra 行的注释状态。

    关键点：界面提供的方案可能不在原文件里（模板只列了全拼）。
    对不存在的选项要主动插入，否则用户选了却不生效。
    """
    lines = read_text(path).splitlines(keepends=True)
    enabled_set = set(enabled)
    found: set[str] = set()
    insert_at: int | None = None
    insert_indent = "      "

    for index, line in enumerate(lines):
        match = ALGERBRA_LINE.match(line.rstrip("\n"))
        if match:
            option = match.group(3).strip().lstrip("-").strip()
            if option.startswith("wanxiang_algebra:/"):
                found.add(option)
                indent = match.group(1)
                if "base/" in option:
                    insert_at = index + 1
                    insert_indent = indent
                newline = "\n" if line.endswith("\n") else ""
                if option in enabled_set:
                    lines[index] = f"{indent}- {option}{newline}"
                else:
                    lines[index] = f"{indent}#- {option}{newline}"

    # 插入文件里原本不存在的选中项
    missing = [item for item in enabled if item not in found]
    if missing:
        if insert_at is None:
            # 兜底：追加到 patch 块末尾
            text = "".join(lines)
            if not text.endswith("\n"):
                text += "\n"
            lines = (text + "  speller/algebra:\n    __patch:\n").splitlines(keepends=True)
            insert_at = len(lines)
            insert_indent = "      "
        new_lines = [f"{insert_indent}- {item}\n" for item in missing]
        lines[insert_at:insert_at] = new_lines

    write_text(path, "".join(lines))


def comment_contains(path: Path, keyword: str) -> bool:
    """判断某个关键词所在的配置行是否处于未注释状态。"""
    for line in read_text(path).splitlines():
        if keyword in line and line.strip().startswith("#"):
            continue
        if keyword in line:
            return True
    return False
