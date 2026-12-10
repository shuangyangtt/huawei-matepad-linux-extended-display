#!/usr/bin/python3
"""平板副屏 电脑端：用 Mutter 造一块虚拟显示器，H.265 编码后经 adb reverse 推给平板。"""
import os, queue, signal, socket, struct, subprocess, sys, threading, time
import gi
gi.require_version('Gst', '1.0')
gi.require_version('GstVideo', '1.0')
from gi.repository import Gio, GLib, Gst, GstVideo

PORT = 27183
W, H, FPS = int(os.environ.get('PAD_W', 2880)), int(os.environ.get('PAD_H', 1920)), int(os.environ.get('PAD_FPS', 60))

def monitor_mode(name):
    """录真实（幽灵）屏时，分辨率和刷新率以 GNOME 当前模式为准（高刷模式是 2400x1600@144）"""
    from gi.repository import Gio as _Gio
    b = _Gio.bus_get_sync(_Gio.BusType.SESSION)
    _s, monitors, *_ = b.call_sync('org.gnome.Mutter.DisplayConfig', '/org/gnome/Mutter/DisplayConfig',
                                   'org.gnome.Mutter.DisplayConfig', 'GetCurrentState', None, None, 0, -1, None).unpack()
    for (c, *_), modes, _p in monitors:
        if c == name:
            for m in modes:
                if m[6].get('is-current'):
                    return m[1], m[2], round(m[3])
    return None

if '--monitor' in sys.argv:
    _mm = monitor_mode(sys.argv[sys.argv.index('--monitor') + 1])
    if _mm:
        W, H, FPS = _mm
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

def rd_async(method, sig, args):
    """异步发给远程桌面会话：同一连接上按顺序执行，不阻塞读触摸的线程"""
    bus.call('org.gnome.Mutter.RemoteDesktop', rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', method,
             GLib.Variant(sig, args), None, Gio.DBusCallFlags.NONE, -1, None, None)

BTN_LEFT = 0x110
TOUCH_DOWN, TOUCH_MOVE, TOUCH_UP, PEN_MOVE, PEN_DOWN, PEN_UP = range(6)

def handle_input(t, slot, x, y):
    """平板发来的触摸：手指 → 触摸，手写笔 → 鼠标（悬停移动，笔尖=左键）"""
    global pen_down
    x = min(max(x, 0.0), W - 1.0); y = min(max(y, 0.0), H - 1.0)
    if t == TOUCH_DOWN:   touching.add(slot)
    elif t == TOUCH_UP:   touching.discard(slot)
    elif t == PEN_DOWN:   pen_down = True
    elif t == PEN_UP:     pen_down = False
    if t == TOUCH_DOWN:   rd_async('NotifyTouchDown', '(sudd)', (stream, slot, x, y))
    elif t == TOUCH_MOVE: rd_async('NotifyTouchMotion', '(sudd)', (stream, slot, x, y))
    elif t == TOUCH_UP:   rd_async('NotifyTouchUp', '(u)', (slot,))
    elif t == PEN_MOVE:   rd_async('NotifyPointerMotionAbsolute', '(sdd)', (stream, x, y))
    elif t == PEN_DOWN:
        rd_async('NotifyPointerMotionAbsolute', '(sdd)', (stream, x, y))
        rd_async('NotifyPointerButton', '(ib)', (BTN_LEFT, True))
    elif t == PEN_UP:
        rd_async('NotifyPointerMotionAbsolute', '(sdd)', (stream, x, y))
        rd_async('NotifyPointerButton', '(ib)', (BTN_LEFT, False))

touching, pen_down = set(), False

def release_all():
    """断线时手指/笔还按着：全部松开，免得电脑以为一直在按"""
    global pen_down
    for slot in list(touching):
        rd_async('NotifyTouchUp', '(u)', (slot,))
    touching.clear()
    if pen_down:
        rd_async('NotifyPointerButton', '(ib)', (BTN_LEFT, False)); pen_down = False

def input_loop(c):
    buf = b''
    try:
        while True:
            try:
                data = c.recv(4096)
            except socket.timeout:
                if client is c: continue
                break
            if not data: break
            buf += data
            while len(buf) >= 10:
                t, slot, x, y = struct.unpack('>BBff', buf[:10]); buf = buf[10:]
                handle_input(t, slot, x, y)
    except OSError:
        pass
    drop_client(c, '平板断开')

def pointer_to(x, y):
    rd_call(rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', 'NotifyPointerMotionAbsolute',
            GLib.Variant('(sdd)', (stream, float(x), float(y))), '()')
