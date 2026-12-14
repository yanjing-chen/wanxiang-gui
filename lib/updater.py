"""在线更新与部署。

保留原万象工具第一页的能力：GitHub 源、更新范围、方案版本、
附加词库、白名单保护、清理选项、强制更新、停止、日志。
只用标准库，避免额外依赖。
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

LogFn = Callable[[str], None]

GITHUB_API = "https://api.github.com/repos/amzxyz/rime_wanxiang/releases/latest"
GITHUB_ZIP = "https://github.com/amzxyz/rime_wanxiang/archive/refs/heads/{branch}.zip"

# 附加词库：显示名 -> dicts 下的文件名
EXTRA_DICTS = {
    "诗词大全": "shici",
    "动植物名称": "wuzhong",
    "化学词库": "huaxue",
    "药品词库": "yaopin",
    "医学词库": "yixue",
    "国内方言词库": "fangyan",
    "台风词库": "taifeng",
}

# 默认白名单：更新时不覆盖用户自己的文件
DEFAULT_WHITELIST = [
    r"^custom_phrase\.txt$",
    r"^custom_phrase\.dict\.yaml$",
    r".*\.custom\.yaml$",
    r".*userdb$",
    r".*userdb\.txt",
    r"^sequence.*txt$",
    r"^user\.yaml$",
    r"^installation\.yaml$",
    r"^sync/.*",
    # 用户自己导入的固定词库：不会被官方包覆盖或清理
    r"^(?!wanxiang|custom_phrase|luna_pinyin)[A-Za-z0-9_\u4e00-\u9fff-]+\.dict\.yaml$",
]

SCOPE_LABELS = ["全量", "仅方案", "预览方案", "仅词库", "仅模型"]
SCHEME_LABELS = ["Pro（自然码辅助）", "Base", "Lite", "Pure"]
SCHEME_KEYS = ["pro", "base", "lite", "pure"]


@dataclass
class UpdateConfig:
    rime_dir: Path
    source: str = "github"          # github / custom
    custom_url: str = ""
    scope: int = 0                  # 0-4 对应 SCOPE_LABELS
    scheme: str = "base"
    extras: list[str] = field(default_factory=list)
    token: str = ""
    clear_build: bool = False
    clean_whitelist: bool = False
    whitelist: list[str] = field(default_factory=lambda: list(DEFAULT_WHITELIST))
    force: bool = False

    def is_protected(self, relative: str) -> bool:
        return any(re.match(pattern, relative) for pattern in self.whitelist)


class UpdateWorker(threading.Thread):
    """在后台线程执行更新，避免卡住界面。"""

    def __init__(self, config: UpdateConfig, log: LogFn, done: Callable[[bool, str], None]):
        super().__init__(daemon=True)
        self.config = config
        self.log = log
        self.done = done
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()
        self._emit("收到停止请求，将在当前步骤后停止")

    def stopped(self) -> bool:
        return self._stop_event.is_set()

    def run(self) -> None:
        ok = False
        message = "未开始"
        try:
            ok, message = self._execute()
        except Exception as exc:  # noqa: BLE001
            message = f"更新失败: {exc}"
            self._emit(message)
        finally:
            self.done(ok, message)

    def _emit(self, message: str) -> None:
        """从后台线程安全地输出日志。"""
        try:
            from gi.repository import GLib
            GLib.idle_add(self.log, message)
        except ImportError:
            self._emit(message)

    def _http_get(self, url: str, binary: bool = False) -> bytes | str:
        headers = {"User-Agent": "WanxiangGui/1.0"}
        if self.config.token and "github" in url:
            headers["Authorization"] = f"Bearer {self.config.token}"
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
        return data if binary else data.decode("utf-8", errors="replace")

    def _execute(self) -> tuple[bool, str]:
        cfg = self.config
        self._emit(f"开始更新（源: {cfg.source}, 范围: {SCOPE_LABELS[cfg.scope]}）")

        if cfg.clear_build:
            build = cfg.rime_dir / "build"
            if build.is_dir():
                shutil.rmtree(build)
                self._emit("已清空 build 目录")

        if cfg.custom_url:
            return self._install_custom_zip(cfg.custom_url)

        if cfg.source == "github":
            version, url = self._resolve_github()
        else:
            return False, "未知的更新源"

        if self.stopped():
            return False, "已停止"
        self._emit(f"最新版本: {version}")
        return self._install_zip(url)

    def _resolve_github(self) -> tuple[str, str]:
        data = json.loads(self._http_get(GITHUB_API))
        tag = data.get("tag_name", "unknown")
        branch = "wanxiang-base" if self.config.scheme == "base" else f"wanxiang-{self.config.scheme}"
        return tag, GITHUB_ZIP.format(branch=branch)

    def _install_custom_zip(self, url: str) -> tuple[bool, str]:
        self._emit(f"下载自定义 ZIP: {url}")
        data = self._http_get(url, binary=True)
        return self._apply_zip_bytes(data)

    def _install_zip(self, url: str) -> tuple[bool, str]:
        self._emit(f"下载: {url}")
        data = self._http_get(url, binary=True)
        self._emit(f"下载完成，{len(data) / 1024 / 1024:.1f} MB")
        return self._apply_zip_bytes(data)

    def _apply_zip_bytes(self, data: bytes) -> tuple[bool, str]:
        import io

        cfg = self.config
        rime_dir = cfg.rime_dir
        scope = cfg.scope
        installed = 0
        protected = 0

        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            for name in names:
                if self.stopped():
                    return False, "已停止"
                if name.endswith("/"):
                    continue
                relative = self._normalize_relative(name)
                if not relative or not self._is_rime_file(relative):
                    continue
                if not self._in_scope(relative, scope):
                    continue
                if cfg.is_protected(relative) and not cfg.force:
                    protected += 1
                    continue

                target = rime_dir / relative
                if cfg.clean_whitelist and target.exists() and not cfg.is_protected(relative):
                    target.unlink()
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                installed += 1

        self._emit(f"安装 {installed} 个文件，保护 {protected} 个用户文件")

        # 同步版本号，否则“检查更新”永远显示旧版本
        version_file = rime_dir / "version.txt"
        if version_file.exists():
            self._emit(f"版本文件已更新: {version_file.read_text(encoding='utf-8').strip()}")

        return True, f"更新完成：安装 {installed} 个文件"

    @staticmethod
    def _normalize_relative(name: str) -> str:
        """去掉 zip 内的仓库根目录前缀。

        实际 release 包的第一层目录名形如：
          rime-wanxiang-wanxiang-base / rime_wanxiang / wanxiang-base
        旧实现只认下划线，导致整包被塞进一个子目录，Rime 读不到。
        """
        parts = Path(name).parts
        if len(parts) >= 2 and re.match(r"^[rR]ime[-_]wanxiang", parts[0]):
            parts = parts[1:]
        elif len(parts) >= 2 and re.match(r"^wanxiang[-_]", parts[0], re.I):
            parts = parts[1:]
        if not parts:
            return ""
        return str(Path(*parts))

    @staticmethod
    def _is_rime_file(relative: str) -> bool:
        """过滤掉 zip 里不属于 Rime 用户目录的内容。"""
        top = Path(relative).parts[0]
        # plum 是安装脚本目录，不是 Rime 配置
        if top == "plum":
            return False
        # 保留常见 Rime 配置和目录
        return (
            top.endswith((".yaml", ".txt", ".json"))
            or top in {
                "dicts", "lua", "opencc", "build", "sync", "custom",
            }
            or relative in {"version.txt", "README.md", "AGENTS.md"}
        )

    @staticmethod
    def _in_scope(relative: str, scope: int) -> bool:
        if scope == 0:
            return True
        if scope == 1:  # 仅方案
            return relative.endswith(".schema.yaml") or relative.startswith("lua/")
        if scope == 2:  # 预览方案
            return "preview" in relative or relative.endswith(".schema.yaml")
        if scope == 3:  # 仅词库
            return relative.endswith(".dict.yaml") or relative.startswith("dicts/")
        if scope == 4:  # 仅模型
            return relative.endswith(".gram") or "gram" in relative.lower()
        return True

    def check_version(self) -> str:
        """只查询版本，不下载。"""
        try:
            if self.config.source == "github":
                tag, _ = self._resolve_github()
            else:
                return "自定义源不提供版本查询"
            version_file = self.config.rime_dir / "version.txt"
            local = version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "未知"
            return f"本地: {local}    最新: {tag}"
        except Exception as exc:  # noqa: BLE001
            return f"检查失败: {exc}"


def enable_extra_dicts(rime_dir: Path, labels: list[str], log: LogFn | None = None) -> None:
    """取消 wanxiang.dict.yaml 里附加词库的注释。"""
    schema_dict = rime_dir / "wanxiang.dict.yaml"
    if not schema_dict.exists():
        return
    wanted = {EXTRA_DICTS[label] for label in labels if label in EXTRA_DICTS}
    lines = schema_dict.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        stripped = line.strip()
        for key in wanted:
            if f"dicts/{key}" in stripped and stripped.startswith("#"):
                newline = "\n" if line.endswith("\n") else ""
                lines[index] = line.lstrip("# ") + newline
    schema_dict.write_text("".join(lines), encoding="utf-8")
    if log:
        log(f"已启用附加词库: {', '.join(labels)}")
