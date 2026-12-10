#!/usr/bin/python3
"""平板副屏 电脑端：用 Mutter 造一块虚拟显示器，H.265 编码后经 adb reverse 推给平板。"""
import os, socket, struct, subprocess, sys, threading
import gi
gi.require_version('Gst', '1.0')
gi.require_version('GstVideo', '1.0')
from gi.repository import Gio, GLib, Gst, GstVideo

PORT = 27183
W, H, FPS = int(os.environ.get('PAD_W', 2880)), int(os.environ.get('PAD_H', 1920)), int(os.environ.get('PAD_FPS', 60))
BITRATE = int(os.environ.get('PAD_KBPS', 20000))
# 用显卡做 BGRx→NV12 转换；CPU 版 videoconvert 在这个分辨率只能跑 ~40 帧
CONVERT = ('videoconvert n-threads=8 ! video/x-raw,format=NV12' if os.environ.get('PAD_CPU')
           else 'vapostproc ! video/x-raw(memory:VAMemory),format=NV12')
sent = 0
stats = {}
BUFS = int(os.environ.get('PAD_BUFS', 8))  # 虚拟屏直接画进这些缓冲区，太少会拖慢 GNOME 出帧
# 先要显存直通(DMA-BUF，零拷贝)，不行才退回普通内存
_dims = (f'width={W},height={H}' if '--monitor' in sys.argv  # 真实屏的刷新率由 GNOME 定（如 89.999），不能写死
         else f'width={W},height={H},max-framerate={FPS}/1')
SRC_CAPS = (f'video/x-raw,{_dims}' if os.environ.get('PAD_CPU')
            else f'video/x-raw(memory:DMABuf),format=DMA_DRM,{_dims}; video/x-raw,{_dims}')

Gst.init(None)
bus = Gio.bus_get_sync(Gio.BusType.SESSION)

def call(path, iface, method, args, rtype):
    return bus.call_sync('org.gnome.Mutter.ScreenCast', path, iface, method, args,
                         GLib.VariantType(rtype), Gio.DBusCallFlags.NONE, -1, None).unpack()

def rd_call(path, iface, method, args, rtype):
    return bus.call_sync('org.gnome.Mutter.RemoteDesktop', path, iface, method, args,
                         GLib.VariantType(rtype), Gio.DBusCallFlags.NONE, -1, None).unpack()

# 远程桌面会话：以后用来把平板上的触摸转成电脑的鼠标/触控输入
rd_session, = rd_call('/org/gnome/Mutter/RemoteDesktop', 'org.gnome.Mutter.RemoteDesktop', 'CreateSession', None, '(o)')
rd_id = bus.call_sync('org.gnome.Mutter.RemoteDesktop', rd_session, 'org.freedesktop.DBus.Properties', 'Get',
                      GLib.Variant('(ss)', ('org.gnome.Mutter.RemoteDesktop.Session', 'SessionId')),
                      GLib.VariantType('(v)'), Gio.DBusCallFlags.NONE, -1, None).unpack()[0]
session, = call('/org/gnome/Mutter/ScreenCast', 'org.gnome.Mutter.ScreenCast', 'CreateSession',
                GLib.Variant('(a{sv})', ({'remote-desktop-session-id': GLib.Variant('s', rd_id)},)), '(o)')
# --monitor HDMI-1：录一块真实（幽灵）显示器，能跑满 60 帧；不给则用 GNOME 虚拟屏（最多约 30 帧）
MONITOR = sys.argv[sys.argv.index('--monitor') + 1] if '--monitor' in sys.argv else None
if MONITOR:
    stream, = call(session, 'org.gnome.Mutter.ScreenCast.Session', 'RecordMonitor',
                   GLib.Variant('(sa{sv})', (MONITOR, {'cursor-mode': GLib.Variant('u', 1)})), '(o)')
else:
    stream, = call(session, 'org.gnome.Mutter.ScreenCast.Session', 'RecordVirtual',
                   GLib.Variant('(a{sv})', ({'cursor-mode': GLib.Variant('u', 1),
                                             'is-platform': GLib.Variant('b', True)},)), '(o)')

def pointer_to(x, y):
    rd_call(rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', 'NotifyPointerMotionAbsolute',
            GLib.Variant('(sdd)', (stream, float(x), float(y))), '()')
loop = GLib.MainLoop()
client = None
lock = threading.Lock()
need_key = True
pipeline = None

