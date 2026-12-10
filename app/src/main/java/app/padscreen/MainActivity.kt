package app.padscreen

import android.app.Activity
import android.graphics.Color
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import java.io.DataInputStream
import java.io.DataOutputStream
import java.util.concurrent.LinkedBlockingQueue
import java.io.EOFException
import java.net.InetSocketAddress
import java.net.Socket

/** 平板副屏：从 127.0.0.1:27183（adb reverse 到电脑）收 H.265 帧，全屏解码显示。 */
class MainActivity : Activity(), SurfaceHolder.Callback {
    private lateinit var surfaceView: SurfaceView
    private lateinit var status: TextView
    @Volatile private var running = false
    private var worker: Thread? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        requestMaxRefreshRate()
        surfaceView = SurfaceView(this)
        status = TextView(this).apply {
            setTextColor(Color.LTGRAY); textSize = 22f; gravity = Gravity.CENTER
            text = "等待电脑…\n\n在电脑上运行 padscreen"
        }
        val root = FrameLayout(this).apply {
            setBackgroundColor(Color.BLACK)
            addView(surfaceView, FrameLayout.LayoutParams(-1, -1))
            addView(status, FrameLayout.LayoutParams(-1, -1))
        }
        setContentView(root)
        surfaceView.holder.addCallback(this)
        surfaceView.setOnTouchListener { _, e -> onTouch(e); true }
        surfaceView.setOnHoverListener { _, e -> onHover(e); true }
    }

    // ---- 触摸回传：手指 → 电脑触摸；手写笔 → 电脑鼠标（悬停移动，笔尖=左键）----
    // 消息 10 字节：type(1) slot(1) x(float) y(float)，坐标是视频像素
    private val outQueue = LinkedBlockingQueue<ByteArray>()
    @Volatile private var videoW = 0
    @Volatile private var videoH = 0

    private fun send(type: Int, slot: Int, x: Float, y: Float) {
        if (videoW == 0 || currentSocket == null) return
        val vx = x * videoW / surfaceView.width
        val vy = y * videoH / surfaceView.height
        val b = java.nio.ByteBuffer.allocate(10)
        b.put(type.toByte()); b.put(slot.toByte()); b.putFloat(vx); b.putFloat(vy)
        outQueue.offer(b.array())
    }

    private fun onTouch(e: MotionEvent) {
        val i = e.actionIndex
        val pen = e.getToolType(i) == MotionEvent.TOOL_TYPE_STYLUS
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN, MotionEvent.ACTION_POINTER_DOWN ->
                send(if (pen) PEN_DOWN else TOUCH_DOWN, e.getPointerId(i), e.getX(i), e.getY(i))
            MotionEvent.ACTION_MOVE -> for (k in 0 until e.pointerCount) {
                val p = e.getToolType(k) == MotionEvent.TOOL_TYPE_STYLUS
                send(if (p) PEN_MOVE else TOUCH_MOVE, e.getPointerId(k), e.getX(k), e.getY(k))
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP ->
                send(if (pen) PEN_UP else TOUCH_UP, e.getPointerId(i), e.getX(i), e.getY(i))
            MotionEvent.ACTION_CANCEL -> for (k in 0 until e.pointerCount)
                send(if (e.getToolType(k) == MotionEvent.TOOL_TYPE_STYLUS) PEN_UP else TOUCH_UP,
                     e.getPointerId(k), e.getX(k), e.getY(k))
        }
    }

    private fun onHover(e: MotionEvent) {
        if (e.actionMasked == MotionEvent.ACTION_HOVER_MOVE || e.actionMasked == MotionEvent.ACTION_HOVER_ENTER)
            send(PEN_MOVE, 0, e.x, e.y)
    }

    companion object {
        const val TOUCH_DOWN = 0; const val TOUCH_MOVE = 1; const val TOUCH_UP = 2
        const val PEN_MOVE = 3; const val PEN_DOWN = 4; const val PEN_UP = 5
    }

    /** 请求屏幕最高刷新率（MatePad Pro 13.2 是 144Hz）；鸿蒙默认按自己的策略给 60/120 */
    private fun requestMaxRefreshRate() {
        @Suppress("DEPRECATION")
        val display = if (Build.VERSION.SDK_INT >= 30) display else windowManager.defaultDisplay
        val cur = display?.mode ?: return
        val best = display.supportedModes
            .filter { it.physicalWidth == cur.physicalWidth && it.physicalHeight == cur.physicalHeight }
            .maxByOrNull { it.refreshRate } ?: return
        window.attributes = window.attributes.apply {
            preferredDisplayModeId = best.modeId
            @Suppress("DEPRECATION")
            preferredRefreshRate = best.refreshRate
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideBars()
    }

    private fun hideBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            window.insetsController?.let {
                it.hide(WindowInsets.Type.systemBars())
                it.systemBarsBehavior = WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            }
        } else {
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_FULLSCREEN or
                View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY)
        }
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        running = true
        worker = Thread { runLoop(holder) }.also { it.start() }
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {}

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        running = false
        worker?.interrupt()
        currentSocket?.runCatching { close() }
        worker?.join(1000)
        worker = null
    }

    @Volatile private var currentSocket: Socket? = null

    private fun setStatus(s: String?) = runOnUiThread {
        status.visibility = if (s == null) View.GONE else View.VISIBLE
        if (s != null) status.text = s
    }

    private fun runLoop(holder: SurfaceHolder) {
        while (running) {
            try {
                Socket().use { sock ->
                    currentSocket = sock
                    sock.tcpNoDelay = true
                    sock.receiveBufferSize = 1 shl 20
                    sock.connect(InetSocketAddress("127.0.0.1", 27183), 1000)
                    val input = DataInputStream(sock.getInputStream().buffered(1 shl 20))
                    val w = input.readInt(); val h = input.readInt()
                    videoW = w; videoH = h
                    outQueue.clear()
                    val out = DataOutputStream(sock.getOutputStream())
                    val sender = Thread {
                        try { while (true) { out.write(outQueue.take()); if (outQueue.isEmpty()) out.flush() } }
                        catch (_: Exception) {}
                    }.also { it.start() }
                    try { decode(holder, input, w, h) } finally { sender.interrupt() }
                }
            } catch (e: Exception) {
                if (!running) break
                setStatus("等待电脑…\n\n在电脑上运行 padscreen")
                try { Thread.sleep(1000) } catch (_: InterruptedException) { break }
            }
        }
    }

    private fun decode(holder: SurfaceHolder, input: DataInputStream, w: Int, h: Int) {
        val fmt = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_HEVC, w, h)
        fmt.setInteger(MediaFormat.KEY_PRIORITY, 0)
        val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_VIDEO_HEVC)
        // 海思解码器不认 KEY_LOW_LATENCY，带上会配置失败，只在明确支持时才开
        if (Build.VERSION.SDK_INT >= 30 && codec.codecInfo
                .getCapabilitiesForType(MediaFormat.MIMETYPE_VIDEO_HEVC)
                .isFeatureSupported(android.media.MediaCodecInfo.CodecCapabilities.FEATURE_LowLatency))
            fmt.setInteger(MediaFormat.KEY_LOW_LATENCY, 1)
        if (Build.VERSION.SDK_INT >= 31)
            holder.surface.setFrameRate(144f, android.view.Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE,
                                        android.view.Surface.CHANGE_FRAME_RATE_ALWAYS)
        else if (Build.VERSION.SDK_INT >= 30)
            holder.surface.setFrameRate(144f, android.view.Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE)
        // 让解码器按最高性能跑（默认按省电频率，2400x1600 只能解 ~100 帧/秒，高刷模式会积压）。
        // 海思解码器对不认识的参数会直接配置失败，所以失败就去掉参数重来。
        val fast = MediaFormat(fmt).apply {
            setInteger(MediaFormat.KEY_OPERATING_RATE, Short.MAX_VALUE.toInt())
        }
        try {
            codec.configure(fast, holder.surface, null, 0)
            android.util.Log.i("padscreen", "解码器: 最高性能模式")
        } catch (e: Exception) {
            android.util.Log.i("padscreen", "解码器不接受 OPERATING_RATE，用默认: $e")
            codec.reset()
            codec.configure(fmt, holder.surface, null, 0)
        }
        codec.start()
        val outThread = Thread {
            val info = MediaCodec.BufferInfo()
            var first = true
            var frames = 0L; var latSum = 0L; var statStart = System.nanoTime() / 1000
            try {
                while (running) {
                    val idx = codec.dequeueOutputBuffer(info, 50_000)
                    if (idx >= 0) {
                        val now = System.nanoTime() / 1000
                        latSum += now - info.presentationTimeUs; frames++
                        if (now - statStart > 2_000_000) {
                            android.util.Log.i("padscreen", "显示 ${frames * 1_000_000 / (now - statStart)} 帧/秒, 解码平均 ${latSum / frames / 1000} ms")
                            frames = 0; latSum = 0; statStart = now
                        }
                        // 带时间戳交给系统：屏幕刷新跟不上时 SurfaceFlinger 直接丢旧帧、显示最新的，
                        // 不会在显示队列里排队（之前 100 帧/秒 推到 60Hz 屏，延迟涨到 112ms）
                        codec.releaseOutputBuffer(idx, System.nanoTime())
                        if (first) { first = false; setStatus(null) }
                    }
                }
            } catch (_: Exception) {}
        }
        outThread.start()
        var buf = ByteArray(1 shl 20)
        try {
            while (running) {
                val len = input.readInt()
                if (len > buf.size) buf = ByteArray(len)
                input.readFully(buf, 0, len)
                var idx: Int
                do { idx = codec.dequeueInputBuffer(20_000) } while (idx < 0 && running)
                if (idx < 0) break
                codec.getInputBuffer(idx)!!.apply { clear(); put(buf, 0, len) }
                codec.queueInputBuffer(idx, 0, len, System.nanoTime() / 1000, 0)
            }
        } finally {
            outThread.interrupt()
            runCatching { codec.stop() }
            outThread.join(500)
            codec.release()
        }
    }
}
