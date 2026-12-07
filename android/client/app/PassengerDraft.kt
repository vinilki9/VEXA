package ru.vexa.client

import android.content.Context
import org.json.JSONObject
import java.security.MessageDigest

internal data class PassengerDraft(val pickup: AddressResult?, val destination: AddressResult?, val comment: String,
    val name: String = "", val tariff: String = "", val payment: String = "",
    val child: Boolean = false, val animal: Boolean = false, val entrance: String = "")

internal object PassengerDraftStore {
    val discardRevision = androidx.compose.runtime.mutableIntStateOf(0)
    private const val FILE = "vexa_passenger_route_draft"
    fun key(): String? {
        val phone = ApiClient.getPassengerPhone()?.trim().orEmpty()
        if (phone.isBlank() || ApiClient.getAccessToken().isNullOrBlank()) return null
        return MessageDigest.getInstance("SHA-256")
            .digest((phone + ":" + BuildConfig.VEXA_CITY_CODE).toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it.toInt() and 255) }
    }
    // Separate anonymous draft; never use it to restore an authenticated order.
    fun localKey(): String = if (BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW)
        "preview:" + BuildConfig.VEXA_CITY_CODE else key() ?: "guest:" + BuildConfig.VEXA_CITY_CODE
    private fun preferences(context: Context) =
        context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    private fun point(value: JSONObject?): AddressResult? {
        value ?: return null
        val name = value.optString("name").trim()
        val lat = value.optDouble("lat", Double.NaN)
        val lon = value.optDouble("lon", Double.NaN)
        return if (name.isNotBlank() && name.length <= 500 && lat in -90.0..90.0 && lon in -180.0..180.0)
            AddressResult(name, lat, lon) else null
    }
    fun load(context: Context, key: String): PassengerDraft? = runCatching {
        val text = preferences(context).getString(key, null) ?: return@runCatching null
        val value = JSONObject(text)
        val from = point(value.optJSONObject("from"))
        val to = point(value.optJSONObject("to"))
        if (from == null && to == null) null else PassengerDraft(from, to,
            if (from == null) "" else value.optString("comment").take(500),
            name = value.optString("passenger_name").take(80),
            tariff = value.optString("tariff").take(80),
            payment = value.optString("payment").takeIf { it in VexaClientPreferences.paymentMethods }.orEmpty(),
            child = value.optBoolean("child"), animal = value.optBoolean("animal"),
            entrance = value.optString("entrance").take(12))
    }.getOrNull()

    fun clear(context: Context, key: String) {
        preferences(context).edit().remove(key).apply()
    }

    fun discard(context: Context) {
        val owner = localKey()
        clear(context, owner)
        PassengerRouteMemory.clearDraftRoute(context, owner)
        discardRevision.intValue++
    }

    fun save(context: Context, key: String, draft: PassengerDraft) {
        if (draft.pickup == null && draft.destination == null) {
            clear(context, key)
            return
        }
        fun json(point: AddressResult?) = point?.let {
            JSONObject().put("name", it.name).put("lat", it.latitude).put("lon", it.longitude)
        }
        val value = JSONObject().put("from", json(draft.pickup)).put("to", json(draft.destination))
            .put("comment", draft.comment.take(500))
            .put("passenger_name", draft.name.take(80)).put("tariff", draft.tariff.take(80))
            .put("payment", draft.payment).put("child", draft.child).put("animal", draft.animal)
            .put("entrance", draft.entrance.take(12))
        preferences(context).edit().putString(key, value.toString()).apply()
    }
}