def on_sample(sink):
    global client, need_key
    sample = sink.emit('pull-sample')
    buf = sample.get_buffer()
    with lock:
        if client is None:
            return Gst.FlowReturn.OK
        if need_key:
            if buf.has_flags(Gst.BufferFlags.DELTA_UNIT):
                return Gst.FlowReturn.OK
            need_key = False
        ok, info = buf.map(Gst.MapFlags.READ)
        try:
            client.sendall(struct.pack('>I', info.size) + bytes(info.data))
            global sent; sent += 1
        except OSError:
            print('平板断开')
            client.close(); client = None
        finally:
            buf.unmap(info)
    return Gst.FlowReturn.OK

def start_pipeline(node):
    global pipeline
    desc = (f'pipewiresrc name=src path={node} min-buffers={BUFS} max-buffers=16 do-timestamp=true keepalive-time=500 ! '
            f'capsfilter name=srccaps ! '
            f'queue leaky=downstream max-size-buffers=1 ! {CONVERT} ! '
            f'vah265enc name=enc bitrate={BITRATE} key-int-max={FPS*2} b-frames=0 rate-control=cbr target-usage=7 ! '
            f'h265parse config-interval=-1 ! video/x-h265,stream-format=byte-stream,alignment=au ! '
            f'appsink name=sink emit-signals=true sync=false max-buffers=2 drop=true')
    pipeline = Gst.parse_launch(desc)
    pipeline.get_by_name('srccaps').set_property('caps', Gst.Caps.from_string(SRC_CAPS))
    pipeline.get_by_name('sink').connect('new-sample', on_sample)
    if '-v' in sys.argv:
        src = pipeline.get_by_name('src')
        src.get_static_pad('src').connect('notify::caps', lambda pad, _: print('采集格式:', pad.get_current_caps().to_string()))
        def probe(name, padname):
            def cb(pad, info):
                stats[name] = stats.get(name, 0) + 1; return Gst.PadProbeReturn.OK
            pipeline.get_by_name(name).get_static_pad(padname).add_probe(Gst.PadProbeType.BUFFER, cb)
        probe('src', 'src'); probe('enc', 'sink'); probe('enc', 'src')
    b = pipeline.get_bus(); b.add_signal_watch()
    b.connect('message::error', lambda _b, m: (print('GStreamer 错误:', m.parse_error()), loop.quit()))
    pipeline.set_state(Gst.State.PLAYING)
    print(f'{"录制 " + MONITOR if MONITOR else "虚拟屏已创建"} {W}x{H}@{FPS}，等待平板连接…')
    if '--pointer-here' in sys.argv:  # 测试用：把鼠标放到平板屏中央
        GLib.timeout_add(1500, lambda: pointer_to(W / 2, H / 2) and False)

def on_signal(conn, sender, path, iface, sig, params):
    if sig == 'PipeWireStreamAdded':
        start_pipeline(params.unpack()[0])

bus.signal_subscribe(None, 'org.gnome.Mutter.ScreenCast.Stream', 'PipeWireStreamAdded', stream,
                     None, Gio.DBusSignalFlags.NONE, on_signal)
rd_call(rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', 'Start', None, '()')

def force_key():
    if pipeline:
        enc = pipeline.get_by_name('enc')
        enc.send_event(GstVideo.video_event_new_upstream_force_key_unit(Gst.CLOCK_TIME_NONE, True, 0))

def accept_loop():
    global client, need_key
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    for _ in range(20):
        try:
            srv.bind(('127.0.0.1', PORT)); break
        except OSError:
            import time; time.sleep(0.5)
    else:
        print(f'端口 {PORT} 被占用，退出'); os._exit(1)
    srv.listen(1)
    while True:
        c, _ = srv.accept()
        c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with lock:
            if client: client.close()
            client = c; need_key = True
            client.sendall(struct.pack('>II', W, H))
        print('平板已连接')
        GLib.idle_add(force_key)

threading.Thread(target=accept_loop, daemon=True).start()

def report():
    global sent
    if sent and '-v' in sys.argv:
        print(f'{sent/5:.0f} 帧/秒  各级: ' + ' '.join(f'{k}={v/5:.0f}' for k, v in stats.items()))
    stats.clear()
    sent = 0
    return True
GLib.timeout_add_seconds(5, report)
if '--no-adb' not in sys.argv:
    subprocess.run(['adb', 'reverse', f'tcp:{PORT}', f'tcp:{PORT}'], check=False)
    subprocess.run(['adb', 'shell', 'am', 'start', '-n', 'app.padscreen/.MainActivity'], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    loop.run()
except KeyboardInterrupt:
    pass
finally:
    if pipeline: pipeline.set_state(Gst.State.NULL)
    try: rd_call(rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', 'Stop', None, '()')
    except Exception: pass
    print('虚拟屏已关闭')
