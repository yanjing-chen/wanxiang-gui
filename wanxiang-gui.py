#!/usr/bin/python3
"""万象拼音设置工具 — GNOME 风格。

ibus-rime + 万象拼音的图形化设置与词库管理界面。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 保证从任意目录启动都能找到 lib / ui
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, Gtk  # noqa: E402

from ui.page_dicts import DictsPage  # noqa: E402
from ui.page_settings import SettingsPage  # noqa: E402
from ui.page_update import UpdatePage  # noqa: E402
from ui.widgets import show_toast  # noqa: E402

APP_ID = "com.wanxiang.rime.settings"


class WanxiangApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.connect("activate", self.on_activate)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])

    def on_activate(self, app: Adw.Application) -> None:
        window = MainWindow(app)
        window.present()


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title="万象拼音设置工具")
        self.set_default_size(920, 760)

        # ToastOverlay 必须作为窗口根容器，页面才能显示提示条
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        toolbar = Adw.ToolbarView()
        self.toast_overlay.set_child(toolbar)

        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        menu = Gio.Menu()
        menu.append("关于", "app.about")
        menu.append("退出", "app.quit")
        menu_button = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu_button.set_menu_model(menu)
        header.pack_end(menu_button)

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        app.add_action(about_action)

        self.stack = Adw.ViewStack()
        self.stack.set_transition_duration(200)
        toolbar.set_content(self.stack)

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self.stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        self.update_page = UpdatePage(self)
        self.settings_page = SettingsPage(self)
        self.dicts_page = DictsPage(self)

        self.stack.add_titled(self.update_page, "update", "在线更新与部署").set_icon_name("software-update-available-symbolic")
        self.stack.add_titled(self.settings_page, "settings", "界面与行为").set_icon_name("preferences-system-symbolic")
        self.stack.add_titled(self.dicts_page, "dicts", "词库管理").set_icon_name("accessories-dictionary-symbolic")

    def _on_about(self, *_args) -> None:
        dialog = Adw.AboutWindow.new()
        dialog.set_transient_for(self)
        dialog.set_application_name("万象拼音设置工具")
        dialog.set_version("1.0.0")
        dialog.set_developer_name("自用工具")
        dialog.set_comments("ibus-rime + 万象拼音的 GNOME 风格设置界面")
        dialog.set_website("https://github.com/amzxyz/rime_wanxiang")
        dialog.add_credit_section("上游项目", ["万象拼音 amzxyz", "Rime 团队"])
        dialog.present()


def main() -> int:
    app = WanxiangApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
