# 开发日志

按时间顺序记录每一步：做了什么、试过哪些不行的路、为什么不行、最后怎么解决。
所有工作都在 2026-12-10 这一天完成。

环境：机械革命 无界15X Pro 暴风雪笔记本，Fedora 45，GNOME 51（Wayland），AMD Radeon 880M（VA-API），内核 7.3，开了安全启动；
平板：华为 MatePad Pro 13.2（PCE-W29），2880×1920，HarmonyOS 4（Android 12 内核），USB 调试。

---

## 0. 起点：华为多屏协同不支持 Linux

华为的"多屏协同 / 扩展屏"只支持装了华为电脑管家的 Windows 电脑。
看了三条路：

| 方案 | 结论 |
|---|---|
| GNOME 自带远程桌面（gnome-remote-desktop，RDP） | 只能镜像，不能扩展，放弃 |
| 现成的工具（Weylus、Deskreen 等） | 在 GNOME Wayland 上造不出真的第二块屏，放弃 |
| **自己做**：GNOME 造一块屏 → 编码 → USB 推给平板 App | ✅ 采用 |

---

## 1. 原型：GNOME 虚拟屏 + H.264 + 自写平板 App

**电脑端**（`host/padscreen.py`）：
- 调 Mutter 的 D-Bus 接口 `org.gnome.Mutter.ScreenCast`：`CreateSession` → `RecordVirtual` 造出一块虚拟显示器（Meta-0），拿到 PipeWire 节点
- GStreamer：`pipewiresrc → videoconvert → vah264enc → h264parse → appsink`
- 自己开一个 TCP 端口 27183，每帧前面加 4 字节长度发出去；`adb reverse tcp:27183 tcp:27183` 让平板通过 USB 连回电脑

**平板端**（`app/`，Kotlin）：
- 全屏 SurfaceView，连接 127.0.0.1:27183，用 MediaCodec 硬件解码，直接渲染到屏幕

### ❌ 坑 1：`adb install` 一直卡住
平板息屏锁着，华为的"允许通过 USB 安装"确认框弹不出来。
**解决**：亮屏解锁，在平板上点允许。

### ❌ 坑 2：平板反复重连、黑屏
logcat 显示：`OMX.hisi.video.decoder.avc configureCodec returning error`，
华为海思解码器**不认 `KEY_LOW_LATENCY`**，配置直接失败。
**解决**：只在 `isFeatureSupported(FEATURE_LowLatency)` 为真时才设置。

→ 能用了，但用户反馈：**卡顿严重**。

---

## 2. 追帧率：一路排查

用户感觉"帧数不到 60"。实测只有 **~27 帧/秒**。

### 尝试 2.1：CPU 格式转换太慢？
基准测试（2880×1920，300 帧）：

| 转换方式 | 结果 |
|---|---|
| `videoconvert`（CPU 单线程） | ~43 帧/秒上限 |
| `videoconvert n-threads=8` | 略快 |
| `vapostproc`（GPU） | ~55 帧/秒 |

改成 `vapostproc`。**结果：几乎没变化，还是 ~28 帧。** ❌ 不是主因。

### 尝试 2.2：从显存拷回内存太慢？
我写的 caps 是 `video/x-raw,...`，强制 Mutter 每帧把画面从显卡拷回内存。
改成先要 `video/x-raw(memory:DMABuf),format=DMA_DRM`（零拷贝），协商成功：`AR24:0x0200000010401b04`。
（中间踩坑：在 `parse_launch` 里写带分号的 caps 字符串会报语法错误，改成代码里 `capsfilter.set_property('caps', ...)`。）
**结果：录主屏测试能到 51 帧，但虚拟屏上还是 ~28。** 改动保留，但没解决问题。

### 尝试 2.3：平板解码慢？
平板 App 加统计：**解码平均 13–15ms**，不是瓶颈。❌

