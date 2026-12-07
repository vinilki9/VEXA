package ru.vexa.client

import kotlin.math.abs

/** Fraction of the actual available viewport, not the physical display. */
internal object PassengerPanelRules91 {
    const val COLLAPSED = 0.30f
    const val INITIAL = 0.50f
    const val EXPANDED = 0.86f
    private val anchors = listOf(COLLAPSED, INITIAL, EXPANDED)
    fun dragged(fraction: Float, dy: Float, height: Float): Float =
        (fraction - dy / height.coerceAtLeast(1f)).coerceIn(COLLAPSED, EXPANDED)
    fun settle(start: Float, current: Float): Float {
        val nearest = anchors.minBy { abs(it - current) }
        val delta = current - start
        // A short deliberate swipe advances one anchor even before the midpoint.
        return when {
            delta >= .045f -> maxOf(nearest, anchors.firstOrNull { it > start + .015f } ?: EXPANDED)
            delta <= -.045f -> minOf(nearest, anchors.lastOrNull { it < start - .015f } ?: COLLAPSED)
            else -> nearest
        }
    }
    fun cancel(current: Float): Float = anchors.minBy { abs(it-current) }
    fun toggle(current: Float): Float = if (current < .7f) EXPANDED else INITIAL
}