loop = GLib.MainLoop()
client = None
lock = threading.Lock()
need_key = True
pipeline = None

# 发送走独立线程 + 小队列：平板跟不上时丢掉积压、等下一个关键帧，延迟不会越积越大
send_q = queue.Queue()
MAX_BACKLOG = 3

def on_sample(sink):
    global need_key
    buf = sink.emit('pull-sample').get_buffer()
    if client is None:
        return Gst.FlowReturn.OK
    key = not buf.has_flags(Gst.BufferFlags.DELTA_UNIT)
    if need_key and not key:
        return Gst.FlowReturn.OK
    if send_q.qsize() >= MAX_BACKLOG:          # 积压了：清空，从下一个关键帧重新开始
        drain(send_q)
        need_key = True
        GLib.idle_add(force_key)
        return Gst.FlowReturn.OK
    need_key = False
    ok, info = buf.map(Gst.MapFlags.READ)
    data = struct.pack('>I', info.size) + bytes(info.data)
    buf.unmap(info)
    send_q.put(data)
    return Gst.FlowReturn.OK

def drain(q):
    try:
        while True: q.get_nowait()
    except queue.Empty:
        pass

def send_loop():
    global client, sent
    while True:
        data = send_q.get()
        c = client
        if c is None: continue
        try:
            c.sendall(data); sent += 1
        except OSError:
            drop_client(c, '平板断开')

def drop_client(c, why):
    global client
    with lock:
        if client is not c: return
        client = None
    try: c.close()
    except OSError: pass
    drain(send_q)
    release_all()
    print(why)

threading.Thread(target=send_loop, daemon=True).start()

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
    b.connect('message::error', lambda _b, m: on_error(_b, m))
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
        c.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
        c.settimeout(3)   # 平板卡死时 3 秒内判定断开
        if client: drop_client(client, '旧连接被替换')
        try:
            c.sendall(struct.pack('>II', W, H))
        except OSError:
            c.close(); continue
        with lock:
            client = c; need_key = True
        print('平板已连接')
        threading.Thread(target=input_loop, args=(c,), daemon=True).start()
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
def adb(*args):
    try:
        return subprocess.run(['adb', *args], capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        return None

def adb_watchdog():
    """每 3 秒检查：平板在不在、端口转发还在不在（拔插 USB 后会丢），丢了就重建并打开 App"""
    was_ok = None
    while True:
        st = adb('get-state')
        ok = st is not None and st.stdout.strip() == 'device'
        if ok:
            rl = adb('reverse', '--list')
            if rl is not None and f'tcp:{PORT}' not in rl.stdout:
                adb('reverse', f'tcp:{PORT}', f'tcp:{PORT}')
                adb('shell', 'am', 'start', '-n', 'app.padscreen/.MainActivity')
                print('已建立 USB 转发并打开平板 App')
        if ok != was_ok and was_ok is not None:
            print('平板已接上 USB' if ok else '平板 USB 断开，等待重新连接…')
        was_ok = ok
        time.sleep(3)

if '--no-adb' not in sys.argv:
    threading.Thread(target=adb_watchdog, daemon=True).start()

exit_code = 0
def on_error(_b, m):
    global exit_code
    print('GStreamer 错误:', m.parse_error()); exit_code = 2; loop.quit()
try:
    gi.require_version('GLibUnix', '2.0')
    from gi.repository import GLibUnix
    _sig_add = GLibUnix.signal_add
except (ImportError, ValueError):
    _sig_add = GLib.unix_signal_add
for _s in (signal.SIGTERM, signal.SIGINT):
    _sig_add(GLib.PRIORITY_DEFAULT, _s, lambda: loop.quit() or False)
# GNOME 那边会话被关（比如显示器被拔/重排）也要退出，让外层重启
bus.signal_subscribe(None, 'org.gnome.Mutter.ScreenCast.Session', 'Closed', session, None,
                     Gio.DBusSignalFlags.NONE, lambda *a: (print('GNOME 关闭了录屏会话'), globals().__setitem__('exit_code', 3), loop.quit()))
try:
    loop.run()
except KeyboardInterrupt:
    pass
finally:
    release_all()
    if pipeline: pipeline.set_state(Gst.State.NULL)
    try: rd_call(rd_session, 'org.gnome.Mutter.RemoteDesktop.Session', 'Stop', None, '()')
    except Exception: pass
    print('已关闭')
    sys.stdout.flush()
    os._exit(exit_code)
