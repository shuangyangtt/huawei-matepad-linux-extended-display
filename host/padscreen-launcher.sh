#!/bin/bash
# 平板副屏开关：没运行就启动，已运行就关闭
# 默认用"幽灵显示器"（HDMI 口假装接了屏，90Hz，流畅）；PADSCREEN_VIRTUAL=1 改用 GNOME 虚拟屏（约 30 帧，不动 HDMI）
HOST="$HOME/Projects/pad-screen/host"
RUN="${XDG_RUNTIME_DIR:-/tmp}"
PIDF="$RUN/padscreen.pid"
note() { notify-send -i video-display "平板副屏" "$1"; }
if [ "$1" = "--hdmi" ]; then sudo -n "$HOST/ghost.sh" hdmi; note "HDMI 口已恢复自动检测"; exit 0; fi
if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
  kill "$(cat "$PIDF")"; rm -f "$PIDF"
  [ -f "$RUN/padscreen.ghost" ] && { sudo -n "$HOST/ghost.sh" off; rm -f "$RUN/padscreen.ghost"; }
  note "已关闭"
  exit 0
fi
if ! adb get-state >/dev/null 2>&1; then
  note "没检测到平板：请用 USB 连接并允许调试"
  exit 1
fi
ARGS=()
if [ -z "$PADSCREEN_VIRTUAL" ] && sudo -n "$HOST/ghost.sh" on; then
  touch "$RUN/padscreen.ghost"
  for i in $(seq 1 20); do   # 等 GNOME 识别出幽灵屏
    sleep 0.5
    /usr/bin/python3 "$HOST/layout.py" on >/dev/null 2>&1 && break
  done
  ARGS=(--monitor HDMI-1)
fi
/usr/bin/python3 -u "$HOST/padscreen.py" "${ARGS[@]}" "$@" > "$RUN/padscreen.log" 2>&1 &
echo $! > "$PIDF"
note "已开启（再点一次关闭）"
