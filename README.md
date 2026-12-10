# 华为 MatePad Pro 平板作为 Linux 电脑的扩展屏

**PadScreen（平板副屏）**：在 Linux 电脑上实现华为"多屏协同"的扩展屏功能。

## 为什么做这个

华为平板的"多屏协同 → 扩展屏"很好用，但它依赖华为电脑管家，只能在**华为电脑**（以及能装华为电脑管家的部分 Windows 电脑）上用。
**非华为电脑、非 Windows 系统**，比如装 Linux 的笔记本，就用不了。手里的 MatePad 只能闲着。

这个项目就是来补这个空缺的：
不依赖华为电脑管家，也不需要华为电脑，**装 GNOME 的 Linux 电脑**（条件见下面的"适用环境"）就能把 MatePad 变成真正的第二块屏幕。
它是**扩展**，不是镜像，窗口可以拖过去。平板上可以直接用手指和手写笔操作。

**支持华为鸿蒙 OS 4.0**：在华为 MatePad Pro 13.2（HarmonyOS 4.0.0.160）+ 机械革命 无界15X Pro 暴风雪（Fedora 45）上开发和实测。其他安卓平板也能用。

## 效果

- 约 60 帧/秒，H.265 硬件编解码，走 USB，不需要 WiFi
- 手指 = 触摸（多指、滑动、缩放），手写笔 = 鼠标（悬停移动光标，笔尖 = 左键）
- 一键开关；USB 拔插、程序出错都会自动恢复

开发过程、走过的弯路和每个版本的改动见 **[DEVLOG.md](DEVLOG.md)**。
旧版本源码：见 [Releases](../../releases) 和 git 标签 `v1.0`、`v1.1`、`v1.2`。

## 适用环境

| | 要求 |
|---|---|
| 桌面 | GNOME（Wayland），用到了 Mutter 专有的 D-Bus 接口 |
| 显卡 | 支持 VA-API **H.265 编码**（在 AMD Radeon 880M 上验证过）。Fedora 需要 RPM Fusion 的 `mesa-va-drivers-freeworld` |
| 接口 | 一个**空闲的 HDMI 口**（用来做"幽灵显示器"，不需要真的插线） |
| 平板 | **鸿蒙 OS 4.0** 或安卓 8+，打开 USB 调试。在华为 MatePad Pro 13.2（2880×1920，HarmonyOS 4.0）上验证过。纯血鸿蒙（HarmonyOS NEXT / 5.x）不能装安卓 APK，暂不支持 |

其他分辨率的平板：改 `host/make_edid.py` 和 `PAD_W` / `PAD_H`；或者用 `PADSCREEN_VIRTUAL=1`（不需要 HDMI 口，但只有约 30 帧）。

## 安装

从 [Releases](../../releases) 下载：

```bash
# Fedora
sudo dnf install ./padscreen-1.2-1.*.noarch.rpm
# Debian / Ubuntu
sudo apt install ./padscreen_1.2_all.deb
```

平板上的接收端 App 不用单独装：第一次开启时会通过 USB 自动安装（在平板上点"允许"）。
也可以手动装 `padscreen-1.2.apk`。

## 使用

1. 平板用 USB 连电脑，打开 USB 调试，允许这台电脑
   （鸿蒙 4.0：设置 → 关于平板 → 连点"软件版本"7 次打开开发者选项 → 系统和更新 → 开发人员选项 → USB 调试）
2. 应用菜单点 **平板副屏**（或终端运行 `padscreen`）：开启；再点一次：关闭
3. 平板屏默认在笔记本屏**左边**；`PAD_SIDE=right padscreen` 放右边

| 命令 / 变量 | 作用 |
|---|---|
| `padscreen` | 开 / 关 |
| `padscreen --hdmi` | 用过副屏后要接真 HDMI 显示器：先插线再运行（或重启） |
| `PAD_SIDE=right` | 平板放右边 |
| `PADSCREEN_VIRTUAL=1` | 用 GNOME 虚拟屏，不动 HDMI 口（约 30 帧） |
| `PADSCREEN_CONNECTOR=card1-HDMI-A-1` | 指定用哪个 HDMI 口 |
| 日志 | `$XDG_RUNTIME_DIR/padscreen.log` |

## 原理

```
GNOME ──幽灵 HDMI 屏 90Hz──▶ Mutter ScreenCast（DMA-BUF 零拷贝）
      ──▶ vapostproc ──▶ vah265enc（约 8ms/帧）──▶ TCP 127.0.0.1:27183
      ──adb reverse（USB）──▶ 平板 App：MediaCodec 硬解（约 13ms）全屏显示
平板触摸 ──同一条连接反向──▶ Mutter RemoteDesktop（NotifyTouch* / NotifyPointer*）
```

1. **幽灵显示器**（`host/ghost.sh`，需要 root，安装后由 pkexec 调用）：运行时设置 `drm.edid_firmware` 加载自制 EDID（`host/make_edid.py`，2880×1920，90Hz），强制 HDMI 口为"已连接"，再补发热插拔事件（udev 规则把 `SYNTH_ARG_HOTPLUG` 转成 GNOME 认的 `HOTPLUG`）
2. `host/layout.py`：通过 Mutter DisplayConfig 把它排到笔记本屏旁边（临时配置，不改 monitors.xml）
3. `host/padscreen.py`：录屏、编码、发送；接收触摸并注入
4. `host/padscreen-launcher.sh`（安装为 `/usr/bin/padscreen`）：开关 + 看守进程（出错自动重启、退出时关掉幽灵屏）
5. `app/`：平板接收端（Kotlin）

## 从源码构建

```bash
./install.sh                 # 开发用：装到 ~/.local（需要 sudo 免密，用来开关幽灵屏）
packaging/build.sh           # 打包：dist/ 下产出 APK、RPM、DEB（需要 Android SDK、rpmbuild）
```

## 许可证

GPL-3.0-or-later
