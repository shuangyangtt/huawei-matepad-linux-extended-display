#!/usr/bin/python3
"""把幽灵屏 HDMI-1 排到笔记本屏旁边（默认左边；PAD_SIDE=right 放右边）。临时配置，不写入 monitors.xml。用法: layout.py on|off"""
import os, sys
from gi.repository import Gio, GLib
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
P = ('org.gnome.Mutter.DisplayConfig', '/org/gnome/Mutter/DisplayConfig', 'org.gnome.Mutter.DisplayConfig')
serial, monitors, logical, props = bus.call_sync(*P, 'GetCurrentState', None, None, 0, -1, None).unpack()
PAD = os.environ.get('PAD_CONNECTOR', 'HDMI-1')
# 缩放默认跟主屏一样：XWayland 程序（如 WPS）只认一个缩放比例，两块屏不一样时
# 在副屏上全屏会按主屏比例算尺寸、只显示一部分。PAD_SCALE 或第二个参数可以强制指定。
_forced = sys.argv[2] if len(sys.argv) > 2 else os.environ.get('PAD_SCALE')
SCALE = float(_forced) if _forced else None

def cur_mode(conn):
    for (c, *_), modes, _p in monitors:
        if c == conn:
            for m in modes:
                if m[6].get('is-current'): return m[0], m
            for m in modes:
                if m[6].get('is-preferred'): return m[0], m

lm = []
x_right = 0
for x, y, scale, transform, primary, mons, _p in logical:
    if any(m[0] == PAD for m in mons): continue
    mons_cfg = [(m[0], cur_mode(m[0])[0], {}) for m in mons]
    lm.append((x, y, scale, transform, primary, mons_cfg))
    mid, m = cur_mode(mons[0][0])
    x_right = max(x_right, x + round(m[1] / scale))
# 去掉平板后，其余屏整体左移贴到 x=0（防止反复运行时越推越远）
x0 = min((l[0] for l in lm), default=0)
lm = [(x - x0, y, *rest) for x, y, *rest in lm]
x_right -= x0
if sys.argv[1] == 'on':
    modes = next(ms for (c, *_), ms, _p in monitors if c == PAD)
    hz = float(os.environ.get('PAD_HZ') or 0)
    if hz:   # 高刷模式：刷新率最接近要求的，其中分辨率最大的
        m = min(modes, key=lambda x: (abs(x[3] - hz), -x[1] * x[2]))
    else:    # 默认：最大分辨率里刷新率最高的
        big = max(x[1] * x[2] for x in modes)
        m = max((x for x in modes if x[1] * x[2] == big), key=lambda x: x[3])
    mid, scales = m[0], m[5]
    want = SCALE if SCALE else next((l[2] for l in lm if l[4]), lm[0][2] if lm else 1.5)
    scale = min(scales, key=lambda s: abs(s - want))
    if os.environ.get('PAD_SIDE') == 'right':
        lm.append((x_right, 0, scale, 0, False, [(PAD, mid, {})]))
    else:  # 左边：平板占 x=0，其余屏整体右移平板的逻辑宽度
        w = round(m[1] / scale)
        lm = [(x + w, y, *rest) for x, y, *rest in lm]
        lm.insert(0, (0, 0, scale, 0, False, [(PAD, mid, {})]))
bus.call_sync(*P, 'ApplyMonitorsConfig',
              GLib.Variant('(uua(iiduba(ssa{sv}))a{sv})', (serial, 1, lm, {})), None, 0, -1, None)
print('布局已应用:', [(l[0], l[1], round(l[2], 3), l[5][0][0]) for l in lm])
