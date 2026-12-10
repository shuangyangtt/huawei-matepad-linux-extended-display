#!/bin/bash
# 安装平板副屏：电脑端开关命令 + 菜单入口；平板 USB 连着时顺便编译安装平板 App
set -e
cd "$(dirname "$0")"
install -Dm755 host/padscreen-launcher.sh ~/.local/bin/padscreen
install -Dm644 host/padscreen.desktop ~/.local/share/applications/padscreen.desktop
install -Dm644 icon.svg ~/.local/share/icons/hicolor/scalable/apps/padscreen.svg
if adb get-state >/dev/null 2>&1; then
  ./gradlew -q assembleRelease
  adb install -r app/build/outputs/apk/release/app-release.apk
fi
echo "完成：菜单里点「平板副屏」或运行 padscreen"