### 尝试 2.4：编码器太慢？
| 编码器 | 每帧耗时 |
|---|---|
| vah264enc | ~20ms（赶不上 60 帧需要的 16.7ms） |
| vah264enc 关 CABAC / 8x8 / 多 slice | 没变化 |
| **vah265enc** | **~8ms** |

两边都换成 H.265（平板芯片支持 H.265 硬解）。电脑负载降了一半，**但帧率还是 ~27。** ❌ 不是根本原因（改动保留）。

### 尝试 2.5：虚拟屏刷新率调高？
虚拟屏设 120Hz → ~39 帧；240Hz → ~34 帧。有一点用，但不是线性的。

### 尝试 2.6：PipeWire 缓冲区不够？
`pipewiresrc min-buffers=8 max-buffers=16`。**没变化。** ❌

### 尝试 2.7：保活帧 / 时间戳参数？
去掉 `keepalive-time`、`do-timestamp` 的各种组合，都是 26–28 帧。❌

### 尝试 2.8：降低分辨率？
1920×1280、1440×960 也都是 ~30 帧。❌ 跟分辨率无关。

### 定位：给每一级加计数
在 `pipewiresrc` 出口、编码器入口/出口都挂 pad probe：
**GNOME 送进来的帧本身就只有 30 帧（src=30）**，后面一帧没丢。
→ 结论：**Mutter 的 RecordVirtual 虚拟屏自己每两个刷新周期才出一帧**，外面调什么参数都没用。

（这一阶段的测试工具：Mutter RemoteDesktop 会话 + `NotifyPointerMotionAbsolute` 把鼠标放到平板屏中央，再在那里弹一个 `videotestsrc pattern=ball` 的 60 帧动画窗口，自动读平板端帧数。顺带为后来的触摸功能打下了基础。）

---

## 3. 换路：幽灵 HDMI 显示器

思路：录**真实显示器**能跑满帧率（录主屏测到 60），那就让显卡以为 HDMI 口插了一台 2880×1920 的屏。

### ❌ 坑 3：debugfs 写不进去
`/sys/kernel/debug/dri/1/HDMI-A-1/edid_override` 报"不允许的操作"，
dmesg：`Lockdown: debugfs access is restricted`。安全启动开着，内核锁定模式禁止写 debugfs。

### ❌ 坑 4：强制"已连接"后 GNOME 没反应
`echo on > /sys/class/drm/card1-HDMI-A-1/status` 能让驱动标记为已连接，但**不会发热插拔事件**，GNOME 不知道。
- `udevadm trigger --action=change`：GNOME 不理
- 往 `/sys/class/drm/card1/uevent` 写 `change <uuid> HOTPLUG=1`：udev 收到的是 `SYNTH_ARG_HOTPLUG=1`，不是 GNOME 要的 `HOTPLUG=1`

**解决**：
1. EDID 改走内核模块参数 `/sys/module/drm/parameters/edid_firmware`（运行时可写，不受锁定模式限制）+ 把 EDID 文件放进 `/usr/lib/firmware/edid/`
2. 一条 udev 规则把 `SYNTH_ARG_HOTPLUG=1` 转成 `HOTPLUG=1`
→ GNOME 识别出 HDMI-1，2880×1920@60。

### 自制 EDID（`host/make_edid.py`）
- 基础块 + CTA-861 扩展块；带 HDMI 1.4 VSDB 和 HDMI Forum VSDB（声明 600MHz TMDS），因为 2880×1920@60 的像素时钟 347MHz 超过了 HDMI 1.4 的 340MHz
- 精简消隐时序（hblank 80，vblank 36）

### 布局（`host/layout.py`）
GNOME 认出屏但没排进桌面 → 用 `DisplayConfig.ApplyMonitorsConfig`（method=1 临时，不写 monitors.xml）排到笔记本屏旁边，缩放 1.5。

### ❌ 坑 5：格式协商失败 "no more input formats"
真实屏刷新率是 59.999，我在 caps 里写死了 `max-framerate=60/1`。**解决**：录真实屏时不限制帧率。

