package ru.vexa.driver

import android.app.Activity
import android.app.Application
import android.app.KeyguardManager
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.text.TextUtils
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject
import java.time.OffsetDateTime

internal object DriverOrderOverlaySettings {
    private const val PREF = "vexa_overlay_order_v1"
    fun enabled(context: Context) = context.getSharedPreferences(PREF, Context.MODE_PRIVATE).getBoolean("enabled", false)
    fun save(context: Context, enabled: Boolean) {
        context.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().putBoolean("enabled", enabled).apply()
    }
}

// Main-thread lifecycle tracking; includes Settings and Finance activities.
internal object DriverOverlayVisibility : Application.ActivityLifecycleCallbacks {
    private val started = mutableSetOf<Activity>()
    var changed: (() -> Unit)? = null
    val appVisible get() = started.isNotEmpty()
    override fun onActivityStarted(activity: Activity) { started.add(activity); changed?.invoke() }
    override fun onActivityStopped(activity: Activity) { started.remove(activity); changed?.invoke() }
    override fun onActivityDestroyed(activity: Activity) { started.remove(activity); changed?.invoke() }
    override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) = Unit
    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
}

internal object DriverOrderOverlayEvents {
    val revision = MutableStateFlow(0L)
}

/** Activity launch only after explicit acceptance and server confirmation. All view work on main. */
internal class DriverOrderOverlay(
    private val context: Context,
    private val respond: (String, Long, Boolean, (Result<JSONObject>) -> Unit) -> Unit
) {
    private val main = Handler(Looper.getMainLooper())
    private val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val keyguard = context.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
    private val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
    private var current: JSONObject? = null
    private var deadline = 0L
    private var root: LinearLayout? = null
    private var countdown: TextView? = null
    private var status: TextView? = null
    private var yes: Button? = null
    private var no: Button? = null
    private var renderedId = ""
    private var pendingId = ""
    private var resolvedId = ""
    private var lastPollElapsed = 0L
    private var session: String? = null
    private val ticker = object : Runnable {
        override fun run() {
            render()
            if (current != null) main.postDelayed(this, 250L)
        }
    }

    fun update(response: JSONObject) {
        val token = DriverApiClient.getAccessToken()
        if (token.isNullOrBlank()) { clear(); return }
        if (session != token) { clear(); session = token; resolvedId = "" }
        val offer = response.optJSONArray("offers")?.optJSONObject(0)
        val id = offer?.optString("offer_id").orEmpty()
        // Refuse missing or expired server timestamps rather than inventing a new deadline.
        val expires = runCatching { OffsetDateTime.parse(offer?.optString("expires_at").orEmpty()).toInstant().toEpochMilli() }.getOrNull() ?: 0L
        if (offer == null || id.isBlank() || id == resolvedId || expires <= System.currentTimeMillis()) {
            clear(); return
        }
        if (current?.optString("offer_id") != id) hide()
        current = offer
        deadline = expires
        lastPollElapsed = android.os.SystemClock.elapsedRealtime()
        DriverOverlayVisibility.changed = { render() }
        main.removeCallbacks(ticker)
        ticker.run()
    }

    fun clear() {
        main.removeCallbacks(ticker)
        current = null
        deadline = 0L
        DriverOverlayVisibility.changed = null
        hide()
    }

    private fun hide() {
        root?.let { runCatching { wm.removeViewImmediate(it) } }
        root = null; countdown = null; status = null; yes = null; no = null; renderedId = ""
    }

    private fun render() {
        val offer = current ?: return
        val id = offer.optString("offer_id")
        val left = deadline - System.currentTimeMillis()
        // Fail closed when the poll is no longer fresh or the driver session changed.
        if (left <= 0L || session != DriverApiClient.getAccessToken() ||
            android.os.SystemClock.elapsedRealtime() - lastPollElapsed > 12_000L) { clear(); return }
        if (!DriverOrderOverlaySettings.enabled(context) || !Settings.canDrawOverlays(context) ||
            DriverOverlayVisibility.appVisible || keyguard.isKeyguardLocked || !power.isInteractive) {
            hide(); return
        }
        if (root == null || renderedId != id) show(offer)
        countdown?.text = "Осталось ${(left + 999L) / 1000L} сек."
        val enabled = pendingId.isEmpty() && id != resolvedId && left > 0
        yes?.isEnabled = enabled; no?.isEnabled = enabled
    }

    private fun dp(value: Int) = (value * context.resources.displayMetrics.density + .5f).toInt()
    private fun rounded(color: Int, radius: Int, border: Int? = null) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
        if (border != null) setStroke(dp(1), border)
    }
    private fun text(value: String, size: Float, color: Int, bold: Boolean = false) = TextView(context).apply {
        text = value; textSize = size; setTextColor(color)
        if (bold) setTypeface(typeface, Typeface.BOLD)
        maxLines = 2; ellipsize = TextUtils.TruncateAt.END
        setPadding(0, dp(3), 0, dp(3))
    }

    private fun show(offer: JSONObject) {
        hide()
        val ink = Color.parseColor("#E3E6E8")
        val orange = Color.parseColor("#E89A48")
        val teal = Color.parseColor("#16B8AC")
        val muted = Color.parseColor("#B6C4CF")
        val order = offer.optJSONObject("order") ?: JSONObject()
        val id = offer.optString("offer_id")
        val card = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(10), dp(14), dp(12))
            background = rounded(Color.parseColor("#20262C"), 16, orange)
            elevation = dp(8).toFloat()
        }
        card.addView(text("VEXA · Новый заказ", 17f, orange, true))
        val price = driverOrderFare(order).takeUnless { it == "—" }
        val distance = offer.optInt("distance_to_pickup_meters", -1)
        card.addView(text(listOfNotNull(price?.let { "$it ₽" }, distance.takeIf { it >= 0 }?.let { "Подача: $it м" }).joinToString("  ·  ").ifBlank { "Стоимость не указана" }, 19f, ink, true))
        card.addView(text("Откуда: " + (order.optJSONObject("pickup")?.optString("address")?.takeIf { it.isNotBlank() } ?: "Не указано"), 14f, ink))
        card.addView(text("Куда: " + (order.optJSONObject("destination")?.optString("address")?.takeIf { it.isNotBlank() } ?: "Не указано"), 14f, ink))
        val requirements = driverOrderRequirements(order).joinToString(" · ")
        if (requirements.isNotBlank()) card.addView(text(requirements, 13f, teal, true))
        val comment = if (order.isNull("comment")) "" else order.optString("comment").trim()
        if (comment.isNotBlank()) card.addView(text("Подача: $comment", 13f, muted))
        countdown = text("", 13f, orange, true).also { card.addView(it) }
        status = text(if (pendingId == id) "Отправляем ответ…" else "", 12f, muted).also { card.addView(it) }
        val actions = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        fun action(label: String, accept: Boolean): Button = Button(context).apply {
            text = label; textSize = 13f; isAllCaps = false; minHeight = dp(48)
            setTextColor(if (accept) Color.parseColor("#102D2B") else ink)
            background = rounded(if (accept) teal else Color.parseColor("#454B53"), 10)
            filterTouchesWhenObscured = true
            setOnClickListener { send(id, accept) }
            val lp = LinearLayout.LayoutParams(0, dp(52), 1f)
            if (!accept) lp.marginEnd = dp(8)
            actions.addView(this, lp)
        }
        no = action("Отклонить", false); yes = action("Принять", true)
        card.addView(actions)
        val params = WindowManager.LayoutParams(
            (context.resources.displayMetrics.widthPixels - dp(24)).coerceAtMost(dp(400)).coerceAtLeast(dp(200)),
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL; y = dp(60) }
        try { wm.addView(card, params); root = card; renderedId = id }
        catch (e: RuntimeException) { Log.w("VexaOverlay", "Не удалось показать карточку", e); hide() }
    }

    private fun send(id: String, accept: Boolean) {
        if (current?.optString("offer_id") != id || pendingId.isNotEmpty() || id == resolvedId || !DriverOrderOverlaySettings.enabled(context) || !Settings.canDrawOverlays(context) || deadline <= System.currentTimeMillis() ||
            session != DriverApiClient.getAccessToken() || DriverOverlayVisibility.appVisible || keyguard.isKeyguardLocked) return
        pendingId = id
        yes?.isEnabled = false; no?.isEnabled = false
        status?.text = "Отправляем ответ…"
        val originalSession = session
        val offeredOrderId = current?.optJSONObject("order")?.optString("id").orEmpty()
        respond(id, deadline, accept) { result ->
            pendingId = ""
            if (session == originalSession && originalSession == DriverApiClient.getAccessToken()) {
                val response = result.getOrNull()
                if (response != null) {
                    resolvedId = id
                    if (accept && DriverAcceptedOrder.publish(response, offeredOrderId, originalSession)) {
                        // Fallback notification is available if Android blocks a background launch.
                        DriverAcceptedOrder.notifyAccepted(context)
                        if (!keyguard.isKeyguardLocked && power.isInteractive) {
                            // Start while the user-interacted overlay is still visible.
                            runCatching { context.startActivity(DriverAcceptedOrder.openIntent(context)) }
                        }
                    }
                    if (current?.optString("offer_id") == id) clear()
                    DriverOfferAlerts.clearNotification(context)
                    DriverOrderOverlayEvents.revision.value += 1L
                    if (!response.optBoolean("success", true) || response.optBoolean("expired", false) || response.optBoolean("cancelled", false)) {
                        android.widget.Toast.makeText(context, "Предложение больше недоступно", android.widget.Toast.LENGTH_SHORT).show()
                    }
                } else if (current?.optString("offer_id") == id) {
                    status?.text = "Ответ не подтверждён. Проверьте заказы VEXA."
                    // Never immediately replay an ambiguous action; backend may have committed it.
                    resolvedId = id
                    DriverOrderOverlayEvents.revision.value += 1L
                    main.postDelayed({ if (current?.optString("offer_id") == id) clear() }, 1500L)
                }
            }
        }
    }
}
