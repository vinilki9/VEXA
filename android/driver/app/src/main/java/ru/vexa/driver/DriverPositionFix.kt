package ru.vexa.driver

import android.location.Location
import android.location.LocationManager
import android.os.SystemClock

internal object DriverPositionFix {
    fun age(fix: Location): Long = (SystemClock.elapsedRealtimeNanos() - fix.elapsedRealtimeNanos) / 1_000_000L
    fun valid(fix: Location, maxAge: Long = DriverGpsQuality.LIVE_MS): Boolean =
        fix.elapsedRealtimeNanos > 0L && fix.elapsedRealtimeNanos <= SystemClock.elapsedRealtimeNanos() &&
            fix.hasAccuracy() && DriverGpsQuality.valid(fix.latitude, fix.longitude, fix.accuracy, age(fix), maxAge)

    fun accept(fix: Location, previous: Location?): Boolean {
        if (!valid(fix)) return false
        val old = previous ?: return true
        val oldAge = age(old)
        if (!DriverGpsQuality.prefer(fix.elapsedRealtimeNanos, fix.accuracy, old.elapsedRealtimeNanos, old.accuracy, oldAge)) return false
        if (!DriverGpsQuality.preferSource(fix.provider == LocationManager.GPS_PROVIDER, fix.accuracy,
                old.provider == LocationManager.GPS_PROVIDER, old.accuracy, oldAge)) return false
        return DriverGpsQuality.plausible(old.latitude, old.longitude, old.accuracy, old.elapsedRealtimeNanos,
            fix.latitude, fix.longitude, fix.accuracy, fix.elapsedRealtimeNanos, oldAge)
    }
}
