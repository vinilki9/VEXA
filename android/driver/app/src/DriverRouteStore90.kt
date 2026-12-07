package ru.vexa.driver

import android.content.Context
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import ru.vexa.offline.NavPoint
import ru.vexa.offline.OfflineNode
import ru.vexa.offline.OfflineRoute
import java.security.MessageDigest

internal data class StoredManualRoute90(val target: NavPoint, val line: List<NavPoint>, val following: Boolean, val offlineRoute: OfflineRoute?)

internal data class StoredOrderRoute90(val id: String, val key: String, val target: NavPoint, val line: List<NavPoint>)

/** Private per-session storage. Unconfirmed orders can only be displayed as a read-only preview. */
internal class DriverRouteStore90(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("vexa_driver_route90", Context.MODE_PRIVATE)
    private fun currentScope(): String? = DriverApiClient.getAccessToken()?.let { token ->
        MessageDigest.getInstance("SHA-256").digest(token.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
    } ?: if (BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW) "preview" else null
    private val scope = currentScope()
    private fun read(key: String): JSONObject? = runCatching {
        if (scope == null || currentScope() != scope || prefs.getString("owner", null) != scope) null
        else prefs.getString(key, null)?.let { JSONObject(it) }
    }.getOrNull()
    private fun write(key: String, value: JSONObject) {
        if (scope == null || currentScope() != scope) return
        val edit = prefs.edit()
        if (prefs.getString("owner", null) != scope) edit.clear()
        // Synchronous commit at explicit route changes, not on GPS ticks.
        if (!edit.putString("owner", scope).putString(key, value.toString()).commit()) Log.w("VexaRoute90", "Route save failed")
    }
    private fun remove(key: String) {
        if (scope != null && currentScope() == scope && prefs.getString("owner", null) == scope) prefs.edit().remove(key).commit()
    }
    private fun point(p: NavPoint) = JSONArray().put(p.latitude).put(p.longitude)
    private fun decode(p: JSONArray): NavPoint {
        val lat = p.getDouble(0); val lon = p.getDouble(1)
        require(RouteIdentity90.valid(lat, lon))
        return NavPoint(lat, lon)
    }
    private fun encodeLine(line: List<NavPoint>) = JSONArray().apply { line.forEach { put(point(it)) } }
    private fun decodeLine(a: JSONArray): List<NavPoint> = List(a.length()) { decode(a.getJSONArray(it)) }
    fun loadManual(): StoredManualRoute90? = runCatching {
        val obj = read("manual") ?: return null
        val target = decode(obj.getJSONArray("target"))
        val line = decodeLine(obj.getJSONArray("line"))
        val route = obj.optJSONObject("offline")?.let { o ->
            val nodes = o.getJSONArray("nodes")
            OfflineRoute(List(nodes.length()) { i ->
                val n = nodes.getJSONArray(i); val lat = n.getDouble(1); val lon = n.getDouble(2)
                require(RouteIdentity90.valid(lat, lon)); OfflineNode(n.getLong(0), lat, lon)
            }, o.getDouble("meters"), o.getDouble("seconds"), o.getString("region"), o.getDouble("startSnap"), o.getDouble("endSnap"))
        }
        StoredManualRoute90(target, line, obj.optBoolean("following") && line.size > 1, route)
    }.getOrNull()
    fun saveManual(route: StoredManualRoute90) {
        val obj = JSONObject().put("target", point(route.target)).put("line", encodeLine(route.line)).put("following", route.following)
        route.offlineRoute?.let { r ->
            val nodes = JSONArray().apply { r.points.forEach { put(JSONArray().put(it.id).put(it.latitude).put(it.longitude)) } }
            obj.put("offline", JSONObject().put("nodes", nodes).put("meters", r.meters).put("seconds", r.seconds)
                .put("region", r.sourceRegion).put("startSnap", r.startSnapMeters).put("endSnap", r.endSnapMeters))
        }
        write("manual", obj)
    }
    fun clearManual() = remove("manual")
    fun loadCachedOrder(): StoredOrderRoute90? = runCatching {
        val obj = read("order") ?: return null
        StoredOrderRoute90(obj.getString("id"), obj.getString("key"), decode(obj.getJSONArray("target")), decodeLine(obj.getJSONArray("line")))
            .takeIf { it.id.isNotBlank() && it.line.isNotEmpty() }
    }.getOrNull()
    fun loadOrder(key: String): List<NavPoint>? = loadCachedOrder()?.takeIf { it.key == key }?.line
    fun saveOrder(key: String, id: String, target: NavPoint, line: List<NavPoint>) = write("order", JSONObject().put("key", key).put("id", id).put("target", point(target)).put("line", encodeLine(line)))
    fun retainOrders(active: Set<String>) {
        val obj = read("order") ?: return
        if (!RouteIdentity90.shouldRetain(obj.optString("id"), active)) remove("order")
    }
    fun finishOrder(id: String) { if (read("order")?.optString("id") == id) remove("order") }
    fun clearAll() { prefs.edit().clear().commit() }
}
