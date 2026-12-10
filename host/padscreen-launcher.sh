#!/bin/bash
# 平板副屏开关：没运行就启动，已运行就关闭
# 默认用"幽灵显示器"（HDMI 口假装接了屏，90Hz，流畅）；PADSCREEN_VIRTUAL=1 改用 GNOME 虚拟屏（约 30 帧，不动 HDMI）
#   padscreen          开/关
#   padscreen --hdmi   用过副屏后，要接真 HDMI 显示器时运行（先插线）
HOST="$HOME/Projects/pad-screen/host"
RUN="${XDG_RUNTIME_DIR:-/tmp}"
PIDF="$RUN/padscreen.pid"
LOG="$RUN/padscreen.log"
note() { notify-send -i video-display "平板副屏" "$1"; }

if [ "$1" = "--hdmi" ]; then sudo -n "$HOST/ghost.sh" hdmi; note "HDMI 口已恢复自动检测"; exit 0; fi

if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
  kill -TERM "$(cat "$PIDF")"          # 看守进程收到后会关掉程序和幽灵屏
  for i in $(seq 1 20); do kill -0 "$(cat "$PIDF")" 2>/dev/null || break; sleep 0.25; done
  rm -f "$PIDF"
  note "已关闭"
  exit 0
fi

if ! adb get-state >/dev/null 2>&1; then
  note "没检测到平板：请用 USB 连接并允许调试"
  exit 1
fi

supervise() {
  local child="" ghost=""
  cleanup() {
    [ -n "$child" ] && kill -TERM "$child" 2>/dev/null && wait "$child" 2>/dev/null
    [ -n "$ghost" ] && sudo -n "$HOST/ghost.sh" off
    echo "[$(date +%T)] 已退出"
    exit 0
  }
  trap cleanup TERM INT
  local args=()
  if [ -z "$PADSCREEN_VIRTUAL" ] && sudo -n "$HOST/ghost.sh" on; then
    ghost=1
    args=(--monitor HDMI-1)
  fi
  local fails=0
  while :; do
    if [ -n "$ghost" ]; then     # 每次（重新）启动前确认幽灵屏在布局里
      for i in $(seq 1 20); do /usr/bin/python3 "$HOST/layout.py" on >/dev/null 2>&1 && break; sleep 0.5; done
    fi
    local start=$(date +%s)
    /usr/bin/python3 -u "$HOST/padscreen.py" "${args[@]}" "$@" &
    child=$!
    wait "$child"; local rc=$?
    child=""
    echo "[$(date +%T)] 程序退出，代码 $rc"
    # 跑了 30 秒以上算正常运行过，失败计数清零；连续 5 次很快就挂才放弃
    if [ $(( $(date +%s) - start )) -gt 30 ]; then fails=0; else fails=$((fails + 1)); fi
    if [ $fails -ge 5 ]; then
      notify-send -i dialog-error "平板副屏" "连续出错，已停止。日志：$LOG"
      cleanup
    fi
    sleep 1
  done
}

supervise "$@" > "$LOG" 2>&1 &
echo $! > "$PIDF"
note "已开启（再点一次关闭）"
