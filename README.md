# 平板副屏

把 USB 连接的华为 MatePad Pro 13.2 变成 Fedora/GNOME（Wayland）笔记本的**扩展屏**，替代只支持 Windows 的华为多屏协同。

## 用法
- 菜单点「平板副屏」或运行 `padscreen`：开启，再点一次关闭
- 平板屏默认在笔记本屏**左边**（`PAD_SIDE=right padscreen` 放右边），缩放 1.5
- 用过之后要接真 HDMI 显示器：插好线再运行 `padscreen --hdmi`（或重启）
- `PADSCREEN_VIRTUAL=1 padscreen`：改用 GNOME 虚拟屏，不动 HDMI 口，但只有约 30 帧

## 原理
1. **幽灵显示器**（`host/ghost.sh`，需 sudo）：用 `drm.edid_firmware` 运行时参数加载自制 EDID（2880×1920，90Hz），强制 HDMI-A-1 为已连接，再补发带 `HOTPLUG=1` 的 uevent 让 GNOME 识别。内核锁定模式下 debugfs 不可写，所以没走 `edid_override`。
2. `host/layout.py` 通过 Mutter DisplayConfig 把它排到笔记本屏旁边（临时配置）。
3. `host/padscreen.py`：Mutter ScreenCast 录这块屏（DMA-BUF 零拷贝）→ `vapostproc` → `vah265enc`（AMD 硬件 H.265，每帧约 8ms）→ 长度前缀帧 → `adb reverse tcp:27183`。
4. 平板 App（`app/`）：连接 127.0.0.1:27183，用 MediaCodec 硬解 H.265，全屏显示（解码约 13ms）。

## 踩过的坑
- GNOME 虚拟屏（RecordVirtual）最多约 30 帧，跟分辨率、编码都无关，所以改用幽灵屏
- 录屏限速等于刷新率，60Hz 屏会被抖动卡掉帧，所以 EDID 用 90Hz
- 海思解码器不认 `KEY_LOW_LATENCY`，加上会配置失败
- H.264 在这块 AMD 显卡上每帧约 20ms，赶不上 60 帧；H.265 每帧约 8ms
- amdgpu 被强制连接过后交回 detect 仍报"已连接"，所以关闭时保持强制断开

## 触摸
- 手指 → 电脑触摸（多指、滑动、缩放），走 Mutter RemoteDesktop 的 NotifyTouch*
- 手写笔 → 鼠标：悬停移动光标，笔尖 = 左键
- 平板 → 电脑：同一条 TCP 连接反向发 10 字节消息 `type(1) slot(1) x(f32) y(f32)`

## 稳定性
- 看守进程（`padscreen` 启动的后台 shell）：程序退出自动重启，连续 5 次 30 秒内挂掉才放弃；退出时一定关掉幽灵屏
- 每 3 秒检查 adb：USB 拔插后自动重建 `adb reverse` 并打开平板 App
- 发送队列积压超过 3 帧就清空、强制关键帧，延迟不会越积越大
- 断线时自动松开还按着的手指/笔
- GNOME 关闭录屏会话（显示器被拔/重排）时退出，交给看守进程重启
- 日志：`$XDG_RUNTIME_DIR/padscreen.log`