### ❌ 坑 6：60Hz 幽灵屏只有 ~44 帧
又是 Mutter 的录屏限速：两帧间隔短于 1/最大帧率就丢。屏幕 59.999Hz、限速也是 59.999，有一点抖动就被判"太早"。
- 想把 `max-framerate` 设成 120 或 1000 放宽限速 → Mutter 只接受 ≤ 屏幕刷新率，协商失败 ❌
- **解决**：EDID 首选模式改成 **90Hz**（像素时钟 521MHz，在 600MHz 以内），60 帧的内容离限速线有余量
→ 60 帧动画测到 ~50（60 帧内容放在 90Hz 屏上节奏对不齐），**90 帧动画测到 ~65 帧，链路上限超过 60**。

### ❌ 坑 7：关掉后 HDMI 还显示"已连接"
- 先 `detect` 后清 EDID 参数：顺序反了 → 调换顺序，**还是"已连接"**
- 原因：**amdgpu 被强制连接过一次后会记住模拟出来的屏**（dc_em_sink），交回 `detect` 仍然报已连接，GNOME 里会剩一块 640×480 的幽灵屏
- **解决**：关闭时保持**强制断开**（`off`）。代价是之后插真 HDMI 显示器不会被自动识别 → 加 `padscreen --hdmi` 交回自动检测（或重启）

### ❌ 坑 8：关闭后 GNOME 里屏还在
关闭流程里发完热插拔事件立刻删掉了临时 udev 规则，udev 还没处理事件规则就没了。
另外一次是规则文件已经被上一次关闭删掉了。
**解决**：规则一直留着（放 `/run` 里无害，重启自动消失；系统包里直接装到 `/usr/lib/udev/rules.d/`）。

### ❌ 坑 9：测试时把自己绕进去了
"开关"命令在没有实例运行时会**启动**一个，我拿它当"关闭"用，结果两个实例抢同一个端口、两块屏同时存在。
另外 `pkill -f padscreen.py` 匹配到了自己的 shell 命令行。
**教训**：测试脚本直接管理自己启动的进程 ID。

**v1.0**：幽灵屏 90Hz，H.265 零拷贝，平板默认在左边（用户要求），菜单一键开关。

---

## 4. v1.1：触摸 + 稳定性

### 触摸
- 平板 → 电脑：同一条 TCP 连接反向发 10 字节消息 `type(1) slot(1) x(f32) y(f32)`，坐标是视频像素
- 电脑：Mutter RemoteDesktop 会话（和 ScreenCast 会话绑定，坐标相对于录制的那块屏）
  - 手指 → `NotifyTouchDown / Motion / Up`（多指）
  - 手写笔 → 鼠标：悬停 `NotifyPointerMotionAbsolute`，笔尖 `NotifyPointerButton(BTN_LEFT)`
- 平板端用单独的发送线程（主线程不能做网络操作）

### 稳定性
| 问题 | 处理 |
|---|---|
| 程序崩溃 | 外层看守进程自动重启；30 秒内连续挂 5 次才放弃并通知；退出时一定关掉幽灵屏，免得窗口跑到看不见的屏上 |
| USB 拔插后 `adb reverse` 丢了 | 每 3 秒检查，丢了就重建并打开平板 App |
| 平板跟不上，延迟越积越大 | 发送改独立线程；积压超过 3 帧就清空、强制关键帧 |
| 断线时手指还按着 | 记录按下的触点，断线时全部松开 |
| 平板卡死 | socket 3 秒超时判定断开 |
| GNOME 关掉录屏会话 | 监听 `Closed` 信号退出，交给看守进程重启 |
| 关闭时 | 正常处理 SIGTERM，释放 RemoteDesktop 会话 |

实测：杀掉程序 → 几秒内自动恢复，平板自动重连；删掉 adb 转发 → 3 秒内重建，画面不断；开关循环 → 幽灵屏和布局干净恢复。

