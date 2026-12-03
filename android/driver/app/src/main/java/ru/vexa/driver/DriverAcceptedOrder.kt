package ru.vexa.driver

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.SystemClock
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/** In-process, one-shot event. Only a server-confirmed acceptance can publish it. */
internal object DriverAcceptedOrder {
    data class Event(val order: JSONObject, val session: String, val createdAt: Long)
    val pending = MutableStateFlow<Event?>(null)
    private const val ID = 2403
    private const val CHANNEL = "vexa_accepted_order_v1"

    fun publish(response: JSONObject, offeredId: String, session: String?): Boolean {
        val order = response.optJSONObject("order") ?: return false
        if (session.isNullOrBlank() || session != DriverApiClient.getAccessToken()) return false
        if (!DriverAcceptedOrderRules.confirmed(response.optBoolean("success", false), response.optBoolean("accepted", false),
                response.optBoolean("expired", false), response.optBoolean("cancelled", false),
                order.optString("id"), order.optString("status"), offeredId)) return false
        pending.value = Event(JSONObject(order.toString()), session, SystemClock.elapsedRealtime())
        return true
    }
    fun take(event: Event): Boolean = pending.compareAndSet(event, null)
    fun openIntent(context: Context) = Intent(context, MainActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
    fun notifyAccepted(context: Context) {
        if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "Принятые заказы VEXA", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(context, ID, openIntent(context), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        runCatching { manager.notify(ID, Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Заказ принят")
            .setContentText("Открыть маршрут до пассажира в VEXA").setContentIntent(open)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setAutoCancel(true).setTimeoutAfter(120_000L).build()) }
    }
    fun clearNotification(context: Context) {
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(ID)
    }
}
