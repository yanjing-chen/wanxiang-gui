"""第一页：在线更新与部署（保留原万象工具全部功能）。"""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lib import rime, updater  # noqa: E402
from .widgets import (  # noqa: E402
    add_group,
    append_log,
    button_row,
    clear_log,
    custom_row,
    dropdown,
    padded_box,
    row,
    show_toast,
    switch_row,
    text_view,
)


class UpdatePage(Adw.PreferencesPage):
    def __init__(self, window: Adw.ApplicationWindow):
        super().__init__(title="在线更新与部署")
        self.window = window
        self.rime_dir = rime.detect_rime_dir()
        self.worker: updater.UpdateWorker | None = None

        self._build_source_section()
        self._build_config_section()
        self._build_safety_section()
        self._build_actions()
        self._build_log()

    # ---------- 来源与范围 ----------
    def _build_source_section(self) -> None:
        group = add_group(self, "更新来源", "选择从哪里获取万象方案、词库与模型")

        source_row = row("来源", "官方发布或个人仓库")
        self.source_dropdown = dropdown(["万象更新", "使用我的仓库（ZIP 直链）"])
        self.source_dropdown.set_valign(Gtk.Align.CENTER)
        source_row.add_suffix(self.source_dropdown)
        self.source_dropdown.connect("notify::selected", self._on_source_changed)
        group.add(source_row)

        url_row = row("ZIP 直链", "自定义仓库下载地址")
        self.custom_url_entry = Gtk.Entry()
        self.custom_url_entry.set_placeholder_text("https://example.com/wanxiang.zip")
        self.custom_url_entry.set_sensitive(False)
        self.custom_url_entry.set_hexpand(True)
        self.custom_url_entry.set_valign(Gtk.Align.CENTER)
        url_row.add_suffix(self.custom_url_entry)
        group.add(url_row)

        scope_row = row("更新范围", "只更新需要的部分")
        self.scope_dropdown = dropdown(updater.SCOPE_LABELS)
        self.scope_dropdown.set_valign(Gtk.Align.CENTER)
        scope_row.add_suffix(self.scope_dropdown)
        group.add(scope_row)

        scheme_row = row("方案版本", "Base 适合大多数用户")
        self.scheme_dropdown = dropdown(updater.SCHEME_LABELS, 1)
        self.scheme_dropdown.set_valign(Gtk.Align.CENTER)
        scheme_row.add_suffix(self.scheme_dropdown)
        group.add(scheme_row)

        # 附加词库：两列复选框
        extras_box = padded_box(spacing=6)
        extras_box.append(Gtk.Label(label="附加词库", xalign=0))
        grid = Gtk.Grid()
        grid.set_column_spacing(24)
        grid.set_row_spacing(6)
        self.extra_checks: dict[str, Gtk.CheckButton] = {}
        for index, display_name in enumerate(updater.EXTRA_DICTS):
            check = Gtk.CheckButton(label=display_name)
            self.extra_checks[display_name] = check
            grid.attach(check, index % 2, index // 2, 1, 1)
        extras_box.append(grid)
        group.add(custom_row(extras_box))

        group.add(button_row(
            "附加词库配置", "按上面的勾选启用词库",
            "刷新列表", self._on_refresh_extras,
        ))

    def _build_config_section(self) -> None:
        group = add_group(self, "配置", "Rime 目录与访问令牌")

        dir_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.dir_entry = Gtk.Entry()
        self.dir_entry.set_text(str(self.rime_dir))
        self.dir_entry.set_hexpand(True)
        self.dir_entry.set_valign(Gtk.Align.CENTER)
        dir_box.append(self.dir_entry)
        for label, handler in [("选择", self._on_choose_dir), ("重置", self._on_reset_dir)]:
            button = Gtk.Button(label=label)
            button.set_valign(Gtk.Align.CENTER)
            button.connect("clicked", handler)
            dir_box.append(button)
        dir_row = Adw.ActionRow(title="Rime 目录", subtitle="当前: " + str(self.rime_dir))
        dir_row.add_suffix(dir_box)
        group.add(dir_row)

        lock_row = row("锁定地址", "防止自动探测覆盖")
        self.lock_switch = Gtk.Switch()
        self.lock_switch.set_valign(Gtk.Align.CENTER)
        lock_row.add_suffix(self.lock_switch)
        group.add(lock_row)

        self.check_version_btn = button_row(
            "版本", "查询本地与最新版本（方案/词库/模型）", "检查更新", self._on_check_version,
        )
        group.add(self.check_version_btn)

        token_row = row("GitHub Token", "可选，用于突破 API 限流")
        self.token_entry = Gtk.Entry()
        self.token_entry.set_placeholder_text("留空即可")
        self.token_entry.set_visibility(False)
        self.token_entry.set_hexpand(True)
        self.token_entry.set_valign(Gtk.Align.CENTER)
        token_row.add_suffix(self.token_entry)
        group.add(token_row)

    def _build_safety_section(self) -> None:
        group = add_group(self, "白名单与安全", "更新时保护你的自定义配置")

        self.clear_build = switch_row(
            "部署前清空 build 目录", "解决配置不生效或缓存损坏",
        )
        group.add(self.clear_build)
        self.clean_whitelist = switch_row(
            "更新前清理非白名单文件", "慎用：会删除不在白名单中的文件",
        )
        group.add(self.clean_whitelist)

        wl_box = padded_box(spacing=8)
        wl_box.append(Gtk.Label(label="白名单正则（每行一条）", xalign=0))
        self.whitelist_view = Gtk.TextView()
        self.whitelist_view.set_editable(True)
        self.whitelist_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.whitelist_view.add_css_class("monospace")
        self.whitelist_view.get_buffer().set_text("\n".join(updater.DEFAULT_WHITELIST))
        wl_scroll = Gtk.ScrolledWindow()
        wl_scroll.set_min_content_height(110)
        wl_scroll.set_child(self.whitelist_view)
        wl_box.append(wl_scroll)
        group.add(custom_row(wl_box))

    def _build_actions(self) -> None:
        group = add_group(self, "执行更新", "")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.START)
        self.start_btn = Gtk.Button(label="开始更新")
        self.start_btn.add_css_class("suggested-action")
        self.start_btn.connect("clicked", lambda _: self._start_update(force=False))
        self.force_btn = Gtk.Button(label="强制更新")
        self.force_btn.connect("clicked", lambda _: self._start_update(force=True))
        self.stop_btn = Gtk.Button(label="停止")
        self.stop_btn.set_sensitive(False)
        self.stop_btn.connect("clicked", self._on_stop)
        deploy_btn = Gtk.Button(label="重新部署")
        deploy_btn.connect("clicked", self._on_deploy)
        box.append(self.start_btn)
        box.append(self.force_btn)
        box.append(self.stop_btn)
        box.append(deploy_btn)

        action_box = padded_box(spacing=0)
        action_box.append(box)
        group.add(custom_row(action_box))

    def _build_log(self) -> None:
        group = add_group(self, "运行日志", "更新过程的详细信息")
        scrolled, self.log_view = text_view(170)
        box = padded_box(spacing=0)
        box.append(scrolled)
        group.add(custom_row(box))
        self._log("就绪。选择更新范围后点击“开始更新”。")

    # ---------- 事件处理 ----------
    def _log(self, message: str) -> None:
        append_log(self.log_view, message)

    def _on_source_changed(self, *_args) -> None:
        self.custom_url_entry.set_sensitive(self.source_dropdown.get_selected() == 1)

    def _on_refresh_extras(self, _button) -> None:
        updater.enable_extra_dicts(
            self.rime_dir,
            [name for name, check in self.extra_checks.items() if check.get_active()],
            self._log,
        )
        show_toast(self.window, "附加词库配置已更新")

    def _on_choose_dir(self, _button) -> None:
        dialog = Gtk.FileDialog.new()
        dialog.set_title("选择 Rime 用户目录")
        dialog.select_folder(self.window, None, self._on_dir_chosen)

    def _on_dir_chosen(self, dialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except Exception:
            return
        if folder:
            path = folder.get_path()
            self.dir_entry.set_text(path)
            self.rime_dir = Path(path)
            valid, message = rime.validate_rime_dir(self.rime_dir)
            self._log(f"Rime 目录: {path} — {message}")

    def _on_reset_dir(self, _button) -> None:
        self.rime_dir = rime.detect_rime_dir()
        self.dir_entry.set_text(str(self.rime_dir))
        self._log(f"已重置为自动探测: {self.rime_dir}")

    def _on_check_version(self, _button) -> None:
        config = self._make_config()
        checker = updater.UpdateWorker(config, self._log, lambda *_: None)
        self._log("正在检查版本（方案 / 词库 / 模型）…")
        self.check_version_btn.set_sensitive(False)

        def run():
            try:
                result = checker.check_version()
            except Exception as exc:  # noqa: BLE001
                result = f"检查失败: {exc}"

            def on_main():
                self._log(result)
                self.check_version_btn.set_sensitive(True)
                show_toast(self.window, "版本检查完成，详见日志")

            GLib.idle_add(on_main)

        threading.Thread(target=run, daemon=True).start()

    def _make_config(self) -> updater.UpdateConfig:
        buffer = self.whitelist_view.get_buffer()
        whitelist_text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        extras = [name for name, check in self.extra_checks.items() if check.get_active()]
        return updater.UpdateConfig(
            rime_dir=Path(self.dir_entry.get_text().strip()),
            source="custom" if self.source_dropdown.get_selected() == 1 else "github",
            custom_url=self.custom_url_entry.get_text().strip(),
            scope=self.scope_dropdown.get_selected(),
            scheme=updater.SCHEME_KEYS[min(self.scheme_dropdown.get_selected(), 3)],
            extras=extras,
            token=self.token_entry.get_text().strip(),
            clear_build=self.clear_build.get_active(),
            clean_whitelist=self.clean_whitelist.get_active(),
            whitelist=[line.strip() for line in whitelist_text.splitlines() if line.strip()],
        )

    def _start_update(self, force: bool) -> None:
        if self.worker and self.worker.is_alive():
            show_toast(self.window, "更新正在进行中")
            return
        config = self._make_config()
        config.force = force
        clear_log(self.log_view)
        self._log("开始更新…")

        self.start_btn.set_sensitive(False)
        self.force_btn.set_sensitive(False)
        self.stop_btn.set_sensitive(True)

        def done(ok: bool, message: str) -> None:
            # 回调来自后台线程，UI 操作必须切回主线程
            def on_main_thread():
                self._log(message)
                self.start_btn.set_sensitive(True)
                self.force_btn.set_sensitive(True)
                self.stop_btn.set_sensitive(False)
                show_toast(self.window, message)
            GLib.idle_add(on_main_thread)

        self.worker = updater.UpdateWorker(config, self._log, done)
        self.worker.start()

    def _on_stop(self, _button) -> None:
        if self.worker:
            self.worker.stop()
            self.stop_btn.set_sensitive(False)

    def _on_deploy(self, _button) -> None:
        self._log("手动触发重新部署…")
        rime.deploy(self.rime_dir, self._log)
        show_toast(self.window, "已触发重新部署")
