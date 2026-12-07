package ru.vexa.offline

import kotlin.math.ln

/** Shared, UI-independent camera policy. Each speed step expands the visible width by 10%. */
object MapCamera92 {
    const val DEFAULT_ZOOM = 15.0
    const val ZOOM_RESUME_MS = 2000L
    const val PAN_RESUME_MS = 15000L
    fun standardZoom(halfSteps: Int): Double = DEFAULT_ZOOM + halfSteps.coerceIn(-10,10) * 0.5
    fun migrateHalfSteps(old: Int, driver: Boolean): Int =
        if (old == if (driver) 0 else -2) 0 else (3 + 2 * old).coerceIn(-10,10)
    fun speedZoom(base: Double, speed: Double, enabled: Boolean = true, start: Int = 60,
                  step: Int = 15, percent: Int = 10, manual: Double? = null): Double {
        val safeBase = base.takeIf { it.isFinite() } ?: DEFAULT_ZOOM
        manual?.takeIf { it.isFinite() }?.let { return it.coerceIn(2.0,22.0) }
        if (!enabled || !speed.isFinite()) return safeBase.coerceIn(2.0,22.0)
        val n = (speed.coerceIn(0.0,250.0) - start.coerceIn(30,90)).coerceAtLeast(0.0) / step.coerceIn(5,30)
        return (safeBase - n * ln(1.0 + percent.coerceIn(5,25)/100.0) / ln(2.0)).coerceIn(2.0,22.0)
    }
    fun filteredSpeed(previous: Double?, sample: Double?): Double? {
        if (sample == null || !sample.isFinite() || sample < 0.0) return previous
        if (previous == null || !previous.isFinite()) return sample
        return if (kotlin.math.abs(sample-previous) < 1.0) sample else previous + (sample-previous)*0.45
    }
}
