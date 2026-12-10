#!/bin/bash
# 平板副屏开关：没运行就启动，已运行就关闭
#   padscreen          开/关
#   padscreen --hdmi   用过副屏后，要接真 HDMI 显示器时运行（先插线）
# 默认用"幽灵显示器"（HDMI 口假装接了屏，90Hz，流畅）；PADSCREEN_VIRTUAL=1 改用 GNOME 虚拟屏（约 30 帧，不动 HDMI）
# PAD_SIDE=right 把平板放在右边（默认左边）

# 源码目录运行（host/ 旁边）还是系统安装（/usr/share/padscreen）
SELF="$(readlink -f "$0")"
if [ -f "$(dirname "$SELF")/padscreen.py" ]; then
  HOST="$(dirname "$SELF")"
elif [ -f "$HOME/Projects/pad-screen/host/padscreen.py" ] && [ "$SELF" = "$HOME/.local/bin/padscreen" ]; then
  HOST="$HOME/Projects/pad-screen/host"
else
  HOST=/usr/share/padscreen
fi
GHOST_SYS=/usr/libexec/padscreen/padscreen-ghost
ghost() {
  if [ "$HOST" = /usr/share/padscreen ] && [ -x "$GHOST_SYS" ]; then pkexec "$GHOST_SYS" "$@"
  else sudo -n "$HOST/ghost.sh" "$@"; fi
}
RUN="${XDG_RUNTIME_DIR:-/tmp}"
PIDF="$RUN/padscreen.pid"
LOG="$RUN/padscreen.log"
note() { notify-send -i padscreen "平板副屏" "$1" 2>/dev/null || echo "$1"; }

if [ "$1" = "--hdmi" ]; then ghost hdmi; note "HDMI 口已恢复自动检测"; exit 0; fi

if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
  kill -TERM "$(cat "$PIDF")"          # 看守进程收到后会关掉程序和幽灵屏
  for i in $(seq 1 20); do kill -0 "$(cat "$PIDF")" 2>/dev/null || break; sleep 0.25; done
  rm -f "$PIDF"
  note "已关闭"
  exit 0
fi

if ! command -v adb >/dev/null; then note "没找到 adb，请先安装 android-tools / adb"; exit 1; fi
if [ "$(adb get-state 2>/dev/null)" != device ]; then
  note "没检测到平板：请用 USB 连接，并在平板上打开 USB 调试、允许这台电脑"
  exit 1
fi
# 平板上还没装接收端 App：装包里带的
if ! adb shell pm path app.padscreen 2>/dev/null | grep -q package; then
  APK="$HOST/padscreen.apk"
  [ -f "$APK" ] || APK="$HOST/../app/build/outputs/apk/release/app-release.apk"
  if [ -f "$APK" ]; then
    note "正在给平板安装接收端 App，请在平板上点允许…"
    adb install -r "$APK" >/dev/null || { note "平板 App 安装失败"; exit 1; }
  fi
fi

supervise() {
  local child="" monitor=""
  cleanup() {
    [ -n "$child" ] && kill -TERM "$child" 2>/dev/null && wait "$child" 2>/dev/null
    [ -n "$monitor" ] && ghost off
    echo "[$(date +%T)] 已退出"
    exit 0
  }
  trap cleanup TERM INT
  local args=()
  if [ -z "$PADSCREEN_VIRTUAL" ]; then
    monitor=$(ghost on | tail -1) || monitor=""
    if [ -n "$monitor" ]; then args=(--monitor "$monitor"); echo "幽灵屏: $monitor"
    else echo "幽灵屏开不了，改用 GNOME 虚拟屏（约 30 帧）"; fi
  fi
  local fails=0
  while :; do
    if [ -n "$monitor" ]; then     # 每次（重新）启动前确认幽灵屏在布局里
      for i in $(seq 1 20); do PAD_CONNECTOR="$monitor" /usr/bin/python3 "$HOST/layout.py" on >/dev/null 2>&1 && break; sleep 0.5; done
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
      note "连续出错，已停止。日志：$LOG"
      cleanup
    fi
    sleep 1
  done
}

supervise "$@" > "$LOG" 2>&1 &
echo $! > "$PIDF"
note "已开启（再点一次关闭）"
