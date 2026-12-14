#!/bin/bash
# 万象拼音简化设置工具启动脚本
# 首次运行会自动安装桌面启动器和图标到 ~/.local
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

# ---------- 安装桌面启动器与图标（幂等，每次运行都同步最新版本）----------
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS_DIR="$DATA_DIR/applications"
ICONS_DIR="$DATA_DIR/icons/hicolor"

mkdir -p "$APPS_DIR"
for size in 16 32 48 64 128; do
    mkdir -p "$ICONS_DIR/${size}x${size}/apps"
    cp -f "$APP_DIR/wanxiang-keyboard-${size}.png" \
          "$ICONS_DIR/${size}x${size}/apps/wanxiang-gui.png"
done

cat > "$APPS_DIR/wanxiang-gui.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=万象拼音简化设置工具
Comment=ibus-rime 万象拼音的图形化设置与词库管理
Exec=/usr/bin/python3 "$APP_DIR/wanxiang-gui.py"
Icon=wanxiang-gui
Terminal=false
Categories=Utility;Settings;
StartupWMClass=wanxiang-gui
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
fi

# ---------- 启动应用 ----------
exec /usr/bin/python3 wanxiang-gui.py "$@"
