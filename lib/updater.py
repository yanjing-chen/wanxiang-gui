"""在线更新与部署。

保留原万象工具第一页的能力：GitHub 源、更新范围、方案版本、
附加词库、白名单保护、清理选项、强制更新、停止、日志。
只用标准库，避免额外依赖。
"""

from __future__ import annotations

import hashlib
import io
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
# 官方 release 打包（方案 + 已编译词库）。不要用源码分支 zip：源码包缺词库、更不含模型。
GITHUB_RELEASE_ZIP = (
    "https://github.com/amzxyz/rime_wanxiang/releases/download/"
    "{tag}/rime-wanxiang-{package}.zip"
)
# 语法模型单独托管在 rime-wanxiang-data 仓库的 LTS release（约 366 MB），
# 不在方案打包内，必须单独下载并放到 Rime 用户目录根目录。
MODEL_URL = (
    "https://github.com/amzxyz/rime-wanxiang-data/releases/download/"
    "LTS/wanxiang-lts-zh-hans.gram"
)
MODEL_FILENAME = "wanxiang-lts-zh-hans.gram"
# 模型版本信息 API：LTS release 的 asset 里带 updated_at / size，用于检查更新
MODEL_INFO_API = "https://api.github.com/repos/amzxyz/rime-wanxiang-data/releases/tags/LTS"
# 本地版本戳文件，记录下载时官方的 updated_at，避免每次盲目重下 366 MB
MODEL_STAMP = MODEL_FILENAME + ".ver"

