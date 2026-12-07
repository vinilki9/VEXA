package ru.vexa.driver

import kotlin.math.abs

/** FIX85–87 display-only policy. No changes to routing or reported GPS. */
internal object CameraControl87 {
    fun resumeDelayMs(zoom: Boolean): Long = if (zoom) ru.vexa.offline.MapCamera92.ZOOM_RESUME_MS else ru.vexa.offline.MapCamera92.PAN_RESUME_MS
    fun zoomChanged(start: Double, end: Double): Boolean =
        start.isFinite() && end.isFinite() && abs(end - start) > 0.03
    fun nextZoom(visible: Double, pending: Double?, delta: Double): Double {
        val base = pending?.takeIf { it.isFinite() } ?: visible.takeIf { it.isFinite() } ?: 15.0
        return (base + delta).coerceIn(10.0, 20.0)
    }
    fun topPadding(height: Int, route: Boolean, panelOpen: Boolean): Double =
        height.coerceAtLeast(0) * (if (panelOpen) 0.40 else if (route) 0.50 else 0.62)
}
