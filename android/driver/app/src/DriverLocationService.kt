
package ru.vexa.driver

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class DriverLocationService : Service() {

    companion object {
        private const val TAG = "VEXA_GPS"
        private const val ACTION_START = "ru.vexa.driver.GPS_START"
        private const val ACTION_STOP = "ru.vexa.driver.GPS_STOP"

        private const val CHANNEL_ID = "vexa_driver_location"
        private const val NOTIFICATION_ID = 2401

        private const val IDLE_INTERVAL_MS = 30_000L
        private const val TRIP_INTERVAL_MS = 5_000L
        private const val ORDER_REFRESH_INTERVAL_MS = 10_000L
        private const val OFFER_REFRESH_INTERVAL_MS = 2_000L
        private const val PROFILE_RETRY_INTERVAL_MS = 15_000L

        const val STATUS_PREFS = "vexa_driver_health"
        const val KEY_GPS_OK = "gps_ok"
        const val KEY_SERVER_OK = "server_ok"
        const val KEY_AUTH_OK = "auth_ok"
        const val KEY_ALERT = "alert"
        const val KEY_ALERT_ID = "alert_id"

        fun start(context: Context) {
            val intent = Intent(context, DriverLocationService::class.java)
                .setAction(ACTION_START)

            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    context.startForegroundService(intent)
                } else {
                    context.startService(intent)
                }
            } catch (e: Exception) {
                Log.e(TAG, "Не удалось запустить GPS-сервис", e)
            }
        }

        fun stop(context: Context) {
            val intent = Intent(context, DriverLocationService::class.java)
                .setAction(ACTION_STOP)

            try {
                context.startService(intent)
            } catch (e: Exception) {
                Log.e(TAG, "Не удалось остановить GPS-сервис", e)
            }
        }
    }

    private val handler = Handler(Looper.getMainLooper())
    private val orderOverlay by lazy { DriverOrderOverlay(this) { id, expires, accept, completed ->
        val token = DriverApiClient.getAccessToken()
        try {
            offersExecutor.execute {
                val result = runCatching {
                    check(serviceStarted && driverOnlineConfirmed && !token.isNullOrBlank() &&
                        token == DriverApiClient.getAccessToken() && System.currentTimeMillis() < expires) {
                        "Предложение больше недоступно"
                    }
                    if (accept) DriverApiClient.acceptOrderOffer(id) else DriverApiClient.rejectOrderOffer(id)
                }
                handler.post {
                    if (serviceStarted && driverOnlineConfirmed && token == DriverApiClient.getAccessToken()) {
                        completed(result)
                        if (result.isSuccess) refreshActiveOrders()
                    }
                }
            }
        } catch (e: Exception) { completed(Result.failure(e)) }
    } }

    private val networkExecutor = Executors.newSingleThreadExecutor()
    private val offersExecutor = Executors.newSingleThreadExecutor()

    private val offerRefreshInProgress = AtomicBoolean(false)
    private val profileCheckInProgress = AtomicBoolean(false)

    private lateinit var locationManager: LocationManager

    private var locationListener: LocationListener? = null
    private var currentIntervalMs = 0L
    private var subscribedProviders = emptySet<String>()
    private var latestFix: Location? = null
    private var lastSentFixTime = 0L
    private var lastSendAttempt = -30_000L
    private val locationSendInProgress = AtomicBoolean(false)
    private val gpsWatchdog = object : Runnable {
        override fun run() {
            if (!serviceStarted || !driverOnlineConfirmed) return
            updateLocationInterval(if (hasActiveTrip) TRIP_INTERVAL_MS else IDLE_INTERVAL_MS)
            if (!serviceStarted || !driverOnlineConfirmed) return
            val fix = latestFix?.takeIf { DriverPositionFix.valid(it) }
            setGpsState(fix != null && subscribedProviders.isNotEmpty())
            if (fix != null) maybeSendLatest()
            handler.postDelayed(this, 5_000L)
        }
    }
    private var hasActiveTrip = false
    @Volatile private var serviceStarted = false
    @Volatile private var driverOnlineConfirmed = false
    private var lastGpsWarningState: Boolean? = null
    private var lastServerWarningState: Boolean? = null

    private val profileCheckRunnable = object : Runnable {
        override fun run() {
            checkDriverSession()
        }
    }

    private val orderRefreshRunnable = object : Runnable {
        override fun run() {
            if (!serviceStarted || !driverOnlineConfirmed) return

            refreshActiveOrders()

            handler.postDelayed(
                this,
                ORDER_REFRESH_INTERVAL_MS
            )
        }
    }

    private val offerRefreshRunnable = object : Runnable {
        override fun run() {
            if (!serviceStarted || !driverOnlineConfirmed) return

            if (offerRefreshInProgress.compareAndSet(false, true)) {
                try {
                    offersExecutor.execute {
                        val stamp = DriverApiClient.offerPollStamp()
                        try {
                            if (stamp == null) return@execute
                            val response = DriverApiClient.refreshOrderOffers(stamp)
                            handler.post {
                                if (serviceStarted && driverOnlineConfirmed && DriverApiClient.isOfferPollCurrent(stamp)) {
                                    DriverOfferAlerts.onPoll(this@DriverLocationService, response, stamp) {
                                        serviceStarted && driverOnlineConfirmed
                                    }
                                    orderOverlay.update(response)
                                    setServerState(true)
                                }
                            }
                        } catch (e: Exception) {
                            handler.post {
                                if (stamp != null && serviceStarted && driverOnlineConfirmed && DriverApiClient.isOfferPollCurrent(stamp)) {
                                    orderOverlay.clear()
                                    DriverOfferAlerts.clearNotification(this@DriverLocationService)
                                    setServerState(false)
                                }
                            }
                            Log.w(TAG, "Не удалось обновить предложения заказов")
                        } finally {
                            offerRefreshInProgress.set(false)
                        }
                    }
                } catch (e: Exception) {
                    offerRefreshInProgress.set(false)
                    setServerState(false)

                    Log.e(
                        TAG,
                        "Не удалось запустить обновление предложений",
                        e
                    )
                }
            }

            handler.postDelayed(
                this,
                OFFER_REFRESH_INTERVAL_MS
            )
        }
    }

    private fun updateHealth(
        gpsOk: Boolean? = null,
        serverOk: Boolean? = null,
        authOk: Boolean? = null,
        alert: String? = null
    ) {
        val prefs = getSharedPreferences(STATUS_PREFS, Context.MODE_PRIVATE)
        val editor = prefs.edit()

        if (gpsOk != null) editor.putBoolean(KEY_GPS_OK, gpsOk)
        if (serverOk != null) editor.putBoolean(KEY_SERVER_OK, serverOk)
        if (authOk != null) editor.putBoolean(KEY_AUTH_OK, authOk)

        if (alert != null) {
            editor.putString(KEY_ALERT, alert)
            editor.putLong(KEY_ALERT_ID, System.currentTimeMillis())
        }

        editor.apply()
    }

    private fun setServerState(ok: Boolean) {
        updateHealth(serverOk = ok)

        if (lastServerWarningState == null || lastServerWarningState == ok) {
            lastServerWarningState = ok
            return
        }

        lastServerWarningState = ok
        updateHealth(
            alert = if (ok) "Связь с сервером восстановлена" else "Нет связи с сервером"
        )
    }

    private fun setGpsState(ok: Boolean) {
        if (lastGpsWarningState == ok) return
        updateHealth(gpsOk = ok)

        if (lastGpsWarningState == null) {
            lastGpsWarningState = ok
            return
        }

        lastGpsWarningState = ok
        updateHealth(
            alert = if (ok) "GPS восстановлен" else "GPS недоступен"
        )
    }

    override fun onCreate() {
        super.onCreate()

        locationManager = getSystemService(
            Context.LOCATION_SERVICE
        ) as LocationManager

        createNotificationChannel()
    }

    override fun onStartCommand(
        intent: Intent?,
        flags: Int,
        startId: Int
    ): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopGpsService()
                return START_NOT_STICKY
            }

            ACTION_START, null -> {
                if (!hasLocationPermission()) {
                    Log.w(TAG, "Нет разрешения на местоположение")
                    updateHealth(gpsOk = false, authOk = false)
                    stopSelf()
                    return START_NOT_STICKY
                }

                if (!serviceStarted) {
                    startForegroundNotification()
                    serviceStarted = true
                    driverOnlineConfirmed = false
                    updateHealth(
                        gpsOk = false,
                        serverOk = false,
                        authOk = !DriverApiClient.getAccessToken().isNullOrBlank()
                    )

                    Log.i(
                        TAG,
                        "Сервис запущен. Ожидается проверка авторизации и режима «На линии»"
                    )

                    scheduleProfileCheck(0L)
                } else if (!driverOnlineConfirmed) {
                    // Повторный запуск не должен создавать
                    // дополнительные циклы проверки и опроса.
                    scheduleProfileCheck(0L)
                }
            }
        }

        return START_STICKY
    }

    /**
     * Проверить авторизацию и актуальный статус водителя.
     *
     * GPS и опрос заказов запускаются только после подтверждения
     * действующей сессии и is_online=true.
     */
    private fun checkDriverSession() {
        if (!serviceStarted || driverOnlineConfirmed) return

        if (DriverApiClient.getAccessToken().isNullOrBlank()) {
            updateHealth(
                gpsOk = false,
                authOk = false,
                alert = "Требуется вход в профиль"
            )
            Log.w(TAG, "Нет токена авторизации. GPS-сервис остановлен")
            stopGpsService()
            return
        }

        if (!profileCheckInProgress.compareAndSet(false, true)) {
            return
        }

        try {
            networkExecutor.execute {
                try {
                    val profile = DriverApiClient.getProfile()
                    val isOnline = profile.optBoolean(
                        "is_online",
                        false
                    )
                    setServerState(true)
                    updateHealth(authOk = true)

                    handler.post {
                        profileCheckInProgress.set(false)

                        if (!serviceStarted) return@post

                        if (!isOnline) {
                            updateHealth(gpsOk = false)
                            Log.i(
                                TAG,
                                "Профиль подтверждён, но водитель не на линии"
                            )
                            stopGpsService()
                            return@post
                        }

                        startOnlineLoops()
                    }
                } catch (e: Exception) {
                    handler.post {
                        profileCheckInProgress.set(false)

                        if (!serviceStarted) return@post

                        if (
                            e is DriverApiHttpException &&
                            (e.statusCode == 401 || e.statusCode == 403)
                        ) {
                            updateHealth(
                                gpsOk = false,
                                serverOk = true,
                                authOk = false,
                                alert = "Требуется повторный вход"
                            )
                            Log.w(
                                TAG,
                                "Сервер отклонил авторизацию. GPS-сервис остановлен",
                                e
                            )
                            stopGpsService()
                            return@post
                        }

                        setServerState(false)
                        Log.w(
                            TAG,
                            "Не удалось проверить профиль. " +
                                "Повторная проверка через 15 секунд",
                            e
                        )

                        scheduleProfileCheck(
                            PROFILE_RETRY_INTERVAL_MS
                        )
                    }
                }
            }
        } catch (e: Exception) {
            profileCheckInProgress.set(false)
            setServerState(false)

            Log.e(
                TAG,
                "Не удалось запустить проверку профиля",
                e
            )

            scheduleProfileCheck(
                PROFILE_RETRY_INTERVAL_MS
            )
        }
    }

    private fun scheduleProfileCheck(delayMs: Long) {
        if (!serviceStarted || driverOnlineConfirmed) return

        handler.removeCallbacks(profileCheckRunnable)
        handler.postDelayed(
            profileCheckRunnable,
            delayMs
        )
    }

    /**
     * Запустить фоновые циклы только после подтверждения,
     * что водитель авторизован и находится на линии.
     */
    private fun startOnlineLoops() {
        if (!serviceStarted || driverOnlineConfirmed) return

        driverOnlineConfirmed = true
        lastGpsWarningState = null
        setGpsState(false)
        updateHealth(authOk = true)

        Log.i(
            TAG,
            "Авторизация подтверждена. Водитель на линии. Запускаются GPS и опрос заказов"
        )

        updateNotification(
            "Вы на линии. Координаты отправляются каждые 30 секунд"
        )

        // Начальный GPS-интервал для свободного водителя.
        updateLocationInterval(IDLE_INTERVAL_MS)
        handler.removeCallbacks(gpsWatchdog)
        handler.postDelayed(gpsWatchdog, 5_000L)

        // Проверяем наличие активной поездки.
        refreshActiveOrders()

        // Запускаем периодическую проверку активных заказов.
        handler.removeCallbacks(orderRefreshRunnable)
        handler.post(orderRefreshRunnable)

        // Запускаем опрос предложений заказов.
        handler.removeCallbacks(offerRefreshRunnable)
        handler.post(offerRefreshRunnable)
    }

    private fun startForegroundNotification() {
        val openAppIntent = Intent(
            this,
            MainActivity::class.java
        )

        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            openAppIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or
                PendingIntent.FLAG_IMMUTABLE
        )

        val notification = buildNotification(
            "Проверка режима водителя"
        )

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
            )
        } else {
            startForeground(
                NOTIFICATION_ID,
                notification
            )
        }
    }

    private fun buildNotification(message: String): Notification {
        val openAppIntent = Intent(
            this,
            MainActivity::class.java
        )

        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            openAppIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or
                PendingIntent.FLAG_IMMUTABLE
        )

        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setContentTitle("VEXA Driver")
                .setContentText(message)
                .setContentIntent(pendingIntent)
                .setOngoing(true)
                .setCategory(Notification.CATEGORY_SERVICE)
                .build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setContentTitle("VEXA Driver")
                .setContentText(message)
                .setContentIntent(pendingIntent)
                .setOngoing(true)
                .build()
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return

        val channel = NotificationChannel(
            CHANNEL_ID,
            "Местоположение водителя",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description =
                "Фоновая передача координат водителя диспетчеру VEXA"
            setShowBadge(false)
        }

        val manager = getSystemService(
            NotificationManager::class.java
        )

        manager.createNotificationChannel(channel)
    }

    private fun refreshActiveOrders() {
        if (!serviceStarted || !driverOnlineConfirmed) return

        networkExecutor.execute {
            try {
                val response = DriverApiClient.getActiveOrders()
                val orders = response.optJSONArray("orders")

                val active = orders != null && orders.length() > 0

                handler.post {
                    if (!serviceStarted || !driverOnlineConfirmed) {
                        return@post
                    }

                    val tripStateChanged = hasActiveTrip != active
                    hasActiveTrip = active

                    val interval = if (active) {
                        TRIP_INTERVAL_MS
                    } else {
                        IDLE_INTERVAL_MS
                    }

                    // Повторная проверка интервала позволяет
                    // восстановить GPS, если провайдер был недоступен.
                    updateLocationInterval(interval)

                    if (tripStateChanged) {
                        val message = if (active) {
                            "Заказ выполняется. Координаты отправляются каждые 5 секунд"
                        } else {
                            "Вы на линии. Координаты отправляются каждые 30 секунд"
                        }

                        updateNotification(message)
                    }
                }
            } catch (e: Exception) {
                setServerState(false)
                Log.e(TAG, "Не удалось проверить активные заказы", e)
            }
        }
    }

    private fun updateNotification(message: String) {
        val manager = getSystemService(
            NotificationManager::class.java
        )

        manager.notify(
            NOTIFICATION_ID,
            buildNotification(message)
        )
    }

    private fun updateLocationInterval(intervalMs: Long) {
        if (!serviceStarted || !driverOnlineConfirmed) return
        if (!hasLocationPermission()) { stopGpsService(); return }
        val fine = checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        val providers = listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
            .filter { (it != LocationManager.GPS_PROVIDER || fine) &&
                runCatching { locationManager.isProviderEnabled(it) }.getOrDefault(false) }.toSet()
        // Only upload cadence changes with a trip; do not restart the GNSS receiver.
        currentIntervalMs = intervalMs
        if (latestFix?.provider !in providers) latestFix = null
        if (locationListener != null && providers == subscribedProviders) return
        removeLocationUpdates(clearFix = false)
        currentIntervalMs = intervalMs
        if (providers.isEmpty()) { latestFix = null; setGpsState(false); return }
        val listener = object : LocationListener {
            override fun onLocationChanged(location: Location) {
                if (locationListener !== this || !serviceStarted || !driverOnlineConfirmed) return
                if (!DriverPositionFix.accept(location, latestFix)) return
                latestFix = Location(location)
                setGpsState(true)
                maybeSendLatest()
            }
            @Deprecated("Deprecated by Android")
            override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit
            override fun onProviderEnabled(provider: String) = Unit // watchdog reconciles providers
            override fun onProviderDisabled(provider: String) {
                if (latestFix?.provider == provider) latestFix = null
                setGpsState(latestFix?.let { DriverPositionFix.valid(it) } == true)
            }
        }
        locationListener = listener
        for (provider in providers) {
            try {
                locationManager.requestLocationUpdates(provider,
                    if (provider == LocationManager.GPS_PROVIDER) 1000L else 2000L,
                    0f, listener, Looper.getMainLooper())
                subscribedProviders = subscribedProviders + provider
            } catch (e: Exception) { Log.w(TAG, "Не удалось включить источник $provider", e) }
        }
        if (subscribedProviders.isEmpty()) { locationListener = null; setGpsState(false) }
        // No cached position is uploaded as a new live fix.
    }

    private fun hasLocationPermission(): Boolean {
        val fineGranted = checkSelfPermission(
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED

        val coarseGranted = checkSelfPermission(
            Manifest.permission.ACCESS_COARSE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED

        return fineGranted || coarseGranted
    }

    private fun maybeSendLatest() {
        if (!serviceStarted || !driverOnlineConfirmed || currentIntervalMs <= 0L) return
        val fix = latestFix?.takeIf { DriverPositionFix.valid(it) } ?: return
        val now = SystemClock.elapsedRealtime()
        if (fix.elapsedRealtimeNanos <= lastSentFixTime || now - lastSendAttempt < currentIntervalMs) return
        val token = DriverApiClient.getAccessToken()?.takeIf { it.isNotBlank() } ?: return
        if (!locationSendInProgress.compareAndSet(false, true)) return
        lastSendAttempt = now
        val snapshot = Location(fix)
        try {
            networkExecutor.execute {
                try {
                    // Network queue may have been blocked by another request; never send stale data.
                    if (!serviceStarted || !driverOnlineConfirmed || token != DriverApiClient.getAccessToken() ||
                        !DriverPositionFix.valid(snapshot)) return@execute
                    DriverApiClient.sendLocation(latitude = snapshot.latitude, longitude = snapshot.longitude,
                        accuracyMeters = snapshot.accuracy.toDouble())
                    handler.post {
                        if (serviceStarted && driverOnlineConfirmed && token == DriverApiClient.getAccessToken()) {
                            lastSentFixTime = maxOf(lastSentFixTime, snapshot.elapsedRealtimeNanos)
                            setServerState(true)
                        }
                    }
                } catch (e: Exception) {
                    handler.post {
                        if (serviceStarted && driverOnlineConfirmed && token == DriverApiClient.getAccessToken()) setServerState(false)
                    }
                    Log.e(TAG, "Ошибка передачи координат", e)
                } finally { locationSendInProgress.set(false) }
            }
        } catch (e: Exception) { locationSendInProgress.set(false); Log.w(TAG, "GPS upload unavailable", e) }
    }

    private fun removeLocationUpdates(clearFix: Boolean = true) {
        locationListener?.let { listener ->
            runCatching { locationManager.removeUpdates(listener) }
        }
        locationListener = null
        subscribedProviders = emptySet()
        currentIntervalMs = 0L
        if (clearFix) {
            latestFix = null
            lastSentFixTime = 0L
            lastSendAttempt = -30_000L
        }
    }

    private fun stopGpsService() {
        orderOverlay.clear()
        DriverOfferAlerts.clearNotification(this)
        serviceStarted = false
        driverOnlineConfirmed = false
        updateHealth(gpsOk = false)

        handler.removeCallbacks(profileCheckRunnable)
        handler.removeCallbacks(orderRefreshRunnable)
        handler.removeCallbacks(offerRefreshRunnable)
        handler.removeCallbacks(gpsWatchdog)

        removeLocationUpdates()

        // Очищаем предложения при уходе водителя с линии
        // или при отсутствии действующей авторизации.
        DriverApiClient.clearCachedOrderOffers()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } else {
            @Suppress("DEPRECATION")
            stopForeground(true)
        }

        stopSelf()
    }

    override fun onDestroy() {
        orderOverlay.clear()
        DriverOfferAlerts.clearNotification(this)
        serviceStarted = false
        driverOnlineConfirmed = false

        handler.removeCallbacksAndMessages(null)
        removeLocationUpdates()

        networkExecutor.shutdownNow()
        offersExecutor.shutdownNow()

        // Не оставляем старые предложения после остановки сервиса.
        DriverApiClient.clearCachedOrderOffers()

        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? {
        return null
    }
}
