package app.padscreen

import android.app.Activity
import android.graphics.Color
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.TextView
import java.io.DataInputStream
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
                    decode(holder, input, w, h)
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
        codec.configure(fmt, holder.surface, null, 0)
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
                        codec.releaseOutputBuffer(idx, true)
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
