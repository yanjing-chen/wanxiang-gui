"""第二页：界面与行为设置。

只暴露在 ibus-rime 下真正生效的选项：
候选数、横竖排、默认英文、模糊音、全拼/双拼方案、一键部署。
"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gtk  # noqa: E402

from lib import config, rime  # noqa: E402
from .widgets import (  # noqa: E402
    add_group,
    append_log,
    custom_row,
    dropdown,
    padded_box,
    row,
    show_toast,
    spin_range,
    switch_row,
    text_view,
)

FUZZY_OPTIONS = [
    ("模糊音 nl", "wanxiang_algebra:/模糊音_nl"),
    ("模糊音 ry", "wanxiang_algebra:/模糊音_ry"),
    ("模糊音 hf", "wanxiang_algebra:/模糊音_hf"),
    ("模糊音 rl", "wanxiang_algebra:/模糊音_rl"),
    ("模糊音 kg", "wanxiang_algebra:/模糊音_kg"),
    ("en/eng 不分", "wanxiang_algebra:/模糊音_en_eng"),
    ("in/ing 不分", "wanxiang_algebra:/模糊音_in_ing"),
    ("c/ch 不分", "wanxiang_algebra:/模糊音_c_ch"),
    ("z/zh 不分", "wanxiang_algebra:/模糊音_z_zh"),
]

# 名称必须与 wanxiang_algebra.yaml 里 base: 下的节点完全一致
SCHEME_OPTIONS = [
    ("全拼", "wanxiang_algebra:/base/全拼"),
    ("万象双拼", "wanxiang_algebra:/base/万象双拼"),
    ("自然码双拼", "wanxiang_algebra:/base/自然码"),
    ("小鹤双拼", "wanxiang_algebra:/base/小鹤双拼"),
    ("搜狗双拼", "wanxiang_algebra:/base/搜狗双拼"),
    ("微软双拼", "wanxiang_algebra:/base/微软双拼"),
    ("智能 ABC", "wanxiang_algebra:/base/智能ABC"),
    ("紫光双拼", "wanxiang_algebra:/base/紫光双拼"),
    ("拼音加加", "wanxiang_algebra:/base/拼音加加"),
    ("国标双拼", "wanxiang_algebra:/base/国标双拼"),
    ("乱序 17", "wanxiang_algebra:/base/乱序17"),
    ("蓝天双拼", "wanxiang_algebra:/base/蓝天双拼"),
    ("大牛双拼", "wanxiang_algebra:/base/大牛双拼"),
    ("首道双拼", "wanxiang_algebra:/base/首道双拼"),
]

FIXED_ALGEBRA = "wanxiang_algebra:/26jian"


class SettingsPage(Adw.PreferencesPage):
    def __init__(self, window: Adw.ApplicationWindow):
        super().__init__(title="界面与行为")
        self.window = window
        self.rime_dir = rime.detect_rime_dir()

        self._build_basic()
        self._build_algebra()
        self._build_actions()
        self._build_log()
        self.load()

    def _build_basic(self) -> None:
        group = add_group(self, "候选与布局", "这些设置在 GNOME + ibus-rime 下有效")

        size_row = row("每页候选数", "最多 6：数字键 7–0 被万象用作声调编码，不能用于选字")
        self.page_size = spin_range(1, 6, 6)
        self.page_size.set_valign(Gtk.Align.CENTER)
        size_row.add_suffix(self.page_size)
        group.add(size_row)

        self.horizontal = switch_row("候选横排", "关闭则改为竖排显示")
        group.add(self.horizontal)

        self.default_english = switch_row("开机默认英文", "按 Shift 切换到中文")
        group.add(self.default_english)

    def _build_algebra(self) -> None:
        group = add_group(self, "拼音方案", "全拼或双拼，决定你敲的键怎么转成拼音")

        scheme_row = row("输入方案", "全拼 / 双拼")
        self.scheme_dropdown = dropdown([label for label, _ in SCHEME_OPTIONS], 0)
        self.scheme_dropdown.set_valign(Gtk.Align.CENTER)
        scheme_row.add_suffix(self.scheme_dropdown)
        group.add(scheme_row)

        # 模糊音：三列复选框
        box = padded_box(spacing=6)
        box.append(Gtk.Label(label="模糊音（按需勾选）", xalign=0))
        grid = Gtk.Grid()
        grid.set_column_spacing(18)
        grid.set_row_spacing(6)
        self.fuzzy_checks: dict[str, Gtk.CheckButton] = {}
        for index, (display_name, _) in enumerate(FUZZY_OPTIONS):
            check = Gtk.CheckButton(label=display_name)
            self.fuzzy_checks[display_name] = check
            grid.attach(check, index % 3, index // 3, 1, 1)
        box.append(grid)
        group.add(custom_row(box))

    def _build_actions(self) -> None:
        group = add_group(self, "应用更改", "修改只有部署后才生效")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_halign(Gtk.Align.START)
        save_btn = Gtk.Button(label="保存设置")
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save)
        deploy_btn = Gtk.Button(label="仅重新部署")
        deploy_btn.connect("clicked", self._on_deploy)
        reload_btn = Gtk.Button(label="读取当前配置")
        reload_btn.connect("clicked", self._on_reload)
        box.append(save_btn)
        box.append(deploy_btn)
        box.append(reload_btn)

        action_box = padded_box(spacing=0)
        action_box.append(box)
        group.add(custom_row(action_box))

    def _build_log(self) -> None:
        group = add_group(self, "操作日志", "")
        scrolled, self.log_view = text_view(120)
        box = padded_box(spacing=0)
        box.append(scrolled)
        group.add(custom_row(box))

    def load(self) -> None:
        custom = self.rime_dir / "wanxiang.custom.yaml"
        ibus_custom = self.rime_dir / "ibus_rime.custom.yaml"

        self.page_size.set_value(int(config.get_scalar(custom, "menu/page_size", "6")))
        self.horizontal.set_active(config.get_bool(ibus_custom, "style/horizontal", True))
        self.default_english.set_active(
            config.get_scalar(custom, "switches/@0/reset", "1") == "1"
        )

        enabled = config.get_algebra_options(custom)
        enabled_keys = [key for key, is_on in enabled if is_on]
        selected = 0
        for index, (_, key) in enumerate(SCHEME_OPTIONS):
            if key in enabled_keys:
                selected = index
                break
        self.scheme_dropdown.set_selected(selected)
        for display_name, key in FUZZY_OPTIONS:
            self.fuzzy_checks[display_name].set_active(key in enabled_keys)

        self._log(f"已读取配置: {self.rime_dir}")

    def _log(self, message: str) -> None:
        append_log(self.log_view, message)

    def _collect_algebra(self) -> list[str]:
        enabled: list[str] = []
        selected = self.scheme_dropdown.get_selected()
        if 0 <= selected < len(SCHEME_OPTIONS):
            enabled.append(SCHEME_OPTIONS[selected][1])
        for display_name, key in FUZZY_OPTIONS:
            if self.fuzzy_checks[display_name].get_active():
                enabled.append(key)
        enabled.append(FIXED_ALGEBRA)
        return enabled

    def _on_save(self, _button) -> None:
        custom = self.rime_dir / "wanxiang.custom.yaml"
        ibus_custom = self.rime_dir / "ibus_rime.custom.yaml"

        rime.backup_file(custom)
        if ibus_custom.exists():
            rime.backup_file(ibus_custom)

        config.set_scalar(custom, "menu/page_size", str(int(self.page_size.get_value())))
        config.set_scalar(custom, "switches/@0/reset", "1" if self.default_english.get_active() else "0")
        config.set_bool(ibus_custom, "style/horizontal", self.horizontal.get_active())
        config.set_algebra_options(custom, self._collect_algebra())

        self._log("设置已写入 custom.yaml")
        rime.deploy(self.rime_dir, self._log)
        show_toast(self.window, "设置已保存并部署")

    def _on_deploy(self, _button) -> None:
        rime.deploy(self.rime_dir, self._log)
        show_toast(self.window, "已触发重新部署")

    def _on_reload(self, _button) -> None:
        self.load()
        show_toast(self.window, "已重新读取配置")