# 词库单独托管在 rime-wanxiang-data 仓库的 dict-nightly release（每日构建，简体）
DICT_URL = (
    "https://github.com/amzxyz/rime-wanxiang-data/releases/download/"
    "dict-nightly/dicts.zip"
)
# 词库版本信息 API：dict-nightly release 的 dicts.zip asset 带 updated_at
DICT_INFO_API = "https://api.github.com/repos/amzxyz/rime-wanxiang-data/releases/tags/dict-nightly"
DICT_ASSET = "dicts.zip"
# 本地版本戳：记录词库安装时官方的 updated_at 日期
DICT_STAMP = "wanxiang_dicts.ver"
# 用于判断本地词库是否等于官方版本的主词库文件（与 dicts.zip 内容逐字节一致）
DICT_SENTINEL = "dicts/jichu.dict.yaml"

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
# 方案 key -> release 打包文件名中的标识
# 官方 release 资产：base/lite/pure 直接对应；pro 是各辅助码版，默认取自然码(zrm)。
SCHEME_PACKAGE = {"base": "base", "lite": "lite", "pure": "pure", "pro": "zrm-fuzhu"}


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
            self.log(message)  # 无 GI 环境（如命令行）直接输出，避免递归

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

        # 语法模型独立于方案包发布：全量(0)与仅模型(4)都包含它
        want_model = cfg.scope in (0, 4)
        # 词库随方案包安装：全量(0)与仅词库(3)装完记录版本日期
        want_dict_stamp = cfg.scope in (0, 3)

        if cfg.custom_url:
            ok, message = self._install_custom_zip(cfg.custom_url)
            if want_dict_stamp and ok and not self.stopped():
                d_ok, d_msg = self._sync_dict_stamp()
                message += "；" + d_msg
            if want_model and ok and not self.stopped():
                m_ok, m_msg = self._install_model()
                message += "；" + m_msg
                ok = ok and m_ok
            return ok, message

        # 仅模型：无需下载方案包，直接取模型即可
        if cfg.source == "github" and cfg.scope == 4:
            return self._install_model()

        if cfg.source == "github":
            version, url = self._resolve_github()
        else:
            return False, "未知的更新源"

        if self.stopped():
            return False, "已停止"
        self._emit(f"最新版本: {version}")
        ok, message = self._install_zip(url)

        if want_dict_stamp and ok and not self.stopped():
            d_ok, d_msg = self._sync_dict_stamp()
            message += "；" + d_msg
        if want_model and ok and not self.stopped():
            m_ok, m_msg = self._install_model()
            message += "；" + m_msg
            ok = ok and m_ok
        return ok, message

    def _install_model(self) -> tuple[bool, str]:
        """单独下载语法模型到 Rime 用户目录根目录。

        模型约 366 MB，独立于方案 release 包，需单独获取；采用流式写入，
        避免把整包读进内存。已存在且非强制更新时跳过，避免重复下载。
        """
        cfg = self.config
        target = cfg.rime_dir / MODEL_FILENAME
        stamp = cfg.rime_dir / MODEL_STAMP

        # 查询官方版本；查不到时降级为“有文件就跳过”，不阻塞更新流程
        try:
            remote_ver, _ = self._model_remote_version()
        except Exception as exc:  # noqa: BLE001
            self._emit(f"模型版本查询失败（{exc}），改为按本地文件判断")
            remote_ver = ""
        local_ver = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""

        if target.exists() and not cfg.force:
            if remote_ver and local_ver == remote_ver:
                self._emit(f"语法模型已是最新版本（{remote_ver}），跳过")
                return True, f"语法模型已是最新版本，跳过: {MODEL_FILENAME}"
            if not remote_ver:
                self._emit(f"无法核对版本，模型已存在，跳过（勾选“强制更新”可重新下载）")
                return True, f"语法模型已存在，跳过: {MODEL_FILENAME}"
            self._emit(f"检测到模型有新版本（本地 {local_ver or '旧版'} → {remote_ver}），开始更新")

        self._emit(f"下载语法模型（约 366 MB）: {MODEL_FILENAME}")
        tmp = target.with_suffix(target.suffix + ".part")
        try:
            headers = {"User-Agent": "WanxiangGui/1.0"}
            if cfg.token and "github" in MODEL_URL:
                headers["Authorization"] = f"Bearer {cfg.token}"
            request = urllib.request.Request(MODEL_URL, headers=headers)
            if self.stopped():  # 连接前先检查，避免停止后仍卡在建立连接上
                tmp.unlink(missing_ok=True)
                return False, "已停止"
            total = 0
            with urllib.request.urlopen(request, timeout=300) as response, \
                    tmp.open("wb") as dst:
                while True:
                    if self.stopped():
                        dst.close()
                        tmp.unlink(missing_ok=True)
                        return False, "已停止"
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    total += len(chunk)
            tmp.replace(target)  # 下载完整后才原子替换旧文件
            # 记录版本戳：只有成功查询到官方版本时才写，避免写入空值
            if remote_ver:
                stamp.write_text(remote_ver, encoding="utf-8")
            self._emit(f"语法模型下载完成: {total / 1024 / 1024:.1f} MB")
            return True, f"语法模型已安装: {MODEL_FILENAME} ({total / 1024 / 1024:.1f} MB)"
        except Exception as exc:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            return False, f"语法模型下载失败: {exc}"

    def _model_remote_version(self) -> tuple[str, int]:
        """查询官方模型版本：返回 (updated_at 时间戳, 字节大小)。失败时抛出异常。"""
        headers = {"User-Agent": "WanxiangGui/1.0"}
        if self.config.token and "github" in MODEL_INFO_API:
            headers["Authorization"] = f"Bearer {self.config.token}"
        request = urllib.request.Request(MODEL_INFO_API, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        for asset in data.get("assets", []):
            if asset.get("name") == MODEL_FILENAME:
                return str(asset.get("updated_at", "")), int(asset.get("size", 0))
        return "", 0

    def _dict_remote_version(self) -> tuple[str, int]:
        """查询官方词库版本：返回 dicts.zip 的 (updated_at, size)。失败时抛异常。"""
        headers = {"User-Agent": "WanxiangGui/1.0"}
        if self.config.token and "github" in DICT_INFO_API:
            headers["Authorization"] = f"Bearer {self.config.token}"
        request = urllib.request.Request(DICT_INFO_API, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        for asset in data.get("assets", []):
            if asset.get("name") == DICT_ASSET:
                return str(asset.get("updated_at", "")), int(asset.get("size", 0))
        return "", 0

    @staticmethod
    def _local_dict_date(rime_dir: Path) -> str:
        """读取本地词库版本戳。存量词库没有戳时返回空串。"""
        stamp = rime_dir / DICT_STAMP
        return stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""

    @staticmethod
    def _sentinel_md5(rime_dir: Path) -> str:
        """本地主词库的 md5，用于和官方包比对判断是否同版。"""
        f = rime_dir / DICT_SENTINEL
        if not f.exists():
            return ""
        h = hashlib.md5()
        with f.open("rb") as src:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def _sync_dict_stamp(self) -> tuple[bool, str]:
        """安装词库后，把官方 dict-nightly 的更新日期写入本地版本戳。"""
        try:
            remote_ver, _ = self._dict_remote_version()
        except Exception as exc:  # noqa: BLE001
            return False, f"词库版本戳未更新（查询失败: {exc}）"
        if not remote_ver:
            return False, "词库版本戳未更新（官方无日期）"
        (self.config.rime_dir / DICT_STAMP).write_text(remote_ver, encoding="utf-8")
        self._emit(f"词库版本日期已记录: {remote_ver[:10]}")
        return True, f"词库版本 {remote_ver[:10]} 已记录"

    def _verify_and_stamp_dict(self, remote_ver: str) -> tuple[bool, str]:
        """存量词库无版本戳时，下载官方词库包比对主词库 md5；一致则写戳。

        返回 (是否与官方一致, 说明)。仅用于首次核对，之后读戳即可，不再下载。
        """
        try:
            headers = {"User-Agent": "WanxiangGui/1.0"}
            if self.config.token and "github" in DICT_URL:
                headers["Authorization"] = f"Bearer {self.config.token}"
            request = urllib.request.Request(DICT_URL, headers=headers)
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            remote_md5 = ""
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if DICT_SENTINEL in archive.namelist():
                    remote_md5 = hashlib.md5(archive.read(DICT_SENTINEL)).hexdigest()
            local_md5 = self._sentinel_md5(self.config.rime_dir)
            if remote_md5 and local_md5 == remote_md5:
                (self.config.rime_dir / DICT_STAMP).write_text(remote_ver, encoding="utf-8")
                return True, "与官方一致，已记录版本日期"
            return False, "本地词库与官方不同（可能是旧版或自定义词库）"
        except Exception as exc:  # noqa: BLE001
            return False, f"校验失败: {exc}"

    def _resolve_github(self) -> tuple[str, str]:
        data = json.loads(self._http_get(GITHUB_API))
        tag = data.get("tag_name", "unknown")
        package = SCHEME_PACKAGE.get(self.config.scheme, "base")
        return tag, GITHUB_RELEASE_ZIP.format(tag=tag, package=package)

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
            top.endswith((".yaml", ".txt", ".json", ".gram", ".dlm"))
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
        """只查询版本，不下载：同时检查方案版本与语法模型版本。"""
        lines = []
        try:
            if self.config.source == "github":
                tag, _ = self._resolve_github()
                version_file = self.config.rime_dir / "version.txt"
                local = version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "未知"
                lines.append(f"方案: 本地 {local} / 最新 {tag}")
            else:
                lines.append("方案: 自定义源不提供版本查询")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"方案检查失败: {exc}")

        try:
            remote_ver, _ = self._model_remote_version()
            target = self.config.rime_dir / MODEL_FILENAME
            stamp = self.config.rime_dir / MODEL_STAMP
            local_ver = stamp.read_text(encoding="utf-8").strip() if stamp.exists() else ""
            if not target.exists():
                lines.append("模型: 未安装（更新范围选“仅模型”或“全量”即可下载）")
            elif remote_ver and local_ver == remote_ver:
                lines.append(f"模型: 已是最新 ({remote_ver[:10]})")
            elif remote_ver:
                lines.append(f"模型: 有新版本 ({local_ver[:10] or '旧版'} → {remote_ver[:10]})，选“仅模型”更新")
            else:
                lines.append("模型: 已安装（无法核对版本）")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"模型检查失败: {exc}")

        try:
            remote_ver, _ = self._dict_remote_version()
            local_ver = self._local_dict_date(self.config.rime_dir)
            has_dict = (self.config.rime_dir / DICT_SENTINEL).exists()
            if not has_dict:
                lines.append("词库: 未安装")
            else:
                # 存量词库首次检查：无戳则下载官方包做 md5 校验，一致即写戳
                if not local_ver and remote_ver:
                    self._emit("词库版本戳缺失，正在与官方包校验（首次，约 29 MB）…")
                    same, note = self._verify_and_stamp_dict(remote_ver)
                    self._emit(f"词库校验: {note}")
                    if same:
                        local_ver = remote_ver
                if remote_ver and local_ver == remote_ver:
                    lines.append(f"词库: 已是最新 ({remote_ver[:10]})")
                elif remote_ver and local_ver:
                    lines.append(f"词库: 有新版本 ({local_ver[:10]} → {remote_ver[:10]})，选“仅词库”或“全量”更新")
                elif remote_ver:
                    lines.append(f"词库: 官方最新 {remote_ver[:10]}；本地为旧版或自定义词库（选“全量”更新）")
                else:
                    lines.append("词库: 已安装（无法核对版本）")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"词库检查失败: {exc}")

        return "\n".join(lines)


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
