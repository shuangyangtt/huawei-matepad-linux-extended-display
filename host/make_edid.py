#!/usr/bin/python3
"""生成幽灵显示器 EDID，带 HDMI 2.0 声明（600MHz）。四个模式：
- 2880x1920@90（默认，首选）：原分辨率。90Hz 是为了让 GNOME 录屏限速（=刷新率）不卡掉 60 帧的内容
- 2880x1920@60
- 2400x1600@144（高刷模式，PAD_HZ=144）
- 2400x1600@120（PAD_HZ=120，备选）

高刷为什么是 2400x1600：原分辨率 144Hz 要 834MHz，amdgpu 的 HDMI 上限是 600MHz（试过用 DisplayID
扩展块声明更高模式：块能解析，但模式被驱动拒绝）；2400x1600@144 是 584MHz。
为什么高刷用 144 不用 120：鸿蒙 4.0 只给白名单 App 开 144Hz，平板实际 120Hz；但幽灵屏设 120Hz 时
录屏限速只送出 ~105 帧，设 144Hz 能送 ~137 帧，平板每次刷新都有新帧。"""
import struct, sys

def dtd(pclk_khz, ha, hfp, hs, hbp, va, vfp, vs, vbp, wmm=279, hmm=186):
    hb, vb = hfp + hs + hbp, vfp + vs + vbp
    return bytes([
        (pclk_khz // 10) & 0xFF, (pclk_khz // 10) >> 8,
        ha & 0xFF, hb & 0xFF, ((ha >> 8) << 4) | (hb >> 8),
        va & 0xFF, vb & 0xFF, ((va >> 8) << 4) | (vb >> 8),
        hfp & 0xFF, hs & 0xFF, ((vfp & 0xF) << 4) | (vs & 0xF),
        ((hfp >> 8) << 6) | ((hs >> 8) << 4) | ((vfp >> 4) << 2) | (vs >> 4),
        wmm & 0xFF, hmm & 0xFF, ((wmm >> 8) << 4) | (hmm >> 8), 0, 0, 0x1E])

def timing(hz, ha=2880, va=1920):
    hfp, hs, hbp = 8, 32, 40
    vfp, vs, vbp = 3, 10, 23
    pclk = (ha + hfp + hs + hbp) * (va + vfp + vs + vbp) * hz // 1000
    return dtd(pclk, ha, hfp, hs, hbp, va, vfp, vs, vbp)

def text(tag, s):
    return bytes([0, 0, 0, tag, 0]) + (s.encode() + b'\n').ljust(13, b' ')[:13]

base = bytearray(b'\x00\xff\xff\xff\xff\xff\xff\x00')
base += bytes([0x40, 0x24, 0x01, 0x00, 0, 0, 0, 0, 1, 36, 1, 4,
               0xA2, 28, 19, 0x78, 0x06,
               0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54,
               0, 0, 0]) + b'\x01\x01' * 8
base += timing(90) + timing(60) + text(0xFC, 'PadScreen')
base += bytes([0, 0, 0, 0xFD, 0, 48, 150, 30, 250, 60, 0, 0x0A]) + b' ' * 6   # 48–150Hz, 最高 250kHz / 600MHz
base += bytes([1])
base += bytes([(-sum(base)) & 0xFF])

blocks = bytes([0x67, 0x03, 0x0C, 0x00, 0x10, 0x00, 0x00, 0x44,            # HDMI 1.4 VSDB, 340MHz
                0x67, 0xD8, 0x5D, 0xC4, 0x01, 0x78, 0x80, 0x00])           # HF-VSDB, 600MHz, SCDC
cta = bytearray([0x02, 0x03, 4 + len(blocks), 0x00]) + blocks + timing(120, 2400, 1600) + timing(144, 2400, 1600)
cta = cta.ljust(127, b'\x00')
cta += bytes([(-sum(cta)) & 0xFF])
edid = bytes(base) + bytes(cta)
assert len(edid) == 256
sys.stdout.buffer.write(edid)
