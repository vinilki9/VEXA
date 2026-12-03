package ru.vexa.driver

import ru.vexa.offline.VexaSettingsSlider

import android.content.Context
import android.content.SharedPreferences
import android.graphics.RectF
import android.location.Location
import android.location.LocationManager
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.sources.VectorSource
import org.maplibre.geojson.Feature
import ru.vexa.offline.NavPoint
import ru.vexa.offline.RouteMatcher
import kotlin.math.roundToInt

internal data class CurrentStreetConfig(val enabled: Boolean = true, val size: Int = 18, val opacity: Int = 96)
private fun streetPrefs(context: Context) = context.getSharedPreferences("vexa_current_street", Context.MODE_PRIVATE)
private fun loadStreet(p: SharedPreferences) = CurrentStreetConfig(p.getBoolean("enabled", true),
    p.getInt("size",18).coerceIn(12,26), p.getInt("opacity",96).coerceIn(60,100))

@Composable internal fun rememberCurrentStreetConfig(): CurrentStreetConfig {
    val context = LocalContext.current
    val p = remember(context) { streetPrefs(context) }
    var config by remember(p) { mutableStateOf(loadStreet(p)) }
    DisposableEffect(p) {
        val listener = SharedPreferences.OnSharedPreferenceChangeListener { _, _ -> config = loadStreet(p) }
        p.registerOnSharedPreferenceChangeListener(listener)
        onDispose { p.unregisterOnSharedPreferenceChangeListener(listener) }
    }
    return config
}

