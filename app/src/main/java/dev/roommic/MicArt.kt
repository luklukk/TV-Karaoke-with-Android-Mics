package dev.roommic

import android.content.Context
import android.graphics.*
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.*

/**
 * Draws the shared microphone artwork in linux/ui/themes/mic-themes.json.
 * The browser page draws the same file in linux/ui/mic-art.js, so keep the two readers in step.
 */
class MicArt private constructor(root: JSONObject) {
    class State {
        var live = false
        var level = 0f
        var clip = 0f
        var clock = 0f // seconds of character movement, slower while muted
        var flow = 0f // seconds of background drift, faster while singing
    }

    private val boxW = root.getJSONArray("box").getDouble(0).toFloat()
    private val boxH = root.getJSONArray("box").getDouble(1).toFloat()
    private val head = root.getJSONArray("head").floats()
    private val defs = root.getJSONObject("defs")
    private val shapes = root.getJSONObject("shapes")
    val themes = root.getJSONArray("themes").objects().map { Theme(it) }

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }

    inner class Theme(spec: JSONObject) {
        val id: String = spec.getString("id")
        val name: String = spec.getString("name")
        val emoji: String = spec.getString("emoji")
        val primary = parse(spec.getString("primary"))
        val secondary = parse(spec.getString("secondary"))
        internal val parts by lazy { spec.getJSONArray("parts").objects().map { Part(it.resolve()) } }
        internal val ambient = Ambient(spec.getJSONObject("ambient"))
    }

    internal inner class Ambient(spec: JSONObject) {
        val shape = pathOf(shapes.getString(spec.getString("shape")))
        val count = spec.getInt("n")
        val vx = spec.getDouble("vx").toFloat()
        val vy = spec.getDouble("vy").toFloat()
        val size = spec.getJSONArray("size").floats()
        val spin = spec.getDouble("spin").toFloat()
        val outline = spec.optInt("outline") == 1
        val colors = spec.getJSONArray("colors").let { list -> List(list.length()) { Ink(list.getString(it)) } }
    }

    private class Move(spec: JSONArray) {
        val property: String = spec.getString(0)
        val n = FloatArray(5) { spec.optDouble(it + 1, 0.0).toFloat() }
    }

    /** A flat color or gradient, prepared for singing and for muted. */
    internal class Ink(spec: Any) {
        val color = if (spec is String) intArrayOf(parse(spec), mute(parse(spec))) else intArrayOf(Color.BLACK, Color.BLACK)
        val shader = if (spec is JSONArray) arrayOf(gradient(spec, false), gradient(spec, true)) else null

        private fun gradient(spec: JSONArray, muted: Boolean): Shader {
            val linear = spec.getString(0) == "l"
            val first = if (linear) 5 else 4
            val at = FloatArray(first - 1) { spec.getDouble(it + 1).toFloat() }
            val stops = IntArray(spec.length() - first) {
                parse(spec.getString(first + it)).let { c -> if (muted) mute(c) else c }
            }
            return if (linear) LinearGradient(at[0], at[1], at[2], at[3], stops, null, Shader.TileMode.CLAMP)
            else RadialGradient(at[0], at[1], at[2], stops, null, Shader.TileMode.CLAMP)
        }
    }

    internal inner class Part(spec: JSONObject) {
        val on: String = spec.optString("on")
        val mirror = spec.optInt("m") == 1
        val alpha = spec.optDouble("o", 1.0).toFloat()
        val pivot = spec.optJSONArray("p")?.floats() ?: floatArrayOf(180f, 300f)
        private val moves = spec.optJSONArray("a")?.let { a -> List(a.length()) { Move(a.getJSONArray(it)) } }.orEmpty()
        val clip = spec.opt("clip")?.let { pathOf(it) }
        val path = (spec.opt("d") ?: spec.opt("e") ?: spec.opt("c"))?.let { pathOf(it) }
        val fill = spec.opt("f")?.let { Ink(it) }
        val stroke = spec.opt("s")?.let { Ink(it) }
        val width = spec.optDouble("w", 0.0).toFloat()
        val kids = spec.optJSONArray("g")?.objects().orEmpty().map { Part(it.resolve()) }

        fun draw(canvas: Canvas, s: State, parentAlpha: Float, flip: Boolean = false) {
            if (on.isNotEmpty() && on != (if (s.live) "live" else "muted")) return
            if (mirror && !flip) draw(canvas, s, parentAlpha, true)
            var dx = 0f
            var dy = 0f
            var rot = 0f
            var sx = 1f
            var sy = 1f
            var a = alpha * parentAlpha
            for (move in moves) {
                val n = move.n
                if (move.property == "blink") {
                    val left = (s.clock + n[1]) % n[0]
                    if (left < 0.16f) sy *= max(0.08f, abs(left - 0.08f) / 0.08f)
                    continue
                }
                // swing, speed, phase, push per voice level, extra swing per voice level
                val v = (n[0] + n[4] * s.level) * sin(s.clock * n[1] + n[2]) + n[3] * s.level
                when (move.property) {
                    "x" -> dx += v
                    "y" -> dy += v
                    "rot" -> rot += v
                    "sx" -> sx *= 1 + v
                    "sy" -> sy *= 1 + v
                    "o" -> a *= max(0f, 1 - abs(n[0]) + v)
                }
            }
            val saved = canvas.save()
            if (flip) canvas.scale(-1f, 1f, 180f, 0f)
            if (moves.isNotEmpty()) {
                canvas.translate(dx, dy)
                canvas.rotate(rot, pivot[0], pivot[1])
                canvas.scale(sx, sy, pivot[0], pivot[1])
            }
            clip?.let { canvas.clipPath(it) }
            if (path != null) {
                fill?.let { use(it, s, a, Paint.Style.FILL); canvas.drawPath(path, paint) }
                stroke?.let {
                    use(it, s, a, Paint.Style.STROKE)
                    paint.strokeWidth = width
                    canvas.drawPath(path, paint)
                }
                paint.shader = null
            }
            for (kid in kids) kid.draw(canvas, s, a)
            canvas.restoreToCount(saved)
        }
    }

    private fun use(ink: Ink, s: State, alpha: Float, style: Paint.Style) {
        val muted = if (s.live) 0 else 1
        paint.style = style
        paint.shader = ink.shader?.get(muted)
        paint.color = fade(ink.color[muted], alpha)
    }

    private fun JSONObject.resolve(): JSONObject =
        if (has("use")) defs.getJSONObject(getString("use")).resolve() else this

    fun draw(canvas: Canvas, index: Int, s: State, width: Float, height: Float) {
        val theme = themes[index]
        val scale = min(width / boxW, height / (boxH + 20)) // 10 units of headroom
        val saved = canvas.save()
        canvas.scale(scale, scale)
        drawAmbient(canvas, theme.ambient, s, width / scale, height / scale)
        val shake = s.clip * 5 * sin(s.clock * 70)
        canvas.translate((width / scale - boxW) / 2 + shake, (height / scale - boxH) / 2)
        drawVoice(canvas, theme, s)
        for (part in theme.parts) part.draw(canvas, s, 1f)
        canvas.restoreToCount(saved)
    }

    private fun drawAmbient(canvas: Canvas, a: Ambient, s: State, w: Float, h: Float) {
        for (i in 0 until a.count) {
            val depth = noise(i + 0.5)
            val speed = 0.6f + depth * 0.8f
            val x = (noise(i.toDouble()) * w + a.vx * speed * s.flow + sin(s.flow * 0.8f + i) * 10).mod(w + 40) - 20
            val y = (noise(i + 50.0) * h + a.vy * speed * s.flow).mod(h + 40) - 20
            val size = (a.size[0] + (a.size[1] - a.size[0]) * depth) / 10
            val alpha = (0.35f + 0.5f * depth) * (0.75f + 0.25f * sin(s.clock * 2 + i * 1.7f)) * (if (s.live) 1f else 0.5f)
            val saved = canvas.save()
            canvas.translate(x, y)
            canvas.rotate(Math.toDegrees((a.spin * s.flow * (if (i % 2 == 1) 1 else -1) + i).toDouble()).toFloat())
            canvas.scale(size, size)
            use(a.colors[i % a.colors.size], s, alpha, if (a.outline) Paint.Style.STROKE else Paint.Style.FILL)
            paint.strokeWidth = 2f
            canvas.drawPath(a.shape, paint)
            canvas.restoreToCount(saved)
        }
    }

    private fun drawVoice(canvas: Canvas, theme: Theme, s: State) {
        val (cx, cy, r) = head
        val first = if (s.clip > 0.1f) blend(theme.primary, CLIP, s.clip) else theme.primary
        val second = theme.secondary
        val haloR = r * (1.5f + if (s.live) 0.08f * sin(s.clock * 2.4f) + s.level * 0.5f else 0f)
        val haloA = if (s.live) 0.34f + s.level * 0.45f else 0.12f
        paint.style = Paint.Style.FILL
        paint.color = Color.BLACK
        paint.shader = RadialGradient(
            cx, cy, haloR,
            intArrayOf(fade(first, haloA), fade(second, haloA * 0.35f), fade(second, 0f)),
            floatArrayOf(0.35f, 0.7f, 1f), Shader.TileMode.CLAMP
        )
        canvas.drawCircle(cx, cy, haloR, paint)
        paint.shader = null
        if (!s.live) return
        paint.style = Paint.Style.STROKE
        for (i in 0 until 3) {
            val phase = (s.clock * 0.72f + i / 3f) % 1f
            paint.color = fade(if (i % 2 == 1) second else first, (1 - phase) * (0.12f + s.level * 0.6f))
            paint.strokeWidth = 3 + s.level * 5
            canvas.drawCircle(cx, cy, r * (1.08f + phase * (0.4f + s.level * 0.6f)), paint)
        }
        paint.strokeWidth = 6f
        for (i in 0 until 32) {
            val angle = Math.toRadians(-215 + 250.0 * i / 31).toFloat()
            val wave = 0.55f + 0.45f * sin(s.clock * 7.5f + i * 0.72f) * cos(s.clock * 3.1f - i * 0.31f)
            val from = r * 1.13f
            val to = from + 5 + s.level * 66 * wave
            paint.color = fade(if (s.clip > 0.15f) CLIP else blend(first, second, i / 31f), 0.35f + s.level * 0.6f)
            canvas.drawLine(cx + cos(angle) * from, cy + sin(angle) * from, cx + cos(angle) * to, cy + sin(angle) * to, paint)
        }
    }

    companion object {
        private val CLIP = Color.rgb(255, 86, 86)
        private val NIGHT = Color.rgb(9, 13, 24)

        fun load(context: Context) =
            parseArt(context.assets.open("mic-themes.json").bufferedReader().use { it.readText() })

        internal fun parseArt(json: String) = MicArt(JSONObject(json))

        private fun JSONArray.floats() = FloatArray(length()) { getDouble(it).toFloat() }
        private fun JSONArray.objects() = List(length()) { getJSONObject(it) }

        // Web colors put alpha last. Android puts it first.
        private fun parse(hex: String): Int {
            val v = hex.drop(1).toLong(16)
            return if (hex.length > 7) ((v shl 24 and 0xff000000) or (v ushr 8)).toInt() else (v or 0xff000000).toInt()
        }

        private fun blend(a: Int, b: Int, t: Float): Int {
            fun mix(x: Int, y: Int) = (x + (y - x) * t).roundToInt().coerceIn(0, 255)
            return Color.argb(
                Color.alpha(a),
                mix(Color.red(a), Color.red(b)), mix(Color.green(a), Color.green(b)), mix(Color.blue(a), Color.blue(b))
            )
        }

        private fun fade(c: Int, alpha: Float) =
            Color.argb((Color.alpha(c) * alpha.coerceIn(0f, 1f)).roundToInt(), Color.red(c), Color.green(c), Color.blue(c))

        // Muted artwork is greyed and darkened so the state reads across a dark room.
        private fun mute(c: Int): Int {
            val grey = (Color.red(c) + Color.green(c) + Color.blue(c)) / 3
            return blend(blend(c, Color.rgb(grey, grey, grey), 0.45f), NIGHT, 0.42f)
        }

        private fun noise(n: Double): Float = (sin(n * 127.1 + 11.7) * 43758.5453).let { it - floor(it) }.toFloat()

        /** Circle [x,y,r], ellipse [x,y,rx,ry], or absolute SVG path data using M L Q C Z. */
        private fun pathOf(spec: Any): Path {
            val path = Path()
            if (spec is JSONArray) {
                val v = spec.floats()
                val ry = if (v.size > 3) v[3] else v[2]
                path.addOval(v[0] - v[2], v[1] - ry, v[0] + v[2], v[1] + ry, Path.Direction.CW)
                return path
            }
            for (step in Regex("([MLQCZ])([^MLQCZ]*)").findAll(spec as String)) {
                val v = step.groupValues[2].trim().split(' ', ',').filter { it.isNotEmpty() }.map { it.toFloat() }
                when (step.groupValues[1]) {
                    "M" -> path.moveTo(v[0], v[1])
                    "L" -> v.chunked(2).forEach { (x, y) -> path.lineTo(x, y) }
                    "Q" -> v.chunked(4).forEach { path.quadTo(it[0], it[1], it[2], it[3]) }
                    "C" -> v.chunked(6).forEach { path.cubicTo(it[0], it[1], it[2], it[3], it[4], it[5]) }
                    "Z" -> path.close()
                }
            }
            return path
        }
    }
}
