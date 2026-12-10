#!/bin/bash
# 幽灵显示器开关：让 HDMI 口假装接了一台 2880x1920@60 的屏（运行时生效，重启即恢复）
# 用法: ghost.sh on|off|hdmi      需要 sudo
set -e
CONN=card1-HDMI-A-1
HERE="$(cd "$(dirname "$0")" && pwd)"
RULE=/run/udev/rules.d/99-padscreen-hotplug.rules
hotplug() {  # 强制状态不会发热插拔事件，手动补一个；udev 规则把 SYNTH_ARG_HOTPLUG 转成 GNOME 认的 HOTPLUG
  if [ ! -f $RULE ]; then
    mkdir -p /run/udev/rules.d
    echo 'ACTION=="change", SUBSYSTEM=="drm", ENV{SYNTH_ARG_HOTPLUG}=="1", ENV{HOTPLUG}="1"' > $RULE
    udevadm control --reload
  fi
  echo "change $(cat /proc/sys/kernel/random/uuid) HOTPLUG=1" > /sys/class/drm/card1/uevent
}
case "$1" in
on)
  mkdir -p /usr/lib/firmware/edid
  cmp -s "$HERE/padscreen-edid.bin" /usr/lib/firmware/edid/padscreen.bin || cp "$HERE/padscreen-edid.bin" /usr/lib/firmware/edid/padscreen.bin
  echo "HDMI-A-1:edid/padscreen.bin" > /sys/module/drm/parameters/edid_firmware
  echo on > /sys/class/drm/$CONN/status
  hotplug ;;
off)
  # amdgpu 被强制连接过后会记住模拟屏，交回 detect 仍报"已连接"，所以这里保持强制断开。
  # 之后要接真 HDMI 显示器：ghost.sh hdmi（或重启）
  echo "" > /sys/module/drm/parameters/edid_firmware
  echo off > /sys/class/drm/$CONN/status
  hotplug ;;   # /run 里的 udev 规则留着（无害，重启即消失），删早了事件会丢
hdmi)  # 交回自动检测，给真 HDMI 显示器用（先插好线再运行）
  echo "" > /sys/module/drm/parameters/edid_firmware
  echo detect > /sys/class/drm/$CONN/status
  hotplug ;;
*) echo "用法: $0 on|off|hdmi"; exit 1 ;;
esac
