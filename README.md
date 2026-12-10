<p align="center"><img src="docs/cover.png" alt="华为 MatePad Pro 变身 Linux 扩展屏" width="100%"></p>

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

- 约 60–90 帧/秒；**高刷模式约 120 帧/秒**。H.265 硬件编解码，走 USB，不需要 WiFi
- 手指 = 触摸（多指、滑动、缩放），手写笔 = 鼠标（悬停移动光标，笔尖 = 左键）
- 一键开关；USB 拔插、程序出错都会自动恢复

开发过程、走过的弯路和每个版本的改动见 **[DEVLOG.md](DEVLOG.md)**。
旧版本源码：见 [Releases](../../releases) 和 git 标签 `v1.0` – `v1.5`。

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
sudo dnf install ./padscreen-1.5-1.*.noarch.rpm
# Debian / Ubuntu
sudo apt install ./padscreen_1.5_all.deb
```

平板上的接收端 App 不用单独装：第一次开启时会通过 USB 自动安装（在平板上点"允许"）。
也可以手动装 `padscreen-1.5.apk`。

## 使用

1. 平板用 USB 连电脑，打开 USB 调试，允许这台电脑
   （鸿蒙 4.0：设置 → 关于平板 → 连点"软件版本"7 次打开开发者选项 → 系统和更新 → 开发人员选项 → USB 调试）
2. 应用菜单点 **平板副屏**（或终端运行 `padscreen`）：开启；再点一次：关闭
3. 平板屏默认在笔记本屏**左边**；`PAD_SIDE=right padscreen` 放右边
4. **高刷模式**：按 Super 键（或点 Dock 最下面的"显示应用"），右键"平板副屏" →"高刷模式"。
   第一次安装或从 v1.3 及更早版本升级后，右键菜单里要**注销重新登录（或重启）一次**才会出现这一项，因为 GNOME Shell 缓存了旧的菜单信息

| 命令 / 变量 | 作用 |
|---|---|
| `padscreen` | 开 / 关 |
| `padscreen --hdmi` | 用过副屏后要接真 HDMI 显示器：先插线再运行（或重启） |
| `PAD_HZ=144` | **高刷模式**（菜单里右键"平板副屏"也能选）：2400×1600，平板约 120Hz，文字略虚 |
| `PAD_SIDE=right` | 平板放右边 |
| `PAD_SCALE=1.5` | 平板缩放（默认跟主屏一样，避免 WPS 等 X11 程序全屏显示不全） |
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

## 走过的弯路和最终方案

完整过程见 [DEVLOG.md](DEVLOG.md)，这里只列要点。

### 一开始考虑过的方案

| 方案 | 为什么没用 |
|---|---|
| 华为多屏协同 | 只支持华为电脑 / 华为电脑管家，Linux 上没有 |
| GNOME 自带远程桌面（RDP） | 只能镜像，不能扩展 |
| Weylus、Deskreen 等现成工具 | 在 GNOME Wayland 上造不出真正的第二块屏 |

### 追 60 帧时的弯路

第一版用 GNOME 的**虚拟显示器**（Mutter `RecordVirtual`），能用，但卡在约 **27 帧**。依次排查：

| 尝试 | 结果 |
|---|---|
| CPU 格式转换改成 GPU（`vapostproc`） | 没变化（保留） |
| 显存零拷贝（DMA-BUF） | 没变化（保留） |
| 平板解码慢？测出来只要约 13ms | 不是瓶颈 |
| H.264 换 H.265（每帧 20ms → 8ms） | 电脑负载减半，帧率没变（保留） |
| 虚拟屏刷新率调到 120 / 240Hz | 只到 34–39 帧 |
| 加大 PipeWire 缓冲区 | 没变化 |
| 去掉保活帧、时间戳 | 没变化 |
| 降低分辨率 | 没变化 |
| **给每一级加计数** | 发现 GNOME 送来的帧本身就只有 30：**虚拟屏自己的上限**，外面改不了 |

### 换成"幽灵 HDMI 显示器"时的坑

录**真实显示器**能跑满帧率，所以改成让显卡以为 HDMI 口插了一台屏：

| 坑 | 解决 |
|---|---|
| 安全启动的内核锁定模式禁止写 debugfs，`edid_override` 用不了 | 改用运行时内核参数 `drm.edid_firmware` 加载自制 EDID |
| 强制"已连接"不会发热插拔事件，GNOME 不知道多了块屏 | 手动补发事件，再用一条 udev 规则把它转成 GNOME 认的 `HOTPLUG=1` |
| 60Hz 屏只有约 44 帧：GNOME 录屏限速等于刷新率，时间稍有抖动就丢帧 | EDID 改成 **90Hz**，60 帧内容有余量（实测链路上限约 65 帧） |
| 关闭后 amdgpu 仍报"已连接"，留下一块幽灵屏 | 关闭时保持强制断开；要接真显示器时运行 `padscreen --hdmi` |
| 华为海思解码器不认 `KEY_LOW_LATENCY`，配置直接失败 | 只在解码器明确支持时才开 |

### 使用中发现的问题

| 问题 | 解决 |
|---|---|
| WPS 放映到平板只显示一部分，鼠标移过去才正常：WPS 走 XWayland，只认一个缩放比例，两块屏不一样就会算错 | 平板缩放默认跟主屏一样（v1.3） |
| 升级到 v1.4 后，右键菜单里没有"高刷模式"：菜单文件没问题，`update-desktop-database` 也没用，是 GNOME Shell 缓存了旧版菜单 | 注销重新登录或重启一次 |

### 想要 144Hz 时的弯路（v1.4）

| 尝试 | 结果 |
|---|---|
| 原分辨率 2880×1920@144（834MHz），用 DisplayID 扩展块声明 | 块能解析，但 amdgpu 的 HDMI 上限 600MHz，模式被拒绝 |
| App 请求 144Hz（各种 API 都试了），平板设置也选了 144 | 鸿蒙 4.0 只给白名单 App 开 144Hz，第三方 App 最高 120Hz |
| 推 100+ 帧给平板 | 延迟涨到 112ms：海思解码器默认省电频率跟不上 → `KEY_OPERATING_RATE` 让它全速跑，137 帧、10ms |
| 幽灵屏 120Hz 对齐平板 | 录屏限速抖动，只送出 ~105 帧 |
| **最终：2400×1600 的幽灵屏开 144Hz** | 送出 ~137 帧，平板 120Hz 每次刷新都有新帧 |

### 最终采用的方式

- **显示**：幽灵 HDMI 显示器（默认 2880×1920 @ 90Hz；高刷模式 2400×1600 @ 144Hz），不用 GNOME 虚拟屏
- **采集**：Mutter ScreenCast 录这块屏，DMA-BUF 零拷贝
- **编码**：GPU 转换 + VA-API **H.265** 硬件编码
- **传输**：USB（`adb reverse`），不走 WiFi
- **显示端**：平板 App 用 MediaCodec 硬件解码，解码器全速运行（约 10ms）
- **触摸**：通过同一条连接传回电脑，走 Mutter RemoteDesktop 注入
- **稳定性**：看守进程负责崩溃重启、USB 重连、丢弃积压帧
- **权限**：pkexec + polkit，不需要 sudo

## 从源码构建

```bash
./install.sh                 # 开发用：装到 ~/.local（需要 sudo 免密，用来开关幽灵屏）
packaging/build.sh           # 打包：dist/ 下产出 APK、RPM、DEB（需要 Android SDK、rpmbuild）
```

## 许可证

GPL-3.0-or-later