@Composable internal fun CurrentStreetBadge(name: String, config: CurrentStreetConfig) {
    Surface(modifier = Modifier.padding(horizontal = 12.dp).widthIn(max = 320.dp),
        color = Color(0xFF263531).copy(alpha = config.opacity / 100f), shape = RoundedCornerShape(9.dp)) {
        Text(name, modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
            color = Color(0xFF75CFFF), fontSize = config.size.sp, fontWeight = FontWeight.Bold,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable internal fun CurrentStreetSettings() {
    val context = LocalContext.current
    val p = remember(context) { streetPrefs(context) }
    val config = rememberCurrentStreetConfig()
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("Показывать текущую улицу", Modifier.weight(1f))
        Switch(checked = config.enabled, onCheckedChange = { p.edit().putBoolean("enabled",it).apply() })
    }
    Text("Размер названия: ${config.size} sp")
    VexaSettingsSlider(value = config.size.toFloat(), onValueChange = { p.edit().putInt("size",it.roundToInt()).apply() }, valueRange = 12f..26f, steps = 13)
    Text("Непрозрачность фона: ${config.opacity}%")
    VexaSettingsSlider(value = config.opacity.toFloat(), onValueChange = { p.edit().putInt("opacity",it.roundToInt()).apply() }, valueRange = 60f..100f)
    Box(Modifier.fillMaxWidth().padding(4.dp), contentAlignment = Alignment.Center) { CurrentStreetBadge("улица Мира",config) }
    OutlinedButton(onClick = { p.edit().putBoolean("enabled",true).putInt("size",18).putInt("opacity",96).apply() }, modifier = Modifier.fillMaxWidth()) { Text("Сбросить настройки") }
    Text("Название появляется при достоверной позиции и наличии названия в карте, с маршрутом или без него.", fontSize = 12.sp)
}

/** Use road fill geometry, not rendered label positions or the destination address. */
internal fun findCurrentStreet(map: MapLibreMap?, fix: Location, route: List<NavPoint>, snapped: NavPoint?): String? {
    if (map == null || fix.provider != LocationManager.GPS_PROVIDER || !fix.hasAccuracy() || fix.accuracy > 25f) return null
    val style = map.style ?: return null
    if (!style.isFullyLoaded) return null
    val ids = listOf("roads", "roads-bridge", "roads-tunnel", "vexa-yard-roads").filter { style.getLayer(it) != null }
    if (ids.isEmpty()) return null
    val raw = NavPoint(fix.latitude, fix.longitude)
    val projected = RouteMatcher.project(raw, route)?.takeIf { it.deviationMeters <= 22.0 }
    val queryPoint = projected?.point ?: raw
    val screen = map.projection.toScreenLocation(LatLng(queryPoint.latitude, queryPoint.longitude))
    if (!screen.x.isFinite() || !screen.y.isFinite()) return null
    val features = runCatching { map.queryRenderedFeatures(RectF(screen.x-32f,screen.y-32f,screen.x+32f,screen.y+32f), *ids.toTypedArray()) }.getOrDefault(emptyList())
    // Dense/ambiguous query: fail closed rather than choose from an incomplete sample.
    if (features.size > 250) return null
    fun points(a: JSONArray): List<NavPoint> = (0 until a.length()).mapNotNull { i ->
        val pair = a.optJSONArray(i) ?: return@mapNotNull null
        val lon = pair.optDouble(0); val lat = pair.optDouble(1)
        if (lat in -90.0..90.0 && lon in -180.0..180.0) NavPoint(lat,lon) else null
    }
    fun geometry(features: List<Feature>): List<StreetGeometry> = features.flatMap { feature ->
        runCatching {
            val json = JSONObject(feature.toJson())
            val properties = json.optJSONObject("properties") ?: JSONObject()
            val name = listOf("name:ru", "name", "name:latin").firstNotNullOfOrNull { key ->
                properties.optString(key, "").takeIf { it.isNotBlank() && it != "null" }?.take(160)
            }
            val g = json.optJSONObject("geometry") ?: return@runCatching emptyList<StreetGeometry>()
            val coords = g.optJSONArray("coordinates") ?: return@runCatching emptyList<StreetGeometry>()
            when (g.optString("type")) {
                "LineString" -> listOf(StreetGeometry(name, points(coords)))
                "MultiLineString" -> (0 until coords.length()).mapNotNull { i -> coords.optJSONArray(i)?.let { StreetGeometry(name,points(it)) } }
                else -> emptyList()
            }
        }.getOrDefault(emptyList())
    }
    fun local(features: List<Feature>): List<StreetGeometry>? {
        // Loaded vector tiles can contain thousands of lines; never truncate into a false match.
        if (features.size > 16000) return null
        return geometry(features).filter { (RouteMatcher.project(raw,it.points)?.deviationMeters ?: Double.POSITIVE_INFINITY) <= 32.0 }
            .takeIf { it.size <= 250 }
    }
    var roads = local(features) ?: return null
    val roadLayer = style.getLayer("roads") as? LineLayer
    val labelLayer = style.getLayer("street-labels") as? SymbolLayer
    val source = roadLayer?.let { style.getSourceAs<VectorSource>(it.sourceId) }
    val roadSourceLayer = roadLayer?.sourceLayer
    val nameSourceLayer = labelLayer?.sourceLayer
    // Query source data even when a label was hidden by zoom or collision detection.
    // If rendered roads are unavailable (camera moved), use already-loaded road source tiles.
    if (roads.isEmpty() && source != null && !roadSourceLayer.isNullOrBlank()) {
        roads = local(runCatching { source.querySourceFeatures(arrayOf(roadSourceLayer), null) }.getOrDefault(emptyList())) ?: return null
    }
    if (roads.any { it.name.isNullOrBlank() } && source != null && !nameSourceLayer.isNullOrBlank() && nameSourceLayer != roadSourceLayer) {
        val names = local(runCatching { source.querySourceFeatures(arrayOf(nameSourceLayer), null) }.getOrDefault(emptyList())) ?: return null
        roads = CurrentStreetMatching.attachNames(raw,roads,names)
    }
    val heading = fix.bearing.toDouble().takeIf { fix.hasBearing() && fix.hasSpeed() && fix.speed >= 2.5f }
    return CurrentStreetMatching.resolve(raw,fix.accuracy.toDouble(),heading,route,roads,snapped)
}
