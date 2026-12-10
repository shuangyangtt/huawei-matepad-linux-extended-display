#!/bin/bash
# 幽灵显示器开关：让一个空闲的 HDMI 口假装接了一台 2880x1920@90 的屏（运行时生效，重启即恢复）
#   ghost.sh on     成功后最后一行输出 GNOME 里的显示器名（如 HDMI-1）
#   ghost.sh off    关掉（保持强制断开，见下）
#   ghost.sh hdmi   交回自动检测，给真 HDMI 显示器用（先插线）
# 需要 root。系统安装时由 pkexec 调用（polkit 规则见 packaging/），源码运行时用 sudo。
# 可用 PADSCREEN_CONNECTOR=card1-HDMI-A-1 指定接口。
set -e
STATE=/run/padscreen.connector
RULE=/run/udev/rules.d/99-padscreen-hotplug.rules
HERE="$(cd "$(dirname "$0")" && pwd)"
FW_NAME=edid/padscreen.bin

hotplug() {  # 强制状态不会发热插拔事件，手动补一个；udev 规则把 SYNTH_ARG_HOTPLUG 转成 GNOME 认的 HOTPLUG
  if [ ! -f /usr/lib/udev/rules.d/99-padscreen-hotplug.rules ] && [ ! -f $RULE ]; then
    mkdir -p /run/udev/rules.d
    echo 'ACTION=="change", SUBSYSTEM=="drm", ENV{SYNTH_ARG_HOTPLUG}=="1", ENV{HOTPLUG}="1"' > $RULE
    udevadm control --reload
  fi
  echo "change $(cat /proc/sys/kernel/random/uuid) HOTPLUG=1" > "/sys/class/drm/${1%%-*}/uevent"
}

pick_connector() {
  if [ -n "$PADSCREEN_CONNECTOR" ]; then echo "$PADSCREEN_CONNECTOR"; return; fi
  for c in /sys/class/drm/card*-HDMI-A-*; do
    [ -e "$c/status" ] || continue
    [ "$(cat "$c/status")" = disconnected ] && { basename "$c"; return; }
  done
  echo "没有空闲的 HDMI 接口" >&2; exit 1
}

case "$1" in
on)
  CONN=$(pick_connector)                     # 例：card1-HDMI-A-1
  # EDID：系统安装时已在 /usr/lib/firmware/edid/；源码运行时从本目录拷过去
  if [ -f "$HERE/padscreen-edid.bin" ] && ! cmp -s "$HERE/padscreen-edid.bin" /usr/lib/firmware/$FW_NAME; then
    mkdir -p /usr/lib/firmware/edid; cp "$HERE/padscreen-edid.bin" /usr/lib/firmware/$FW_NAME
  fi
  echo "${CONN#*-}:$FW_NAME" > /sys/module/drm/parameters/edid_firmware
  echo on > /sys/class/drm/$CONN/status
  echo "$CONN" > $STATE
  hotplug "$CONN"
  K=${CONN#*-}; echo "${K/-A-/-}" ;;        # 内核 HDMI-A-1 在 GNOME 里叫 HDMI-1
off)
  CONN=$(cat $STATE 2>/dev/null) || exit 0
  # amdgpu 被强制连接过后会记住模拟屏，交回 detect 仍报"已连接"，所以这里保持强制断开
  echo "" > /sys/module/drm/parameters/edid_firmware
  echo off > /sys/class/drm/$CONN/status
  hotplug "$CONN" ;;   # /run 里的 udev 规则留着（无害，重启即消失），删早了事件会丢
hdmi)
  CONN=$(cat $STATE 2>/dev/null) || CONN=$(pick_connector)
  echo "" > /sys/module/drm/parameters/edid_firmware
  echo detect > /sys/class/drm/$CONN/status
  rm -f $STATE
  hotplug "$CONN" ;;
*) echo "用法: $0 on|off|hdmi"; exit 1 ;;
esac
