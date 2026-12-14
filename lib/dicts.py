"""词库导入：校验、转换、复制到 Rime 目录、挂载与卸载。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config
from .pinyin import ToneResolver, detect_source_format, parse_sogou_line

LogFn = Callable[[str], None]

DICT_HEADER_TEMPLATE = """# Rime dictionary
# encoding: utf-8
# 由万象拼音设置工具从外部词库转换而来
#
---
name: {name}
version: "1.0"
sort: by_weight
use_preset_vocabulary: false
...
"""


@dataclass
class ImportResult:
    success: bool
    total: int
    converted: int
    skipped: int
    target: Path | None
    failures: list[str]
    message: str


def safe_dict_name(filename: str) -> str:
    """从文件名生成合法的 Rime 词库名。

    必须先剥掉 .dict.yaml / .yaml / .txt 后缀，否则 sogou.dict.yaml
    会被误做成词库名 sogou_dict，和 Rime 里挂载的 sogou 对不上。
    """
    name = Path(filename).name
    for suffix in (".dict.yaml", ".yaml", ".txt"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    else:
        name = Path(name).stem
    # 复合后缀（如 sogou.wanxiang.dict.yaml）只取第一段作为词库名
    name = name.split(".")[0]
    name = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]", "_", name)
    return name or "custom_dict"


def convert_sogou(
    source: Path,
    zi_dict: Path,
    target: Path,
    name: str,
    weight: int = 100,
    log: LogFn | None = None,
) -> ImportResult:
    """把搜狗无调词库转成万象带调词库。"""
    def emit(msg: str) -> None:
        if log:
            log(msg)

    if not source.exists():
        return ImportResult(False, 0, 0, 0, None, [], f"源文件不存在: {source}")
    if not zi_dict.exists():
        return ImportResult(False, 0, 0, 0, None, [], f"万象字表不存在: {zi_dict}")

    resolver = ToneResolver(zi_dict)
    lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    total = 0
    converted: list[tuple[str, str, int]] = []
    failures: list[str] = []

    for line in lines:
        if not line.strip():
            continue
        total += 1
        parsed = parse_sogou_line(line)
        if parsed is None:
            failures.append(line)
            continue
        word, syllables = parsed
        toned: list[str] = []
        for char, syllable in zip(word, syllables):
            py = resolver.resolve(char, syllable)
            if py is None:
                break
            toned.append(py)
        else:
            converted.append((word, " ".join(toned), weight))
            continue
        failures.append(line)

    if not converted:
        return ImportResult(False, total, 0, len(failures), None, failures[:30], "没有一条成功转换")

    emit(f"成功转换 {len(converted)} 条，跳过 {len(failures)} 条")
    target.write_text(
        DICT_HEADER_TEMPLATE.format(name=name)
        + "".join(f"{word}\t{py}\t{w}\n" for word, py, w in converted),
        encoding="utf-8",
    )
    return ImportResult(True, total, len(converted), len(failures), target, failures[:30], "转换完成")


def copy_rime_dict(source: Path, target: Path, name: str) -> ImportResult:
    """复制已经是 Rime 格式的词库；若 name 与源头部不一致则改写 name。"""
    text = source.read_text(encoding="utf-8", errors="replace")
    if "---" not in text:
        return ImportResult(False, 0, 0, 0, None, [], "文件不是 Rime 词库格式（缺少 --- 分隔）")
    text = re.sub(r"(?m)^name:\s*.*$", f"name: {name}", text, count=1)
    target.write_text(text, encoding="utf-8")
    count = sum(1 for line in text.splitlines() if "\t" in line and not line.startswith("#"))
    return ImportResult(True, count, count, 0, target, [], "复制完成")


def import_dictionary(
    source: Path,
    rime_dir: Path,
    log: LogFn | None = None,
    weight: int = 100,
) -> ImportResult:
    """导入词库的统一入口：自动识别格式、转换、落盘。"""
    def emit(msg: str) -> None:
        if log:
            log(msg)

    if not source.exists():
        return ImportResult(False, 0, 0, 0, None, [], f"文件不存在: {source}")

    name = safe_dict_name(source.name)
    target = rime_dir / f"{name}.dict.yaml"
    zi_dict = rime_dir / "dicts" / "zi.dict.yaml"

    lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
    fmt = detect_source_format(lines)
    emit(f"识别为: {fmt}")

    if fmt == "sogou":
        result = convert_sogou(source, zi_dict, target, name, weight, log)
    elif fmt == "rime":
        result = copy_rime_dict(source, target, name)
    else:
        return ImportResult(False, 0, 0, 0, None, [], "无法识别词库格式（支持搜狗 txt 和 Rime dict.yaml）")

    if result.success:
        emit(f"词库已写入: {target}")
    return result


def list_mounted_packs(rime_dir: Path) -> list[str]:
    """读取当前已挂载的自定义词库列表。"""
    custom = rime_dir / "wanxiang.custom.yaml"
    return config.get_list(custom, "translator/packs/+")


def mount_dict(rime_dir: Path, dict_name: str, log: LogFn | None = None) -> bool:
    """把一个词库挂载到 wanxiang.custom.yaml 的 packs 列表。"""
    custom = rime_dir / "wanxiang.custom.yaml"
    from .rime import backup_file

    backup_file(custom, suffix="bak")
    items = config.get_list(custom, "translator/packs/+")
    if dict_name in items:
        if log:
            log(f"{dict_name} 已经挂载")
        return True
    items.append(dict_name)
    config.set_list(custom, "translator/packs/+", items)
    if log:
        log(f"已挂载: {dict_name}")
    return True


def unmount_dict(rime_dir: Path, dict_name: str, log: LogFn | None = None) -> bool:
    """从 packs 列表移除一个词库（不删除词库文件）。"""
    custom = rime_dir / "wanxiang.custom.yaml"
    from .rime import backup_file

    backup_file(custom, suffix="bak")
    items = config.get_list(custom, "translator/packs/+")
    if dict_name not in items:
        return False
    items.remove(dict_name)
    config.set_list(custom, "translator/packs/+", items)
    if log:
        log(f"已卸载: {dict_name}")
    return True


def list_custom_dicts(rime_dir: Path) -> list[tuple[str, int, bool]]:
    """列出 Rime 根目录下的自定义词库：名称、词条数、是否已挂载。"""
    mounted = set(list_mounted_packs(rime_dir))
    result: list[tuple[str, int, bool]] = []
    for path in sorted(rime_dir.glob("*.dict.yaml")):
        # sogou.dict.yaml -> sogou（去掉 .dict.yaml 后缀）
        name = path.name[: -len(".dict.yaml")] if path.name.endswith(".dict.yaml") else path.stem
        if name in {"custom_phrase", "wanxiang", "wanxiang_abbrev", "wanxiang_phrase"}:
            continue
        count = sum(
            1 for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
            if "\t" in line and not line.startswith("#") and line != "..."
        )
        result.append((name, count, name in mounted))
    return result
