package ru.vexa.driver

import android.Manifest
import android.app.Notification
import android.app.KeyguardManager
import android.os.PowerManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

internal object DriverOrderNavigation {
    data class Event(val session: String, val order: JSONObject)
    val pending = MutableStateFlow<Event?>(null)
    private const val CHANNEL = "vexa_accepted_order"
    private const val NOTIFICATION_ID = 2403
    fun acceptedOrder(response: JSONObject): JSONObject? {
        val order = response.optJSONObject("order") ?: return null
        return order.takeIf { DriverOrderNavigationRules.confirmed(response.optBoolean("success", false),
            response.optBoolean("accepted", false), response.optBoolean("expired", false),
            response.optBoolean("cancelled", false), it.optString("id"), it.optString("status")) }
    }
    // Invoked on main thread after API success. No order details are put in the launch Intent.
    fun publish(session: String?, order: JSONObject) {
        if (!session.isNullOrBlank() && session == DriverApiClient.getAccessToken() &&
            order.optString("id").isNotBlank() && DriverOrderNavigationRules.target(order.optString("status")) != null)
            pending.value = Event(session, order)
    }
    fun openFromOverlay(context: Context, session: String?, order: JSONObject) {
        if (session.isNullOrBlank() || session != DriverApiClient.getAccessToken()) return
        publish(session, order)
        // Android may block background Activity starts. Keep a private tap-to-open notification.
        val intent = Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or
            Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val keyguard = context.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        if (!keyguard.isKeyguardLocked && power.isInteractive && !DriverOverlayVisibility.appVisible) {
            runCatching { context.startActivity(intent) }.onFailure { Log.w("VexaOrderNav", "Auto-open blocked", it) }
        }
        if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        runCatching {
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            manager.createNotificationChannel(NotificationChannel(CHANNEL, "Принятый заказ VEXA", NotificationManager.IMPORTANCE_DEFAULT))
            val open = PendingIntent.getActivity(context, NOTIFICATION_ID, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            manager.notify(NOTIFICATION_ID, Notification.Builder(context, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_dialog_info).setContentTitle("Заказ принят")
                .setContentText("Открыть навигатор VEXA").setContentIntent(open).setAutoCancel(true)
                .setVisibility(Notification.VISIBILITY_PRIVATE).build())
        }
    }
    fun clearNotification(context: Context) {
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(NOTIFICATION_ID)
    }
}
