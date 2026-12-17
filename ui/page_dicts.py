"""第三页：词库管理。

词库导入（搜狗 txt / Rime dict.yaml）、已挂载列表、自定义短语、备份恢复。
"""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, GObject, Gtk  # noqa: E402

from lib import dicts, rime  # noqa: E402
from .widgets import (  # noqa: E402
    add_group,
    append_log,
    custom_row,
    padded_box,
    row,
    show_error,
    show_toast,
    spin_range,
    text_view,
)


class DictItem(GObject.Object):
    def __init__(self, name: str, count: int, mounted: bool):
        super().__init__()
        self.name = name
        self.count = count
        self.mounted = mounted


class DictsPage(Adw.PreferencesPage):
    def __init__(self, window: Adw.ApplicationWindow):
        super().__init__(title="词库管理")
        self.window = window
        self.rime_dir = rime.detect_rime_dir()

        self._build_import()
        self._build_list()
        self._build_phrase()
        self._build_backup()
        self._build_log()
        self.refresh_list()

    def _build_import(self) -> None:
        group = add_group(self, "导入词库", "支持搜狗 txt（自动补声调）和 Rime dict.yaml")

        weight_row = row("新词权重", "100 偏低，1000 会让词条更靠前")
        self.weight_spin = spin_range(1, 10000, 100)
        self.weight_spin.set_valign(Gtk.Align.CENTER)
        weight_row.add_suffix(self.weight_spin)
        group.add(weight_row)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.START)
        import_btn = Gtk.Button(label="选择文件并导入")
        import_btn.add_css_class("suggested-action")
        import_btn.connect("clicked", self._on_import)
        box.append(import_btn)
        action_box = padded_box(spacing=0)
        action_box.append(box)
        group.add(custom_row(action_box))

    def _build_list(self) -> None:
        group = add_group(self, "已挂载词库", "用开关控制是否挂载到万象拼音")

        self.store = Gio.ListStore.new(DictItem)
        self.list_box = Gtk.ListBox()
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list_box.set_show_separators(True)
        self.list_box.add_css_class("boxed-list")
        self.list_box.bind_model(self.store, self._create_dict_row)

        box = padded_box(spacing=8)
        box.append(self.list_box)
        group.add(custom_row(box))

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.set_halign(Gtk.Align.START)
        refresh_btn = Gtk.Button(label="刷新列表")
        refresh_btn.connect("clicked", lambda _: self.refresh_list())
        deploy_btn = Gtk.Button(label="保存并部署")
        deploy_btn.add_css_class("suggested-action")
        deploy_btn.connect("clicked", self._on_deploy)
        btn_box.append(refresh_btn)
        btn_box.append(deploy_btn)
        action_box = padded_box(spacing=0)
        action_box.append(btn_box)
        group.add(custom_row(action_box))

    def _build_phrase(self) -> None:
        group = add_group(self, "自定义短语", "编辑 custom_phrase.dict.yaml")

        self.phrase_view = Gtk.TextView()
        self.phrase_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.phrase_view.add_css_class("monospace")
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(110)
        scroll.set_child(self.phrase_view)

        box = padded_box(spacing=8)
        box.append(scroll)
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        load_btn = Gtk.Button(label="读取")
        load_btn.connect("clicked", self._on_phrase_load)
        save_btn = Gtk.Button(label="保存")
        save_btn.connect("clicked", self._on_phrase_save)
        btn_box.append(load_btn)
        btn_box.append(save_btn)
        box.append(btn_box)
        group.add(custom_row(box))
        self._on_phrase_load(None)

    def _build_backup(self) -> None:
        group = add_group(self, "备份与恢复", "打包自定义配置、词库和用户词频")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.START)
        backup_btn = Gtk.Button(label="立即备份")
        backup_btn.connect("clicked", self._on_backup)
        box.append(backup_btn)
        action_box = padded_box(spacing=0)
        action_box.append(box)
        group.add(custom_row(action_box))

    def _build_log(self) -> None:
        group = add_group(self, "操作日志", "")
        scrolled, self.log_view = text_view(120)
        box = padded_box(spacing=0)
        box.append(scrolled)
        group.add(custom_row(box))

    # ---------- 列表 ----------
    def refresh_list(self) -> None:
        self.store.remove_all()
        for name, count, mounted in dicts.list_custom_dicts(self.rime_dir):
            self.store.append(DictItem(name, count, mounted))
        self._log(f"已加载 {len(self.store)} 个自定义词库")

    def _create_dict_row(self, item: DictItem) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(12)
        box.set_margin_end(12)

        label = Gtk.Label(label=f"{item.name}  （{item.count} 条）", xalign=0)
        label.set_hexpand(True)
        box.append(label)

        switch = Gtk.Switch()
        switch.set_active(item.mounted)
        switch.set_valign(Gtk.Align.CENTER)
        switch.connect("notify::active", self._on_toggle_mount, item)
        box.append(switch)
        return box

    def _on_toggle_mount(self, switch, _param, item: DictItem) -> None:
        enabled = switch.get_active()
        if enabled:
            dicts.mount_dict(self.rime_dir, item.name, self._log)
        else:
            dicts.unmount_dict(self.rime_dir, item.name, self._log)
        item.mounted = enabled

    # ---------- 事件 ----------
    def _log(self, message: str) -> None:
        append_log(self.log_view, message)

    def _on_import(self, _button) -> None:
        dialog = Gtk.FileDialog.new()
        dialog.set_title("选择词库文件")
        store = Gio.ListStore.new(Gtk.FileFilter)
        filt = Gtk.FileFilter()
        filt.set_name("词库文件")
        filt.add_pattern("*.txt")
        filt.add_pattern("*.yaml")
        store.append(filt)
        dialog.set_filters(store)
        dialog.open(self.window, None, self._on_file_chosen)

    def _on_file_chosen(self, dialog, result) -> None:
        try:
            file = dialog.open_finish(result)
        except Exception:
            return
        if not file:
            return
        source = Path(file.get_path())
        self._log(f"开始导入: {source}")

        result_obj = dicts.import_dictionary(
            source, self.rime_dir, self._log,
            weight=int(self.weight_spin.get_value()),
        )
        if not result_obj.success:
            show_error(self.window, "导入失败", result_obj.message)
            self._log(result_obj.message)
            return

        # 必须与 import_dictionary 写入文件时使用的名字一致，否则挂载名和
        # 磁盘上的 <name>.dict.yaml 对不上，部署时报 "neither pack source
        # file ... nor a prebuilt table exists"。用同一函数推导，避免
        # sogou.wanxiang.dict.yaml 被误挂载成 sogou.wanxiang.dict。
        name = dicts.safe_dict_name(source.name)
        dicts.mount_dict(self.rime_dir, name, self._log)
        self.refresh_list()
        show_toast(self.window, f"已导入并挂载: {name}")

        if result_obj.skipped:
            self._log(f"跳过 {result_obj.skipped} 条，失败样例：")
            for line in result_obj.failures[:5]:
                self._log(f"  {line}")

    def _on_deploy(self, _button) -> None:
        rime.deploy(self.rime_dir, self._log)
        show_toast(self.window, "已触发重新部署")

    def _on_phrase_load(self, _button) -> None:
        path = self.rime_dir / "custom_phrase.dict.yaml"
        text = path.read_text(encoding="utf-8") if path.exists() else "# 文件不存在，保存后将创建\n"
        self.phrase_view.get_buffer().set_text(text)

    def _on_phrase_save(self, _button) -> None:
        path = self.rime_dir / "custom_phrase.dict.yaml"
        rime.backup_file(path)
        buffer = self.phrase_view.get_buffer()
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        path.write_text(text, encoding="utf-8")
        self._log(f"已保存: {path}")
        show_toast(self.window, "自定义短语已保存")

    def _on_backup(self, _button) -> None:
        dest = rime.backup_user_configs(self.rime_dir)
        self._log(f"备份已创建: {dest}")
        show_toast(self.window, f"备份已创建: {dest.name}")
