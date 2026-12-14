"""Rime 目录检测、部署与配置备份。

只做文件级操作，不依赖第三方库，便于随工具一起分发。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

DEFAULT_RIME_DIR = Path.home() / ".config" / "ibus" / "rime"

# 常见前端的 Rime 用户目录，按本工具目标优先级排序
CANDIDATE_DIRS = [
    Path.home() / ".config" / "ibus" / "rime",
    Path.home() / ".local" / "share" / "fcitx5" / "rime",
    Path.home() / ".config" / "fcitx5" / "rime",
    Path.home() / "Library" / "Rime",
]


def detect_rime_dir() -> Path:
    """自动探测已存在的 Rime 用户目录。"""
    for path in CANDIDATE_DIRS:
        if path.is_dir():
            return path
    return DEFAULT_RIME_DIR


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def backup_file(path: Path, suffix: str = "bak") -> Path | None:
    """给单个文件做带时间戳的备份；文件不存在则返回 None。"""
    if not path.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.{suffix}-{stamp}")
    shutil.copy2(path, backup)
    return backup


def backup_user_configs(rime_dir: Path, dest: Path | None = None) -> Path:
    """打包用户的自定义配置（custom.yaml、词库、短语等），返回归档路径。"""
    ensure_dir(rime_dir)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if dest is None:
        dest = rime_dir.parent / f"rime-backup-{stamp}"
    ensure_dir(dest)

    patterns = [
        "*.custom.yaml",
        "custom_phrase.*",
        "user.yaml",
        "installation.yaml",
        "*userdb*",
    ]
    count = 0
    for pattern in patterns:
        for item in rime_dir.glob(pattern):
            if item.is_dir():
                target = dest / item.name
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(item, target)
            else:
                shutil.copy2(item, dest / item.name)
            count += 1

    # 自定义固定词典
    for item in rime_dir.glob("*.dict.yaml"):
        shutil.copy2(item, dest / item.name)
        count += 1

    (dest / "BACKUP_INFO.txt").write_text(
        f"Rime 用户配置备份\n"
        f"源目录: {rime_dir}\n"
        f"时间: {datetime.now().isoformat(timespec='seconds')}\n"
        f"文件数: {count}\n",
        encoding="utf-8",
    )
    return dest


def deploy(rime_dir: Path, log: Callable[[str], None] | None = None) -> bool:
    """触发 Rime 重新部署。

    Linux: touch 配置目录 + ibus restart；macOS: killall Squirrel；Windows 由前端处理。
    返回是否成功发出部署信号。
    """
    def emit(msg: str) -> None:
        if log:
            log(msg)

    try:
        ensure_dir(rime_dir)
        # 更新目录 mtime，触发 ibus-rime 自动部署检测
        os.utime(rime_dir, None)
        emit(f"已标记配置变更: {rime_dir}")

        if os.name == "posix" and " darwin" not in os.sys.platform:
            # 结束 rime 引擎：否则它会一直持有旧配置（尤其 style/horizontal），
            # 单纯 ibus restart 不会让它重读。
            killed = False
            try:
                result = subprocess.run(
                    ["pkill", "-f", "ibus-engine-rime"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                killed = result.returncode == 0
            except FileNotFoundError:
                pass
            emit("已结束 rime 引擎" if killed else "rime 引擎未运行或无需结束")

            result = subprocess.run(
                ["ibus", "restart"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode == 0:
                emit("ibus 已重启，Rime 正在重新部署")
                emit("提示：请重新点击输入框后再输入，旧窗口不会立即使用新设置")
                return True
            emit(f"ibus restart 失败: {result.stderr.strip() or result.stdout.strip()}")
            return False

        emit("当前平台需手动在输入法菜单点击“重新部署”")
        return True
    except FileNotFoundError:
        emit("未找到 ibus 命令，请在输入法菜单手动部署")
        return False
    except Exception as exc:  # noqa: BLE001 - 工具层需要吞掉异常并反馈给用户
        emit(f"部署失败: {exc}")
        return False


def validate_rime_dir(path: Path) -> tuple[bool, str]:
    """校验给定目录是否像是一个 Rime 用户目录。"""
    if not path.exists():
        return False, "目录不存在"
    if not path.is_dir():
        return False, "不是目录"
    markers = ["default.yaml", "installation.yaml", "*.schema.yaml", "build"]
    found = any(
        path.glob(marker) if "*" in marker else (path / marker).exists()
        for marker in markers
    )
    if not found:
        return False, "目录里没有 Rime 配置文件，请确认路径"
    return True, "OK"


def wait_for_build(rime_dir: Path, timeout: float = 120.0) -> bool:
    """等待 Rime 编译完成（build 目录出现变更且不再更新）。"""
    build = rime_dir / "build"
    deadline = time.time() + timeout
    last_mtime = 0.0
    stable_count = 0
    while time.time() < deadline:
        if build.is_dir():
            mtime = build.stat().st_mtime
            if mtime == last_mtime:
                stable_count += 1
                if stable_count >= 3:
                    return True
            else:
                stable_count = 0
                last_mtime = mtime
        time.sleep(1.0)
    return False
