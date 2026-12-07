package ru.vexa.client

import android.content.Context

/** Private device cache. Never a source of authenticated order status or fare. */
internal object PassengerRouteMemory {
    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences(
        "vexa_passenger_route_memory93", Context.MODE_PRIVATE)
    // Do not mix cached orders from different backend installations.
    private fun key(owner: String, kind: String) = "${BuildConfig.VEXA_API_BASE_URL}:$owner:$kind"
    fun loadRoute(context: Context, owner: String): PassengerSavedRoute? = runCatching {
        PassengerRouteCodec93.decodeRoute(prefs(context).getString(key(owner, "line"), null), owner)
    }.getOrNull()
    fun saveRoute(context: Context, value: PassengerSavedRoute) {
        runCatching {
            prefs(context).edit().putString(key(value.owner, "line"), PassengerRouteCodec93.encodeRoute(value)).apply()
        }
    }
    fun loadTrip(context: Context, owner: String): PassengerSavedTrip? = runCatching {
        PassengerRouteCodec93.decodeTrip(prefs(context).getString(key(owner, "trip"), null))
    }.getOrNull()
    fun saveTrip(context: Context, owner: String, trip: PassengerSavedTrip) {
        if (owner.startsWith("guest:") || owner.startsWith("preview:")) return
        runCatching {
            prefs(context).edit().putString(key(owner, "trip"), PassengerRouteCodec93.encodeTrip(trip)).apply()
        }
    }
    fun clearRoute(context: Context, owner: String) { prefs(context).edit().remove(key(owner, "line")).apply() }
    fun clearDraftRoute(context: Context, owner: String) {
        if (loadRoute(context, owner)?.orderId == null) clearRoute(context, owner)
    }
    fun clearAll(context: Context, owner: String) {
        prefs(context).edit().remove(key(owner, "line")).remove(key(owner, "trip")).apply()
    }
}
