package ru.vexa.driver

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.MediaPlayer
import android.media.AudioAttributes
import java.time.OffsetDateTime
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import org.json.JSONObject

/** Оповещение о НОВОМ предложении. Вызывается фоновым DriverLocationService. */
internal object DriverOfferAlerts {
    private const val CHANNEL = "vexa_driver_new_offer_v1"
    private const val NOTIFICATION_ID = 2402

    private val main = Handler(Looper.getMainLooper())
    private var player: MediaPlayer? = null
    private var previewPlayer: MediaPlayer? = null
    private var activeId: String? = null
    private var alertSession: String? = null
    private val seen = DriverOfferSeen95()
    private var deadline = 0L
    @Volatile private var playing = false
    fun isPlaying() = playing
    private var lastPlay = 0L
    private var ticker: Runnable? = null

    fun onPoll(context: Context, response: JSONObject, stamp: DriverApiClient.OfferPollStamp, isRunning: () -> Boolean) {
        val app = context.applicationContext
        main.post {
            if (!isRunning() || !DriverApiClient.isOfferPollCurrent(stamp)) return@post
            if (alertSession != stamp.token) {
                clearNow(app)
                seen.clear()
                alertSession = stamp.token
            }
            val offers = response.optJSONArray("offers")
            val now = System.currentTimeMillis()
            val offer = (0 until (offers?.length() ?: 0)).mapNotNull { offers?.optJSONObject(it) }.firstOrNull { it.optString("offer_id").isNotBlank() && expiry(it) > now }
            if (offer == null) { clearNow(app); return@post }
            val id = offer.optString("offer_id")
            if (id != activeId) {
                clearNow(app); activeId = id; deadline = expiry(offer); lastPlay = 0L
                val firstAlert = seen.mark(id, deadline, now)
                if (firstAlert && DriverPreferences.load(app).alertsEnabled) showNotification(app)
                if (!firstAlert) lastPlay = android.os.SystemClock.elapsedRealtime()
                val job = object : Runnable {
                    override fun run() {
                        if (activeId != id) return
                        if (!isRunning() || !DriverApiClient.isOfferPollCurrent(stamp)) { clearNow(app); return }
                        val cached = runCatching { DriverApiClient.getOrderOffers().optJSONArray("offers") }.getOrNull()
                        val stillPending = (0 until (cached?.length() ?: 0)).any { cached?.optJSONObject(it)?.optString("offer_id") == id }
                        if (!stillPending || System.currentTimeMillis() >= deadline) { clearNow(app); return }
                        val options = DriverPreferences.load(app)
                        if (!options.alertsEnabled) stopOrder()
                        else if (lastPlay == 0L || (DriverCustomSound.repeat(app) && android.os.SystemClock.elapsedRealtime() - lastPlay >= 4000)) {
                            playAlert(app, options); lastPlay = android.os.SystemClock.elapsedRealtime()
                        }
                        main.postDelayed(this, 250L)
                    }
                }
                ticker = job; job.run()
            } else {
                deadline = expiry(offer)
                seen.mark(id, deadline, now)
            }
        }
    }
    private fun expiry(offer: JSONObject): Long = runCatching { OffsetDateTime.parse(offer.optString("expires_at")).toInstant().toEpochMilli() }.getOrDefault(0L)
    fun preview(context: Context, settings: DriverPreferences.State) { main.post { if (!playing) { release(previewPlayer); previewPlayer = createPlayer(context.applicationContext, settings, true) } } }
    fun stopPreview() { main.post { release(previewPlayer); previewPlayer = null } }
    private fun release(p: MediaPlayer?) { runCatching { p?.release() } }
    private fun stopOrder() { release(player); player = null; playing = false }
    fun clearNotification(context: Context) { main.post { clearNow(context.applicationContext) } }
    private fun clearNow(context: Context) {
        ticker?.let { main.removeCallbacks(it) }; ticker = null; activeId = null; stopOrder()
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(NOTIFICATION_ID)
    }

    private fun createPlayer(context: Context, settings: DriverPreferences.State, preview: Boolean): MediaPlayer? {
        if (!settings.alertsEnabled || settings.volume == 0) return null
        fun prepare(custom: Boolean, resource: Int): MediaPlayer? {
            val p = MediaPlayer()
            return try {
                p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                if (custom) p.setDataSource(DriverCustomSound.file(context).absolutePath)
                else context.resources.openRawResourceFd(resource).use { fd -> p.setDataSource(fd.fileDescriptor, fd.startOffset, fd.length) }
                p.prepare(); val volume = settings.volume / 100f; p.setVolume(volume, volume)
                p.setOnCompletionListener { if (preview) { if (previewPlayer === it) previewPlayer = null } else if (player === it) { player = null; playing = false }; release(it) }
                p.start(); p
            } catch (_: Exception) { release(p); null }
        }
        val res = when(settings.soundProfile) { "original" -> R.raw.vexa_order_original; "sprint" -> R.raw.vexa_order_sprint; else -> R.raw.vexa_order_pulse }
        return (if (settings.soundProfile == "custom") prepare(true, res) else null) ?: prepare(false, res)
    }

    private fun showNotification(context: Context) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return

        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            // Канал намеренно без встроенного сигнала: звук и вибрация управляются настройками VEXA.
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, "Новые заказы VEXA", NotificationManager.IMPORTANCE_HIGH)
                    .apply {
                        description = "Предложения новых заказов водителю"
                        setSound(null, null)
                        enableVibration(false)
                    }
            )
        }
        val openApp = PendingIntent.getActivity(
            context, 1, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification = Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("VEXA Driver · новый заказ")
            .setContentText("Откройте приложение, чтобы принять предложение")
            .setContentIntent(openApp)
            .setAutoCancel(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setCategory(Notification.CATEGORY_MESSAGE)
            .build()
        try {
            manager.notify(NOTIFICATION_ID, notification)
        } catch (_: SecurityException) {
            // Разрешение на системные уведомления может быть отозвано в любой момент.
        }
    }

    private fun playAlert(context: Context, settings: DriverPreferences.State) {
        if (!settings.alertsEnabled) return
        release(previewPlayer); previewPlayer = null
        stopOrder(); player = createPlayer(context, settings, false); playing = player != null
        if (settings.vibrationEnabled) {
            try {
                val vibrator = if (Build.VERSION.SDK_INT >= 31) {
                    context.getSystemService(VibratorManager::class.java).defaultVibrator
                } else {
                    @Suppress("DEPRECATION")
                    (context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator)
                }
                if (vibrator.hasVibrator()) {
                    vibrator.vibrate(VibrationEffect.createOneShot(230, VibrationEffect.DEFAULT_AMPLITUDE))
                }
            } catch (_: SecurityException) {
                // Не мешаем при отзыве разрешений или отсутствии вибромотора.
            }
        }
    }
}
