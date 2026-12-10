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

## 还没做
- 触摸回传（RemoteDesktop 会话已建好，`pointer_to()` 可用）
