package ru.vexa.driver

import kotlin.math.*

/** Shared, monotonic-time position policy. Accuracy is the Android estimate, not a guarantee. */
internal object DriverGpsQuality {
    const val LIVE_MS = 15_000L
    const val ROUTE_ACCURACY_M = 75f
    fun valid(lat: Double, lon: Double, accuracy: Float, ageMs: Long, maxAgeMs: Long): Boolean =
        lat.isFinite() && lon.isFinite() && lat in -90.0..90.0 && lon in -180.0..180.0 &&
            accuracy.isFinite() && accuracy > 0f && accuracy <= 500f && ageMs in 0..maxAgeMs

    fun prefer(newTime: Long, newAccuracy: Float, oldTime: Long, oldAccuracy: Float, oldAgeMs: Long): Boolean {
        if (newTime <= oldTime) return false
        if (oldAgeMs > LIVE_MS) return true
        if (oldAgeMs <= 8_000L && newAccuracy > maxOf(oldAccuracy * 1.5f, oldAccuracy + 10f)) return false
        return true
    }

    /** Prefer reliable GNSS, but do not block a better network fix for 15 seconds. */
    fun preferSource(newSatellite: Boolean, newAccuracy: Float, oldSatellite: Boolean,
                     oldAccuracy: Float, oldAgeMs: Long): Boolean =
        oldAgeMs > 8_000L || !oldSatellite || newSatellite || oldAccuracy > 35f && newAccuracy < oldAccuracy * 0.65f

    /** Reject impossible jumps from a recent fix, allowing uncertainty in both fixes.
     * After a real outage a new location may be accepted without extrapolation. */
    fun plausible(oldLat: Double, oldLon: Double, oldAccuracy: Float, oldTime: Long,
                  lat: Double, lon: Double, accuracy: Float, time: Long, oldAgeMs: Long): Boolean {
        if (time <= oldTime) return false
        if (oldAgeMs > LIVE_MS) return true
        val seconds = (time - oldTime) / 1_000_000_000.0
        val a = sin(Math.toRadians(lat - oldLat) / 2).pow(2) +
            cos(Math.toRadians(oldLat)) * cos(Math.toRadians(lat)) * sin(Math.toRadians(lon - oldLon) / 2).pow(2)
        val distance = 12_742_000.0 * asin(sqrt(a.coerceIn(0.0, 1.0)))
        return distance <= 65.0 * seconds + 2.0 * (oldAccuracy + accuracy)
    }
}
