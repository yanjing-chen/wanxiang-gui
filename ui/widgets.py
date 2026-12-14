"""通用 UI 组件与帮助函数。"""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, Gtk  # noqa: E402


def add_group(parent, title: str, description: str = "") -> Adw.PreferencesGroup:
    group = Adw.PreferencesGroup(title=title, description=description)
    parent.add(group)
    return group


def custom_row(child: Gtk.Widget) -> Adw.PreferencesRow:
    """把任意控件包成规范的 PreferencesRow，避免布局错乱。"""
    row = Adw.PreferencesRow()
    row.set_activatable(False)
    row.set_selectable(False)
    row.set_child(child)
    return row


def padded_box(spacing: int = 8) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.set_margin_top(12)
    box.set_margin_bottom(12)
    box.set_margin_start(12)
    box.set_margin_end(12)
    return box


def button_row(title: str, subtitle: str, label: str, callback, suggested: bool = False) -> Adw.ActionRow:
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    button = Gtk.Button(label=label)
    if suggested:
        button.add_css_class("suggested-action")
    button.set_valign(Gtk.Align.CENTER)
    button.connect("clicked", callback)
    row.add_suffix(button)
    return row


def row(title: str, subtitle: str = "") -> Adw.ActionRow:
    return Adw.ActionRow(title=title, subtitle=subtitle)


def switch_row(title: str, subtitle: str, active: bool = False) -> Adw.SwitchRow:
    return Adw.SwitchRow(title=title, subtitle=subtitle, active=active)


def dropdown(options: list[str], selected: int = 0) -> Gtk.DropDown:
    model = Gtk.StringList.new(options)
    widget = Gtk.DropDown(model=model)
    widget.set_selected(selected)
    return widget


def dropdown_text(widget: Gtk.DropDown) -> str:
    item = widget.get_selected_item()
    return item.get_string() if item else ""


def spin_range(minimum: int, maximum: int, value: int) -> Gtk.SpinButton:
    adjustment = Gtk.Adjustment.new(value, minimum, maximum, 1, 10, 0)
    return Gtk.SpinButton.new(adjustment, 1, 0)


def text_view(height: int = 160, monospace: bool = True) -> tuple[Gtk.ScrolledWindow, Gtk.TextView]:
    view = Gtk.TextView()
    view.set_editable(False)
    view.set_cursor_visible(False)
    view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    if monospace:
        view.add_css_class("monospace")
    scrolled = Gtk.ScrolledWindow()
    scrolled.set_min_content_height(height)
    scrolled.set_child(view)
    return scrolled, view


def append_log(view: Gtk.TextView, message: str) -> None:
    buffer = view.get_buffer()
    end = buffer.get_end_iter()
    buffer.insert(end, f"{message}\n")
    mark = buffer.get_insert()
    buffer.move_mark(mark, buffer.get_end_iter())
    view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)


def clear_log(view: Gtk.TextView) -> None:
    buffer = view.get_buffer()
    buffer.set_text("")


def show_toast(window: Adw.ApplicationWindow, message: str) -> None:
    toast = Adw.Toast.new(message)
    toast.set_timeout(3)
    # add_toast 属于 Adw.ToastOverlay，不是 ApplicationWindow
    overlay = getattr(window, "toast_overlay", None)
    if overlay is not None:
        overlay.add_toast(toast)


def show_error(parent: Gtk.Window, title: str, message: str) -> None:
    dialog = Adw.MessageDialog.new(parent)
    dialog.set_heading(title)
    dialog.set_body(message)
    dialog.add_response("ok", "确定")
    dialog.set_default_response("ok")
    dialog.present()


def show_confirm(
    parent: Gtk.Window,
    title: str,
    message: str,
    confirm_label: str = "确定",
) -> None:
    """显示确认对话框，调用方连接 response 信号处理后续动作。"""
    dialog = Adw.MessageDialog.new(parent)
    dialog.set_heading(title)
    dialog.set_body(message)
    dialog.add_response("cancel", "取消")
    dialog.add_response("confirm", confirm_label)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")
    dialog.present()
    return dialog


def open_file_dialog(
    parent: Gtk.Window,
    title: str,
    patterns: list[str] | None = None,
    callback=None,
) -> None:
    """GTK4 文件选择器。"""
    dialog = Gtk.FileDialog.new()
    dialog.set_title(title)
    if patterns:
        store = Gio.ListStore.new(Gtk.FileFilter)  # type: ignore[name-defined]
        for pattern, name in patterns:
            filt = Gtk.FileFilter()
            filt.set_name(name)
            filt.add_pattern(pattern)
            store.append(filt)
        dialog.set_filters(store)
    dialog.open(parent, None, callback)
