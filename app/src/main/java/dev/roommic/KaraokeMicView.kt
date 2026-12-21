package dev.roommic

import android.content.Context
import android.graphics.*
import android.os.SystemClock
import android.view.View
import kotlin.math.*

data class MicTheme(val name: String, val primary: Int, val secondary: Int, val glow: Int)

val MIC_THEMES = listOf(
    MicTheme("Mint", Color.rgb(77, 242, 194), Color.rgb(41, 198, 246), Color.argb(120, 77, 242, 194)),
    MicTheme("Pink", Color.rgb(255, 86, 206), Color.rgb(255, 114, 133), Color.argb(125, 255, 86, 206)),
    MicTheme("Gold", Color.rgb(255, 209, 92), Color.rgb(255, 134, 66), Color.argb(120, 255, 196, 78)),
    MicTheme("Violet", Color.rgb(166, 120, 255), Color.rgb(76, 201, 240), Color.argb(125, 166, 120, 255)),
)

/** Interactive stylized handheld karaoke microphone with reactive voice rings and glow. */
class KaraokeMicView(context: Context) : View(context) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
    }
    private val clipPath = Path()
    private val bodyPath = Path()
    private val rect = RectF()

    var themeIndex: Int = 0
        set(value) {
            field = value.coerceIn(0, MIC_THEMES.lastIndex)
            invalidate()
        }

    private var live = false
    private var targetLevel = 0f
    private var smoothLevel = 0f
    private var clipFlash = 0f
    private var lastFrameMs = SystemClock.uptimeMillis()

    init {
        isClickable = true
        isFocusable = true
        contentDescription = "Karaoke microphone toggle"
    }

    fun updateAudio(isLive: Boolean, normalizedLevel: Float, isClipping: Boolean) {
        live = isLive
        targetLevel = if (isLive) normalizedLevel.coerceIn(0f, 1f) else 0f
        if (isLive && isClipping) clipFlash = 1f
        postInvalidateOnAnimation()
    }

    fun setStagePreview(isLive: Boolean) {
        live = isLive
        targetLevel = if (isLive) 0.35f else 0f
        invalidate()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val density = resources.displayMetrics.density
        val desiredW = (260 * density).toInt()
        val desiredH = (320 * density).toInt()
        val w = resolveSize(desiredW, widthMeasureSpec)
        val h = resolveSize(desiredH, heightMeasureSpec)
        setMeasuredDimension(w, h)
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val now = SystemClock.uptimeMillis()
        val dt = ((now - lastFrameMs).coerceIn(1L, 64L)) / 1000f
        lastFrameMs = now

        val attack = if (targetLevel > smoothLevel) 18f else 7f
        smoothLevel += (targetLevel - smoothLevel) * (1f - exp(-attack * dt))
        if (smoothLevel < 0.002f) smoothLevel = 0f
        clipFlash = max(0f, clipFlash - dt * 2.8f)

        val w = width.toFloat()
        val h = height.toFloat()
        val cx = w * 0.5f
        val scale = min(w / 260f, h / 320f)
        val headCy = h * 0.37f
        val headR = 60f * scale

        val theme = MIC_THEMES[themeIndex]
        val mutedColor = Color.rgb(120, 134, 158)
        val clipColor = Color.rgb(255, 86, 86)
        val activeColor = when {
            !live -> mutedColor
            clipFlash > 0.1f -> blendColor(theme.primary, clipColor, clipFlash)
            else -> blendColor(theme.primary, theme.secondary, (smoothLevel * 0.85f).coerceIn(0f, 1f))
        }

        val t = (now % 60000L) / 1000f

        // 1. Soft radial stage spotlight glow behind the capsule
        val haloR = headR * (1.55f + (if (live) 0.2f * sin(t * 2.4f) + smoothLevel * 0.95f else 0f))
        val haloAlpha = if (live) (88 + (smoothLevel * 125).toInt()).coerceAtMost(215) else 34
        paint.shader = RadialGradient(
            cx, headCy, max(1f, haloR),
            intArrayOf(withAlpha(activeColor, haloAlpha), withAlpha(theme.secondary, haloAlpha / 3), Color.TRANSPARENT),
            floatArrayOf(0.15f, 0.6f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, headCy, haloR, paint)
        paint.shader = null

        // 2. Reactive concentric pulse rings + radial voice bars when live
        if (live) {
            for (rIdx in 0..2) {
                val phase = ((t * 0.72f + rIdx * 0.333f) % 1f)
                val ringR = headR * (1.08f + phase * (0.65f + smoothLevel * 0.75f))
                val ringAlpha = ((1f - phase) * (42f + smoothLevel * 145f)).toInt().coerceIn(0, 200)
                stroke.color = withAlpha(if (rIdx % 2 == 0) activeColor else theme.secondary, ringAlpha)
                stroke.strokeWidth = (2.2f + smoothLevel * 2.4f) * scale
                canvas.drawCircle(cx, headCy, ringR, stroke)
            }

            // 32 radial neon voice rays hugging the upper arc around the capsule
            val barCount = 32
            for (i in 0 until barCount) {
                val angle = (-215f + (250f * i / (barCount - 1))) * (PI.toFloat() / 180f)
                val wave = 0.55f + 0.45f * sin(t * 7.5f + i * 0.72f) * cos(t * 3.1f - i * 0.31f)
                val barLen = (6f + smoothLevel * 38f * wave + 3.5f * (0.5f + 0.5f * sin(t * 3f + i))) * scale
                val r0 = headR * 1.14f
                val r1 = r0 + barLen
                val x0 = cx + cos(angle) * r0
                val y0 = headCy + sin(angle) * r0
                val x1 = cx + cos(angle) * r1
                val y1 = headCy + sin(angle) * r1
                val frac = i.toFloat() / (barCount - 1)
                val barColor = if (clipFlash > 0.15f) clipColor else blendColor(theme.primary, theme.secondary, frac)
                stroke.color = withAlpha(barColor, (125 + (smoothLevel * 130).toInt()).coerceAtMost(255))
                stroke.strokeWidth = 3.2f * scale
                canvas.drawLine(x0, y0, x1, y1, stroke)
            }
        } else {
            // Subtle idle standby ring when muted
            stroke.color = withAlpha(Color.rgb(255, 118, 111), 85)
            stroke.strokeWidth = 2.4f * scale
            canvas.drawCircle(cx, headCy, headR * 1.18f, stroke)
        }

        // 3. Tapered satin metallic microphone handle
        val neckY = headCy + headR * 0.80f
        val baseY = headCy + headR * 2.95f
        val topHalfW = 24f * scale
        val botHalfW = 15f * scale

        bodyPath.reset()
        bodyPath.moveTo(cx - topHalfW, neckY)
        bodyPath.lineTo(cx + topHalfW, neckY)
        bodyPath.lineTo(cx + botHalfW, baseY - 10f * scale)
        bodyPath.quadTo(cx, baseY + 6f * scale, cx - botHalfW, baseY - 10f * scale)
        bodyPath.close()

        paint.shader = LinearGradient(
            cx - topHalfW, neckY, cx + topHalfW, neckY,
            intArrayOf(Color.rgb(24, 30, 44), Color.rgb(62, 74, 98), Color.rgb(34, 42, 58), Color.rgb(16, 20, 31)),
            floatArrayOf(0f, 0.34f, 0.72f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawPath(bodyPath, paint)
        paint.shader = null

        // Subtle metallic collar right under the grille
        rect.set(cx - topHalfW * 1.08f, neckY - 4f * scale, cx + topHalfW * 1.08f, neckY + 9f * scale)
        paint.color = Color.rgb(86, 100, 124)
        canvas.drawRoundRect(rect, 5f * scale, 5f * scale, paint)

        // Glowing handle power pill / switch LED
        val ledY = neckY + 34f * scale
        val ledColor = if (live) activeColor else Color.rgb(255, 102, 102)
        rect.set(cx - 5.5f * scale, ledY - 12f * scale, cx + 5.5f * scale, ledY + 12f * scale)
        paint.color = Color.rgb(14, 18, 28)
        canvas.drawRoundRect(rect, 5.5f * scale, 5.5f * scale, paint)
        paint.color = ledColor
        canvas.drawCircle(cx, if (live) ledY - 4.5f * scale else ledY + 4.5f * scale, 3.8f * scale, paint)

        // Bottom XLR accent ring
        stroke.color = withAlpha(activeColor, if (live) 150 else 55)
        stroke.strokeWidth = 2.5f * scale
        canvas.drawLine(cx - botHalfW * 0.75f, baseY - 15f * scale, cx + botHalfW * 0.75f, baseY - 15f * scale, stroke)

        // 4. Ball-head mesh grille capsule
        canvas.save()
        clipPath.reset()
        clipPath.addCircle(cx, headCy, headR, Path.Direction.CW)
        canvas.clipPath(clipPath)

        // Metallic sphere base
        paint.shader = RadialGradient(
            cx - headR * 0.32f, headCy - headR * 0.34f, headR * 1.45f,
            intArrayOf(Color.rgb(154, 168, 192), Color.rgb(64, 75, 96), Color.rgb(24, 30, 44)),
            floatArrayOf(0f, 0.55f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, headCy, headR, paint)
        paint.shader = null

        // Subtle internal neon inner glow reflecting through the mesh
        if (live) {
            paint.shader = RadialGradient(
                cx, headCy, headR * 0.9f,
                intArrayOf(withAlpha(activeColor, (55 + smoothLevel * 85).toInt()), Color.TRANSPARENT),
                floatArrayOf(0f, 1f),
                Shader.TileMode.CLAMP
            )
            canvas.drawCircle(cx, headCy, headR, paint)
            paint.shader = null
        }

        // Woven diamond wire-mesh texture
        stroke.color = Color.argb(95, 12, 16, 26)
        stroke.strokeWidth = 2.0f * scale
        val step = 10.5f * scale
        var d = -headR * 2f
        while (d <= headR * 2f) {
            canvas.drawLine(cx - headR + d, headCy - headR, cx + headR + d, headCy + headR, stroke)
            canvas.drawLine(cx - headR + d, headCy + headR, cx + headR + d, headCy - headR, stroke)
            d += step
        }

        // Specular top-left sheen
        paint.shader = RadialGradient(
            cx - headR * 0.35f, headCy - headR * 0.38f, headR * 0.6f,
            intArrayOf(Color.argb(90, 255, 255, 255), Color.TRANSPARENT),
            floatArrayOf(0f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx - headR * 0.35f, headCy - headR * 0.38f, headR * 0.6f, paint)
        paint.shader = null

        // Classic stage mic equator band (glowing neon!)
        val bandHalf = 6.5f * scale
        rect.set(cx - headR - 4f, headCy - bandHalf, cx + headR + 4f, headCy + bandHalf)
        paint.shader = LinearGradient(
            cx - headR, headCy, cx + headR, headCy,
            intArrayOf(withAlpha(activeColor, 175), activeColor, withAlpha(if (live) theme.secondary else mutedColor, 210), withAlpha(activeColor, 155)),
            floatArrayOf(0f, 0.35f, 0.7f, 1f),
            Shader.TileMode.CLAMP
        )
        canvas.drawRect(rect, paint)
        paint.shader = null

        canvas.restore()

        // Crisp rim outline on capsule
        stroke.color = withAlpha(activeColor, if (live) 220 else 110)
        stroke.strokeWidth = 2.6f * scale
        canvas.drawCircle(cx, headCy, headR, stroke)

        // Subtle diagonal mute slash when muted so state is obvious across a dark room
        if (!live) {
            val s = headR * 0.68f
            stroke.color = Color.argb(215, 255, 110, 110)
            stroke.strokeWidth = 5.5f * scale
            canvas.drawLine(cx - s, headCy - s, cx + s, headCy + s, stroke)
        }

        if (live || smoothLevel > 0.002f || clipFlash > 0f) {
            postInvalidateOnAnimation()
        }
    }

    private fun withAlpha(color: Int, alpha: Int): Int =
        Color.argb(alpha.coerceIn(0, 255), Color.red(color), Color.green(color), Color.blue(color))

    private fun blendColor(a: Int, b: Int, t: Float): Int {
        val f = t.coerceIn(0f, 1f)
        val r = (Color.red(a) + (Color.red(b) - Color.red(a)) * f).roundToInt()
        val g = (Color.green(a) + (Color.green(b) - Color.green(a)) * f).roundToInt()
        val bl = (Color.blue(a) + (Color.blue(b) - Color.blue(a)) * f).roundToInt()
        return Color.rgb(r, g, bl)
    }
}
