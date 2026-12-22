package dev.roommic

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.os.SystemClock
import android.view.View
import kotlin.math.*

/** Tappable themed microphone that moves on its own, reacts to the voice and sleeps while muted. */
class KaraokeMicView(context: Context, private val art: MicArt) : View(context) {
    private val state = MicArt.State()
    private var targetLevel = 0f
    private var lastFrameMs = SystemClock.uptimeMillis()

    var themeIndex: Int = 0
        set(value) {
            field = value.coerceIn(0, art.themes.lastIndex)
            invalidate()
        }

    init {
        isClickable = true
        isFocusable = true
        contentDescription = "Karaoke microphone toggle"
    }

    fun updateAudio(isLive: Boolean, normalizedLevel: Float, isClipping: Boolean) {
        state.live = isLive
        targetLevel = if (isLive) normalizedLevel.coerceIn(0f, 1f) else 0f
        if (isLive && isClipping) state.clip = 1f
    }

    fun setStagePreview(isLive: Boolean) {
        state.live = isLive
        targetLevel = if (isLive) 0.3f else 0f
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val now = SystemClock.uptimeMillis()
        val dt = (now - lastFrameMs).coerceIn(1L, 64L) / 1000f
        lastFrameMs = now

        val attack = if (targetLevel > state.level) 18f else 7f
        state.level += (targetLevel - state.level) * (1f - exp(-attack * dt))
        if (state.level < 0.002f) state.level = 0f
        state.clip = max(0f, state.clip - dt * 2.8f)

        val pace = if (state.live) 1f else 0.45f
        state.clock += dt * pace
        state.flow += dt * pace * (1f + state.level * 2.5f)
        art.draw(canvas, themeIndex, state, width.toFloat(), height.toFloat())
        // Honors the phone's "remove animations" setting; audio updates still redraw it.
        if (ValueAnimator.areAnimatorsEnabled()) postInvalidateOnAnimation() else postInvalidateDelayed(100)
    }
}
