package ru.vexa.client

import android.annotation.SuppressLint
import android.content.Context
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import android.os.SystemClock
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

internal fun usablePassengerLocation(location: Location): Boolean {
    val age = (SystemClock.elapsedRealtimeNanos() - location.elapsedRealtimeNanos) / 1_000_000_000.0
    return age in 0.0..120.0 && location.latitude in -90.0..90.0 &&
        location.longitude in -180.0..180.0 && location.hasAccuracy() &&
        location.accuracy.isFinite() && location.accuracy in 0f..200f
}

/** Foreground one-shot fix. The listener is removed on success, timeout and cancellation. */
@SuppressLint("MissingPermission")
internal suspend fun freshPassengerLocation(context: Context): Location? = withTimeoutOrNull(12_000) {
    suspendCancellableCoroutine { continuation ->
        val manager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        var registered = false
        val listener = object : LocationListener {
            override fun onLocationChanged(location: Location) {
                if (usablePassengerLocation(location) && continuation.isActive) {
                    manager.removeUpdates(this)
                    continuation.resume(location)
                }
            }
            override fun onProviderDisabled(provider: String) {}
            override fun onProviderEnabled(provider: String) {}
            override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}
        }
        continuation.invokeOnCancellation { manager.removeUpdates(listener) }
        try {
            for (provider in manager.getProviders(true)) {
                if (provider != LocationManager.GPS_PROVIDER && provider != LocationManager.NETWORK_PROVIDER) continue
                try {
                    manager.requestLocationUpdates(provider, 1000L, 0f, listener, Looper.getMainLooper())
                    registered = true
                } catch (_: SecurityException) {
                    // Another provider may remain available with approximate-location permission.
                } catch (_: IllegalArgumentException) {
                    // Provider may have been disabled while the request was starting.
                }
            }
            if (!registered && continuation.isActive) {
                manager.removeUpdates(listener)
                continuation.resume(null)
            }
        } catch (_: SecurityException) {
            manager.removeUpdates(listener)
            if (continuation.isActive) continuation.resume(null)
        }
    }
}
