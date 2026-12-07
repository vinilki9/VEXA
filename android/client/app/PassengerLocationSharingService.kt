package ru.vexa.client

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.IBinder
import android.os.Looper
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.util.UUID

internal object PassengerLocationShareState {
    val point = androidx.compose.runtime.mutableStateOf<MapPoint?>(null)
}

/** Foreground GPS sharing service. It runs only after the passenger taps the consent button. */
class PassengerLocationSharingService : Service() {
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var locationManager: LocationManager? = null
    private var listener: LocationListener? = null
    private var orderId: String? = null
    private var expectedDriverId: String? = null
    private var lastSentAt = 0L
    private var lastSentLocation: Location? = null
    private var orderMonitor: Job? = null
    private var keepAliveJob: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> stopSharing()
            ACTION_START -> {
                val requestedOrder = intent.getStringExtra(EXTRA_ORDER_ID)
                val requestedDriver = intent.getStringExtra(EXTRA_DRIVER_ID)
                if (requestedOrder.isNullOrBlank() || runCatching { UUID.fromString(requestedOrder) }.isFailure ||
                    requestedDriver.isNullOrBlank() || runCatching { UUID.fromString(requestedDriver) }.isFailure) {
                    stopSharing()
                    return START_NOT_STICKY
                }
                if (orderId != requestedOrder || expectedDriverId != requestedDriver) {
                    stopLocationUpdates()
                    lastSentLocation = null
                    lastSentAt = 0L
                    PassengerLocationShareState.point.value = null
                }
                orderId = requestedOrder
                expectedDriverId = requestedDriver
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putString(KEY_ORDER_ID, requestedOrder).putString(KEY_DRIVER_ID, requestedDriver)
                    .putLong(KEY_HEARTBEAT, System.currentTimeMillis()).apply()
                startForeground(NOTIFICATION_ID, buildNotification())
                startLocationUpdates()
                startOrderMonitor(requestedOrder)
            }
        }
        return START_NOT_STICKY
    }

    private fun startLocationUpdates() {
        if (listener != null) return
        val fine = ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        val coarse = ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        if (!fine && !coarse) { stopSharing(); return }
        val manager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        locationManager = manager
        val callback = object : LocationListener {
            override fun onLocationChanged(location: Location) {
                val id = orderId ?: return
                val now = android.os.SystemClock.elapsedRealtime()
                if (!location.latitude.isFinite() || !location.longitude.isFinite() ||
                    location.latitude !in -90.0..90.0 || location.longitude !in -180.0..180.0 ||
                    !location.hasAccuracy() || !location.accuracy.isFinite() || location.accuracy > 150f) return
                val previous = lastSentLocation
                if (now - lastSentAt < 2500L) return
                if (previous != null && previous.distanceTo(location) < 5f && now - lastSentAt < 10000L) return
                lastSentAt = now
                lastSentLocation = Location(location)
                PassengerLocationShareState.point.value = MapPoint(location.latitude, location.longitude)
                transmitFix(id, location)
            }
        }
        listener = callback
        try {
            var requested = false
            for (provider in listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)) {
                if (runCatching { manager.isProviderEnabled(provider) }.getOrDefault(false)) {
                    try {
                        manager.requestLocationUpdates(provider, 3000L, 5f, callback, Looper.getMainLooper())
                        requested = true
                    } catch (_: SecurityException) { }
                }
            }
            if (!requested) stopSharing() else startKeepAlive(requestedOrderId = orderId.orEmpty())
        } catch (_: SecurityException) {
            stopSharing()
        }
    }

    private fun transmitFix(id: String, location: Location) {
        serviceScope.launch {
            try {
                ApiClient.updatePassengerLocation(id, expectedDriverId ?: return@launch, location.latitude, location.longitude,
                    if (location.hasAccuracy()) location.accuracy else null)
            } catch (cancel: CancellationException) {
                throw cancel
            } catch (error: ApiHttpException) {
                if (error.statusCode in setOf(401, 403, 404, 409)) {
                    withContext(Dispatchers.Main) { stopSharing() }
                }
            } catch (_: Exception) {
                // The next location/keepalive retries; the server expires old fixes.
            }
        }
    }

    private fun startKeepAlive(requestedOrderId: String) {
        keepAliveJob?.cancel()
        keepAliveJob = serviceScope.launch {
            while (orderId == requestedOrderId) {
                delay(10000L)
                val fix = lastSentLocation ?: continue
                val nowNanos = android.os.SystemClock.elapsedRealtimeNanos()
                val ageMs = (nowNanos - fix.elapsedRealtimeNanos) / 1_000_000L
                if (ageMs in 0..30000L) {
                    val nowMs = android.os.SystemClock.elapsedRealtime()
                    if (nowMs - lastSentAt >= 9000L) {
                        lastSentAt = nowMs
                        transmitFix(requestedOrderId, fix)
                    }
                } else {
                    PassengerLocationShareState.point.value = null
                }
            }
        }
    }

    private fun startOrderMonitor(id: String) {
        orderMonitor?.cancel()
        orderMonitor = serviceScope.launch {
            while (orderId == id) {
                try {
                    getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                        .putLong(KEY_HEARTBEAT, System.currentTimeMillis()).apply()
                    val order = org.json.JSONObject(ApiClient.getPassengerOrder(id))
                    if (order.optString("status") in setOf("completed", "cancelled", "no_driver_found") ||
                        order.optString("driver_user_id") != expectedDriverId) {
                        stopSharing()
                        break
                    }
                } catch (cancel: CancellationException) {
                    throw cancel
                } catch (error: ApiHttpException) {
                    if (error.statusCode in setOf(401, 403, 404)) {
                        withContext(Dispatchers.Main) { stopSharing() }
                        break
                    }
                } catch (_: Exception) {
                    // A transient outage must not silently revoke consent; the server TTL hides old fixes.
                }
                delay(5000L)
            }
        }
    }

    private fun stopLocationUpdates() {
        orderMonitor?.cancel()
        orderMonitor = null
        keepAliveJob?.cancel()
        keepAliveJob = null
        listener?.let { callback -> runCatching { locationManager?.removeUpdates(callback) } }
        listener = null
        locationManager = null
    }

    private fun stopSharing() {
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        val id = orderId ?: prefs.getString(KEY_ORDER_ID, null)
        stopLocationUpdates()
        orderId = null
        expectedDriverId = null
        lastSentLocation = null
        lastSentAt = 0L
        PassengerLocationShareState.point.value = null
        prefs.edit().remove(KEY_ORDER_ID).remove(KEY_DRIVER_ID).apply()
        if (!id.isNullOrBlank()) serviceScope.launch {
            runCatching { ApiClient.stopPassengerLocationSharing(id) }
            withContext(Dispatchers.Main) { stopForeground(STOP_FOREGROUND_REMOVE); stopSelf() }
        } else {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        }
    }

    private fun buildNotification(): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Местоположение VEXA", NotificationManager.IMPORTANCE_LOW))
        }
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) Notification.Builder(this, CHANNEL_ID) else Notification.Builder(this)
        return builder.setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("VEXA · местоположение включено")
            .setContentText("Водитель видит ваше местоположение во время активного заказа")
            .setOngoing(true)
            .build()
    }

    override fun onDestroy() {
        stopLocationUpdates()
        PassengerLocationShareState.point.value = null
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .remove(KEY_ORDER_ID).remove(KEY_DRIVER_ID).remove(KEY_HEARTBEAT).apply()
        serviceScope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_START = "ru.vexa.client.location.START"
        const val ACTION_STOP = "ru.vexa.client.location.STOP"
        const val EXTRA_ORDER_ID = "order_id"
        const val EXTRA_DRIVER_ID = "driver_id"
        private const val CHANNEL_ID = "vexa_passenger_location"
        private const val NOTIFICATION_ID = 8401
        private const val PREFS = "vexa_passenger_location"
        private const val KEY_ORDER_ID = "active_order_id"
        private const val KEY_DRIVER_ID = "expected_driver_id"
        private const val KEY_HEARTBEAT = "service_heartbeat_ms"

        private fun freshPrefs(context: Context): android.content.SharedPreferences? {
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val heartbeat = prefs.getLong(KEY_HEARTBEAT, 0L)
            val age = System.currentTimeMillis() - heartbeat
            return prefs.takeIf { heartbeat > 0L && age in 0..20000L }
        }

        fun isSharing(context: Context, orderId: String, driverId: String): Boolean {
            val prefs = freshPrefs(context) ?: return false
            return prefs.getString(KEY_ORDER_ID, null) == orderId && prefs.getString(KEY_DRIVER_ID, null) == driverId
        }

        fun activeOrderId(context: Context): String? = freshPrefs(context)?.getString(KEY_ORDER_ID, null)

        fun activeDriverId(context: Context): String? = freshPrefs(context)?.getString(KEY_DRIVER_ID, null)

        fun start(context: Context, orderId: String, driverId: String) {
            val intent = Intent(context, PassengerLocationSharingService::class.java)
                .setAction(ACTION_START).putExtra(EXTRA_ORDER_ID, orderId).putExtra(EXTRA_DRIVER_ID, driverId)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent) else context.startService(intent)
        }

        fun stop(context: Context) {
            context.startService(Intent(context, PassengerLocationSharingService::class.java).setAction(ACTION_STOP))
        }
    }
}