---

## 5. v1.2：打包（RPM + DEB）并上传 GitHub

为了别的电脑也能装，去掉只在开发机上成立的写死部分：
- 幽灵屏脚本自动找空闲的 HDMI 口（不再写死 `card1-HDMI-A-1`），把 GNOME 里的名字（`HDMI-1`）告诉开关脚本
- 系统安装时用 **pkexec + polkit 规则**拿 root（本机登录用户免密码），不再依赖 sudo 免密
- EDID 文件和 udev 规则随包装好，不再运行时往系统目录里写
- 开关脚本自动判断是源码运行还是系统安装；平板上没有接收端 App 时自动安装包里带的 APK
- 固定用 `/usr/bin/python3`（开发机 PATH 里 anaconda 的 python3 排在前面，没有 GObject 绑定）
- `packaging/build.sh` 一次产出 APK、RPM（Fedora）、DEB（Debian/Ubuntu；不依赖 dpkg-deb，直接用 ar + tar 拼）

RPM 不能装在 Debian 上，所以两种格式都出。

README 注明支持**鸿蒙 OS 4.0**（开发用的平板就是 HarmonyOS 4.0.0.160）；纯血鸿蒙 NEXT / 5.x 不能装 APK，暂不支持。

---

## 6. v1.3：WPS 放映到平板只显示一部分

**现象**：用 WPS 放幻灯片，放映窗口在平板上只显示左上角一部分（被放大了约 1.33 倍）；鼠标移到平板上就恢复正常。

**原因**：WPS 是 X11 程序，通过 XWayland 运行。XWayland 只能用**一个**缩放比例，而两块屏缩放不同：笔记本 1.333，平板 1.5。
WPS 在平板上全屏时，按另一块屏的比例算尺寸；鼠标进来后 GNOME 重新计算，才变正常。

**解决**：平板的缩放默认跟主屏一样（这台是 1.333，平板工作区 2160×1440）。需要别的值可以用 `PAD_SCALE=1.5`。

### ❌ 坑 10：第一次修复"没生效"
直接对运行中的副屏改缩放后，GNOME 重建了这块屏，录屏流断开（`target not found`），看守进程自动重启。
重启时调用的是**系统里装的旧版** `layout.py`，又把缩放改回了 1.5。所以用户测的其实还是 1.5，结果当然没变。
查 XWayland 看到的屏幕尺寸（`XRRGetMonitors`）才发现：平板还是 1.5 时的 3840×2560，而不是 1.333 应有的 4320×2880。
**教训**：改了脚本要连同安装位置一起更新；验证时要看实际状态，不能只看命令输出。

---

## 7. v1.4：高刷模式

目标：平板屏支持 144Hz，能不能让副屏也跑 144。

### ❌ 尝试 7.1：原分辨率 144Hz
2880×1920@144 的像素时钟要 834MHz：
- 传统 EDID 的详细时序最多只能写 655MHz → 加了一个 **DisplayID 扩展块**（Type I 时序）来声明
- 对照实验：在 DisplayID 里放一个 75Hz（434MHz）的模式，GNOME 能看到 → 块被正确解析了
- 但 144Hz（834MHz）和 120Hz（695MHz）都被 **amdgpu 拒绝**：HDMI 硬件上限 600MHz，EDID 里声明 1000MHz 也没用

**结论**：原分辨率最高约 103Hz。高刷模式改用 **2400×1600@144**（584MHz），平板放大 1.2 倍，文字略虚。

### ❌ 坑 11：平板屏一直 60 / 120Hz
- App 设了 `preferredDisplayModeId`、`preferredRefreshRate`、`Surface.setFrameRate(144, FIXED_SOURCE, CHANGE_FRAME_RATE_ALWAYS)`，平板设置里也选了 144Hz
- SurfaceFlinger 仍然 `desired fps=120`：**鸿蒙 4.0 只给白名单 App（主要是游戏）开 144Hz**，第三方 App 最高 120Hz

### ❌ 坑 12：延迟涨到 112ms
推 100 帧/秒 给平板，解码延迟从 14ms 涨到 112ms。
- 先以为是显示队列排队 → 改成 `releaseOutputBuffer(idx, System.nanoTime())`（让系统丢旧帧），**没变化**（改动保留，没坏处）
- 实际是**解码器吞吐不够**：海思解码器默认按省电频率跑，2400×1600 只能解约 100 帧/秒，多的在解码器里积压
- **解决**：`KEY_OPERATING_RATE = Short.MAX_VALUE` 让解码器全速跑（带兜底：海思不认的参数会让配置失败，失败就去掉重来）
→ **137 帧/秒，解码延迟 10ms**。普通模式也受益（13–15ms → 10ms）

### 尝试 7.2：高刷用 120 还是 144？
- 幽灵屏 120Hz：又碰上录屏限速（刷新率 = 限速，抖动丢帧），只送出 ~105 帧 ❌
- 幽灵屏 144Hz：能送出 ~137 帧，平板 120Hz 每次刷新都有新帧 ✅

**v1.4**：
- 高刷模式 `PAD_HZ=144`（菜单右键"高刷模式"）：2400×1600，幽灵屏 144Hz，平板实际约 120Hz
- 默认模式不变：2880×1920@90
- 平板解码器全速运行，解码延迟约 10ms
- 电脑端从 GNOME 读取屏的实际分辨率和刷新率，不再写死

### ❌ 坑 13：右键菜单里没有"高刷模式"
装好 v1.4 后，右键"平板副屏"只有"新建窗口 / 固定到 Dock / 应用详细信息"。
菜单文件里的 `Actions=` 写得没问题（`desktop-file-validate` 通过），`update-desktop-database` 和 touch 也没用：
GNOME Shell 一直缓存着安装前的旧版菜单信息。用户**重启**后就出现了。
→ README 里注明：首次安装或从旧版升级后，要注销重新登录一次。

---

## 8. v1.5：新图标和封面图

- **图标**（`icon.svg`）：GNOME 风格，画实物，不用方块底板，不放文字。平板在左、笔记本在右（和实际摆放一致），**同一个窗口横跨两块屏**，一眼看出是"扩展"。两块屏共用一片蓝色渐变，标题栏用橙色和蓝色对比
  - 初稿：窗口在两块屏上高度不一样，看着像两个窗口；平板压在笔记本底座上；红色标题栏太刺眼 → 改成并排、同高、橙色
  - 第二稿：加了一根 USB 线，结果和平板支架混在一起看不清 → 删掉
- **平板 App 图标**：同一张图，安卓自适应图标（浅蓝渐变底，图案在安全区内）
- **封面图**（`docs/cover.png`，1280×640，GitHub 分享预览尺寸）：网页排版（`docs/cover.html`），Chrome 无头模式截图

---

## 已知限制
- 鸿蒙 4.0 上第三方 App 最高 120Hz，所以高刷模式实际约 120 帧
- 幽灵屏 EDID 固定为 2880×1920 / 2400×1600（MatePad Pro 13.2）；其他分辨率的平板需要改 `make_edid.py` 和 `PAD_W/PAD_H`，或用 `PADSCREEN_VIRTUAL=1`（虚拟屏，约 30 帧）
- 需要电脑上有空闲的 HDMI 口，显卡驱动支持强制连接（在 amdgpu 上验证过）
- 需要 VA-API 的 H.265 编码。Fedora 官方 mesa 关掉了 H.265 编码，需要 RPM Fusion 的 `mesa-va-drivers-freeworld`
- 只在 GNOME（Mutter）上能用，用的是 Mutter 专有的 D-Bus 接口
- 用过副屏后，到重启前 HDMI 口插真显示器不会自动识别，要运行 `padscreen --hdmi`
