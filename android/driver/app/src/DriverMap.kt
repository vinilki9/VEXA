@file:OptIn(androidx.compose.ui.ExperimentalComposeUiApi::class)

package ru.vexa.driver

import android.Manifest
import android.os.Build
import android.speech.SpeechRecognizer
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.List
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import android.view.MotionEvent
import android.view.ViewConfiguration
import android.graphics.PointF
import android.graphics.Bitmap
import android.graphics.Canvas as AndroidCanvas
import android.graphics.Paint
import android.graphics.Path as AndroidPath
import android.graphics.Color as AndroidColor
import org.maplibre.android.annotations.Marker
import org.maplibre.android.annotations.IconFactory
import android.os.SystemClock
import android.content.Intent
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.foundation.clickable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.draw.rotate
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.Canvas
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.delay
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import org.maplibre.android.MapLibre
import org.maplibre.android.annotations.MarkerOptions
import org.json.JSONArray
import org.maplibre.android.style.sources.GeoJsonSource
import org.maplibre.android.style.sources.GeoJsonOptions
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import org.maplibre.android.style.expressions.Expression
import ru.vexa.offline.OfflineRoute
import org.maplibre.android.camera.CameraPosition
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.Style
import ru.vexa.offline.OfflineMbtilesServer
import ru.vexa.offline.installEntranceDoorIcon
import ru.vexa.offline.installCanopy96
import ru.vexa.offline.installBuildings97
import ru.vexa.offline.updateGreenRoute96
import ru.vexa.offline.updateFinish96
import ru.vexa.offline.configureMapBrand96
import ru.vexa.offline.MapBrand96
import ru.vexa.offline.EffectiveMapSource
import ru.vexa.offline.MapSourcePolicy
import ru.vexa.offline.MapVisualSettings
import ru.vexa.offline.MapAppearance
import ru.vexa.offline.rememberMapNight
import ru.vexa.offline.OfflineMapMode
import ru.vexa.offline.OfflineMapConnectivity
import ru.vexa.offline.OfflineNavigation
import ru.vexa.offline.DriverMapPerspective
import ru.vexa.offline.DriverMapPreference
import ru.vexa.offline.NavigationCameraRules
import ru.vexa.offline.GpsSmoother
import ru.vexa.offline.NavFix
import ru.vexa.offline.NavPoint
import ru.vexa.offline.RouteMatcher
import ru.vexa.offline.RerouteGate
import ru.vexa.offline.CameraMotion
import ru.vexa.offline.RoadAwareMatcher
import ru.vexa.offline.RoadMatch
import java.io.IOException
import java.util.concurrent.TimeUnit

private data class DriverPoint(val latitude: Double, val longitude: Double)
private data class PassengerLocationFix(val point: DriverPoint, val stale: Boolean, val updatedAt: String?)

private fun passengerLocationIcon(context: Context): org.maplibre.android.annotations.Icon {
    val density = context.resources.displayMetrics.density
    val original = android.graphics.BitmapFactory.decodeResource(context.resources, R.drawable.vexa_pedestrian94)
    val bitmap = Bitmap.createScaledBitmap(original, (32*density).toInt().coerceAtLeast(1), (44*density).toInt().coerceAtLeast(1), true)
    bitmap.density = context.resources.displayMetrics.densityDpi
    return IconFactory.getInstance(context).fromBitmap(bitmap)
}

// Observe the original touch stream without consuming map pan/pinch gestures.
private class DestinationHoldMapView(context: Context) : MapView(context) {
    var onDestinationHold: ((PointF) -> Unit)? = null
    var onObjectTap: ((PointF) -> Unit)? = null
    var onManualTouch: ((Boolean) -> Unit)? = null
    private var pendingTap: Runnable? = null
    private fun cancelObjectTap() { pendingTap?.let { removeCallbacks(it) }; pendingTap = null }
    private val slop = ViewConfiguration.get(context).scaledTouchSlop.toFloat()
    private var pointer = -1
    private var downX = 0f
    private var downY = 0f
    private val hold = Runnable {
        if (pointer != -1 && isAttachedToWindow && isShown) {
            pointer = -1
            onDestinationHold?.invoke(PointF(downX, downY))
        }
    }

    fun cancelDestinationHold() {
        removeCallbacks(hold)
        pointer = -1
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        var shortTap: PointF? = null
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                onManualTouch?.invoke(true)
                cancelObjectTap()
                cancelDestinationHold()
                if ((onDestinationHold != null || onObjectTap != null) && event.pointerCount == 1) {
                    pointer = event.getPointerId(0)
                    downX = event.x
                    downY = event.y
                    postDelayed(hold, 400L)
                }
            }
            MotionEvent.ACTION_MOVE -> {
                if (pointer != -1) {
                    val index = event.findPointerIndex(pointer)
                    if (index < 0 || event.pointerCount != 1 ||
                        kotlin.math.hypot(event.getX(index) - downX, event.getY(index) - downY) > slop) {
                        cancelDestinationHold()
                    }
                }
            }
            MotionEvent.ACTION_UP -> {
                if (pointer != -1 && event.pointerCount == 1 && event.eventTime - event.downTime < 400L &&
                    kotlin.math.hypot(event.x - downX, event.y - downY) <= slop) shortTap = PointF(event.x, event.y)
                cancelDestinationHold()
            }
            MotionEvent.ACTION_POINTER_DOWN, MotionEvent.ACTION_POINTER_UP,
            MotionEvent.ACTION_CANCEL -> cancelDestinationHold()
        }
        val handled = super.dispatchTouchEvent(event)
        if (event.actionMasked == MotionEvent.ACTION_UP || event.actionMasked == MotionEvent.ACTION_CANCEL ||
            (!handled && event.actionMasked == MotionEvent.ACTION_DOWN)) onManualTouch?.invoke(false)
        if (!handled && event.actionMasked == MotionEvent.ACTION_DOWN) cancelDestinationHold()
        if (handled) shortTap?.let { point ->
            val task = Runnable { pendingTap = null; if (isAttachedToWindow && isShown) onObjectTap?.invoke(point) }
            pendingTap = task
            postDelayed(task, ViewConfiguration.getDoubleTapTimeout().toLong())
        }
        return handled
    }

    override fun onDetachedFromWindow() {
        cancelObjectTap()
        cancelDestinationHold()
        super.onDetachedFromWindow()
    }
}

// FIX92: shared continuous speed-to-zoom curve.
internal fun guidanceZoomForSpeed(speedKmh: Double): Double =
    ru.vexa.offline.MapCamera92.speedZoom(15.0, speedKmh)

private val routeHttp = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS)
    .readTimeout(15, TimeUnit.SECONDS).build()

private fun JSONObject?.point(name: String): DriverPoint? {
    val point = this?.optJSONObject(name) ?: return null
    val lat = point.optDouble("latitude", Double.NaN)
    val lon = point.optDouble("longitude", Double.NaN)
    return if (lat in -90.0..90.0 && lon in -180.0..180.0) DriverPoint(lat, lon) else null
}

private const val NEON_SOURCE = "vexa-driver-route-v11"
private const val DRIVER_SOURCE = "vexa-driver-position-v12"
// FIX52: size ground-aligned street labels from the actual road fill width.
// Layout zoom expressions are evaluated at integer zoom levels. Use the lower
// integer width, not the next zoom's width, to keep a margin during pinch zoom.
private fun roadLabelSize(roads: LineLayer): Expression? {
    val width = roads.getLineWidth()
    fun sizeFor(value: Any): JSONArray {
        val w = JSONArray().put("max").put(0).put(value)
        return JSONArray().put("case")
            .put(JSONArray().put(">=").put(w).put(14))
            .put(JSONArray().put("min").put(13).put(JSONArray().put("*").put(w).put(0.55)))
            .put(0)
    }
    return runCatching {
        if (!width.isExpression) {
            val value = width.value ?: return null
            return Expression.raw(sizeFor(value).toString())
        }
        val raw = JSONArray(width.expression.toString())
        // Support the VEXA linear zoom/road-class interpolation. Unknown styles
        // retain no street labels rather than guessing an unsafe width.
        if (raw.optString(0) != "interpolate" ||
            raw.optJSONArray(1)?.optString(0) != "linear" ||
            raw.optJSONArray(2)?.optString(0) != "zoom" || raw.length() < 7) return null
        val stops = (3 until raw.length() - 1 step 2).map { raw.getDouble(it) to raw.get(it + 1) }
        if (stops.any { !it.first.isFinite() } || stops.zipWithNext().any { it.first.first >= it.second.first }) return null
        fun widthAt(z: Double): Any {
            if (z <= stops.first().first) return stops.first().second
            if (z >= stops.last().first) return stops.last().second
            val (lo, hi) = stops.zipWithNext().first { z >= it.first.first && z <= it.second.first }
            val t = (z - lo.first) / (hi.first - lo.first)
            return JSONArray().put("+")
                .put(JSONArray().put("*").put(lo.second).put(1.0 - t))
                .put(JSONArray().put("*").put(hi.second).put(t))
        }
        val step = JSONArray().put("step").put(JSONArray().put("zoom")).put(sizeFor(widthAt(0.0)))
        for (z in 1..24) step.put(z).put(sizeFor(widthAt(z.toDouble())))
        Expression.raw(step.toString())
    }.getOrNull()
}

private fun applyRoadLabels(style: Style) {
    val layer = style.getLayer("street-labels") as? SymbolLayer ?: return
    val roads = style.getLayer("roads") as? LineLayer
    val size = roads?.let { roadLabelSize(it) }
    if (size == null) {
        layer.setProperties(visibility("none"))
        return
    }
    layer.setProperties(
        symbolPlacement("line"),
        textAnchor("center"),
        textOffset(arrayOf(0f, 0f)),
        textTranslate(arrayOf(0f, 0f)),
        textRotationAlignment("map"),
        textPitchAlignment("map"),
        textKeepUpright(true),
        textSize(size),
        textHaloWidth(0f),
        textMaxAngle(15f),
        textAllowOverlap(false),
        textIgnorePlacement(false)
    )
}

// FIX53: typography only; preserve the glyph stack supplied by the map.
// Do not restyle one-way arrows or navigation symbols.
private fun applyComfortableMapTypography(style: Style, night: Boolean) {
    fun tune(ids: List<String>, size: Float, day: String, dark: String, halo: Float) {
        ids.forEach { id ->
            val layer = style.getLayer(id) as? SymbolLayer ?: return@forEach
            layer.setProperties(
                textSize(size),
                textColor(if (night) dark else day),
                textHaloColor(if (night) "#26332F" else "#F5F6ED"),
                textHaloWidth(halo),
                textHaloBlur(0.3f),
                textLetterSpacing(0.015f),
                textAllowOverlap(false),
                textIgnorePlacement(false)
            )
        }
    }
    tune(listOf("place-labels"), 15f, "#344A40", "#D6E1DB", 0.7f)
    tune(listOf("house-numbers"), 11f, "#48554D", "#C4D1CA", 0.55f)
    tune(listOf("park-labels"), 11f, "#416C42", "#A6C9A4", 0.6f)
    tune(listOf("water-labels"), 11f, "#39667A", "#A7C8D9", 0.6f)
    tune(listOf("poi-labels", "vexa-detail-labels"), 11f, "#46574E", "#C6D5CC", 0.6f)
    tune(listOf("entrance-labels", "entrances-labels", "vexa-entrance-labels"), 10f,
        "#32645A", "#A9D3C6", 0.5f)
    // Keep the width-dependent size, ground alignment and zero offset from FIX52.
    (style.getLayer("street-labels") as? SymbolLayer)?.setProperties(
        textColor(if (night) "#D5DFDA" else "#435249"),
        textHaloWidth(0f), textHaloBlur(0f), textLetterSpacing(0.01f)
    )
}

private const val DRIVER_SYMBOL = "vexa-driver-cursor-v12"
private const val DRIVER_IMAGE = "vexa-driver-image-v12"

/** Explicit style layer: the cursor must always be above every route layer. */
private fun compactWaypointIcon(context: Context): org.maplibre.android.annotations.Icon {
    val density = context.resources.displayMetrics.density
    val w = (25 * density).toInt().coerceAtLeast(22)
    val h = (33 * density).toInt().coerceAtLeast(29)
    val bitmap = android.graphics.Bitmap.createBitmap(w, h, android.graphics.Bitmap.Config.ARGB_8888)
    bitmap.density = context.resources.displayMetrics.densityDpi
    val canvas = android.graphics.Canvas(bitmap)
    val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
        color = android.graphics.Color.rgb(222, 49, 65)
    }
    val path = android.graphics.Path().apply {
        moveTo(w * 0.5f, h * 0.97f)
        cubicTo(w * 0.12f, h * 0.52f, 0f, h * 0.33f, w * 0.16f, h * 0.18f)
        cubicTo(w * 0.32f, -h * 0.04f, w * 0.68f, -h * 0.04f, w * 0.84f, h * 0.18f)
        cubicTo(w.toFloat(), h * 0.33f, w * 0.88f, h * 0.52f, w * 0.5f, h * 0.97f)
        close()
    }
    canvas.drawPath(path, paint)
    paint.color = android.graphics.Color.WHITE
    canvas.drawCircle(w * 0.5f, h * 0.28f, w * 0.14f, paint)
    return org.maplibre.android.annotations.IconFactory.getInstance(context).fromBitmap(bitmap)
}

private fun updateDriverPosition(style: Style, fix: Location?) {
    val source = style.getSourceAs<GeoJsonSource>(DRIVER_SOURCE) ?: return
    val features = JSONArray()
    if (fix != null) features.put(JSONObject().put("type", "Feature").put("properties", JSONObject())
        .put("geometry", JSONObject().put("type", "Point")
            .put("coordinates", JSONArray().put(fix.longitude).put(fix.latitude))))
    source.setGeoJson(JSONObject().put("type", "FeatureCollection").put("features", features).toString())
}

private fun updateDriverSymbol(style: Style, context: Context, fix: Location?,
                               choice: DriverMarkerStyle.Choice, bearing: Double, pitch: Double) {
    val source = style.getSourceAs<GeoJsonSource>(DRIVER_SOURCE) ?: GeoJsonSource(DRIVER_SOURCE)
        .also { style.addSource(it) }
    val features = JSONArray()
    if (fix != null) {
        val angle = if (fix.hasBearing()) (fix.bearing - bearing).toFloat() else 0f
        val markerDp = if (pitch > 0.1) 38 else 40
        val size = (markerDp * context.resources.displayMetrics.density).toInt().coerceIn(markerDp, 256)
        val bitmap = DriverMarkerStyle.bitmap(choice, size, angle, pitch)
        bitmap.density = context.resources.displayMetrics.densityDpi
        style.addImage(DRIVER_IMAGE, bitmap)
        if (style.getLayer(DRIVER_SYMBOL) == null) {
            style.addLayer(SymbolLayer(DRIVER_SYMBOL, DRIVER_SOURCE).withProperties(
                iconImage(DRIVER_IMAGE), iconAllowOverlap(true), iconIgnorePlacement(true),
                iconAnchor("center"), iconSize(1f), iconPitchAlignment("viewport"), iconRotationAlignment("viewport")
            ))
        }
        features.put(JSONObject().put("type", "Feature").put("properties", JSONObject())
            .put("geometry", JSONObject().put("type", "Point")
                .put("coordinates", JSONArray().put(fix.longitude).put(fix.latitude))))
    }
    source.setGeoJson(JSONObject().put("type", "FeatureCollection").put("features", features).toString())
}

/** FIX54: muted green ribbon, ground aligned; no glow or longitudinal gradient. */
private fun updateSoftGreenRoute(style: Style, points: List<DriverPoint>) {
    style.updateGreenRoute96(NEON_SOURCE, points.map { it.latitude to it.longitude }, DRIVER_SYMBOL)
}

/** FIX76 destination: approved palette; bottom anchor remains at selected coordinates. */
private fun updateDestination76(style: Style, context: Context, points: List<DriverPoint>) {
    style.updateFinish96(context, "vexa-destination76", points.map { it.latitude to it.longitude })
}

/** Straight-line gap only; not a driving or walking route. Never part of route guidance. */
private fun updateDestinationGap76(style: Style, roadEnd: DriverPoint?, target: DriverPoint?) {
    val id = "vexa-destination-gap76"
    val source = style.getSourceAs<GeoJsonSource>(id) ?: GeoJsonSource(id).also { style.addSource(it) }
    if (style.getLayer(id) == null) {
        val layer = LineLayer(id, id).withProperties(lineColor("#E7A93B"), lineWidth(2f), lineOpacity(.9f),
            lineDasharray(arrayOf(2f, 3f)))
        if (style.getLayer("vexa-destination76") != null) style.addLayerBelow(layer, "vexa-destination76") else style.addLayer(layer)
    }
    val features = JSONArray()
    if (roadEnd != null && target != null && ru.vexa.offline.distanceMeters(NavPoint(roadEnd.latitude, roadEnd.longitude),
            NavPoint(target.latitude, target.longitude)) > 5.0) {
        val coords = JSONArray().put(JSONArray().put(roadEnd.longitude).put(roadEnd.latitude))
            .put(JSONArray().put(target.longitude).put(target.latitude))
        features.put(JSONObject().put("type", "Feature").put("properties", JSONObject())
            .put("geometry", JSONObject().put("type", "LineString").put("coordinates", coords)))
    }
    source.setGeoJson(JSONObject().put("type", "FeatureCollection").put("features", features).toString())
}

private fun updateAlternativeRoutes(style: Style, routes: List<OfflineRoute>) {
    val id = "vexa-route-alternatives37"
    val source = style.getSourceAs<GeoJsonSource>(id) ?: GeoJsonSource(id).also { style.addSource(it) }
    if (style.getLayer(id) == null) {
        val layer = LineLayer(id, id).withProperties(lineCap("round"), lineJoin("round"), lineWidth(6f), lineColor("#849BAA"), lineOpacity(0.85f))
        if (style.getLayer("vexa-route-neon-edge") != null) style.addLayerBelow(layer, "vexa-route-neon-edge")
        else if (style.getLayer(DRIVER_SYMBOL) != null) style.addLayerBelow(layer, DRIVER_SYMBOL)
        else style.addLayer(layer)
    }
    val features = JSONArray()
    routes.filter { it.points.size > 1 }.forEach { route ->
        val coords = JSONArray()
        route.points.forEach { coords.put(JSONArray().put(it.longitude).put(it.latitude)) }
        features.put(JSONObject().put("type", "Feature").put("properties", JSONObject())
            .put("geometry", JSONObject().put("type", "LineString").put("coordinates", coords)))
    }
    source.setGeoJson(JSONObject().put("type", "FeatureCollection").put("features", features).toString())
}

private suspend fun fetchDriverRoute(start: DriverPoint, end: DriverPoint): List<DriverPoint> =
    withContext(Dispatchers.IO) {
        val base = "${BuildConfig.VEXA_MAP_BASE_URL}/v1/route".toHttpUrl()
        val url = base.newBuilder()
            .addQueryParameter("start_lat", start.latitude.toString())
            .addQueryParameter("start_lon", start.longitude.toString())
            .addQueryParameter("end_lat", end.latitude.toString())
            .addQueryParameter("end_lon", end.longitude.toString())
            .build()
        routeHttp.newCall(Request.Builder().url(url).get().build()).execute().use { response ->
            val raw = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                val error = runCatching { JSONObject(raw).optString("error") }.getOrDefault("")
                throw IllegalStateException(error.ifBlank { "Маршрутизация не настроена (${response.code})" })
            }
            val coordinates = JSONObject(raw).getJSONObject("geometry").getJSONArray("coordinates")
            buildList {
                for (i in 0 until coordinates.length()) {
                    val xy = coordinates.getJSONArray(i)
                    val lat = xy.getDouble(1); val lon = xy.getDouble(0)
                    require(lat in -90.0..90.0 && lon in -180.0..180.0) { "Некорректная геометрия маршрута" }
                    add(DriverPoint(lat, lon))
                }
            }
        }
    }

private data class DriverAddressResult(val name: String, val latitude: Double, val longitude: Double)

private suspend fun searchDriverAddress(context: Context, query: String, localOnly: Boolean): List<DriverAddressResult> =
    withContext(Dispatchers.IO) {
        if (localOnly) {
            val navigation = OfflineNavigation(context)
            if (navigation.status().addressRegions.isEmpty())
                throw IOException("Нет установленного адресного индекса")
            return@withContext navigation.search(query).map { DriverAddressResult(it.name, it.latitude, it.longitude) }
        }
        val url = "${BuildConfig.VEXA_MAP_BASE_URL}/v1/search".toHttpUrl().newBuilder()
            .addQueryParameter("q", query).build()
        routeHttp.newCall(Request.Builder().url(url).get().build()).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Сервис поиска недоступен (${response.code})")
            val list = JSONObject(response.body?.string().orEmpty()).optJSONArray("results")
                ?: return@use emptyList<DriverAddressResult>()
            buildList {
                for (i in 0 until minOf(list.length(), 15)) {
                    val row = list.optJSONObject(i) ?: continue
                    val name = row.optString("name").trim()
                    val lat = row.optDouble("latitude", Double.NaN)
                    val lon = row.optDouble("longitude", Double.NaN)
                    if (name.isNotEmpty() && lat in -90.0..90.0 && lon in -180.0..180.0)
                        add(DriverAddressResult(name, lat, lon))
                }
            }
        }
    }

/** Driver ride preview on VEXA MAP; GPS updates and route preview are separate from background dispatch GPS. */
@Composable
fun DriverMap(modifier: Modifier = Modifier, activeOrder: JSONObject? = null, autoCenter: Boolean = true, onGuidanceChanged: (Boolean) -> Unit = {}, ordersConfirmed: Boolean = true) {
    val context = LocalContext.current
    val passengerLocationMarkerIcon = remember(context) { passengerLocationIcon(context) }
    val visualRevision = MapVisualSettings.revision.intValue
    val visual = remember(context, visualRevision) { MapVisualSettings.load(context, driver = true) }
    var economy by remember(context) { mutableStateOf(DriverMapQuality.isEconomy(context)) }
    DisposableEffect(context) {
        val prefs = context.getSharedPreferences("vexa_map_quality", Context.MODE_PRIVATE)
        val listener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
            if (key == "economy") economy = DriverMapQuality.isEconomy(context)
        }
        prefs.registerOnSharedPreferenceChangeListener(listener)
        onDispose { prefs.unregisterOnSharedPreferenceChangeListener(listener) }
    }
    val lifecycleOwner = LocalLifecycleOwner.current
    val offlineSource = remember(context) { OfflineMbtilesServer(context) }
    var mapMode by remember(context) { mutableStateOf(OfflineMapMode.load(context)) }
    var appearance by remember(context) { mutableStateOf(MapAppearance.load(context)) }
    val night = rememberMapNight(appearance)
    var diagnosticsOpen by remember { mutableStateOf(false) }
    var perspective by remember(context) { mutableStateOf(DriverMapPreference.load(context)) }
    val cameraPrefs = remember(context) { context.getSharedPreferences("vexa_driver_camera90", Context.MODE_PRIVATE) }
    var customTilt by remember(context) { mutableStateOf(CameraTilt90.clamp(cameraPrefs.getFloat("tilt", NavigationCameraRules.driverTilt(perspective).toFloat()).toDouble())) }
    fun saveTilt(value: Double) {
        customTilt = CameraTilt90.clamp(value)
        cameraPrefs.edit().putFloat("tilt", customTilt.toFloat()).apply()
    }
    var gestureStartTilt by remember { mutableStateOf<Double?>(null) }
    var availableOffline by remember { mutableStateOf(false) }
    var hasInternet by remember { mutableStateOf(false) }
    var recheck by remember { mutableIntStateOf(0) }
    var styleVersion by remember { mutableIntStateOf(0) }
    var loadedStyleInfo by remember { mutableStateOf("Стиль ещё не загружен") }
    val effectiveSource = MapSourcePolicy.choose(mapMode, availableOffline, hasInternet)
    val offlineSelected = effectiveSource == EffectiveMapSource.OFFLINE
    val mapView = remember(context) {
        MapLibre.getInstance(context)
        DestinationHoldMapView(context).apply { onCreate(null) }
    }
    val locationManager = remember(context) { context.getSystemService(Context.LOCATION_SERVICE) as LocationManager }
    var map by remember { mutableStateOf<MapLibreMap?>(null) }
    var location by remember { mutableStateOf<Location?>(null) }
    var rawGuidanceFix by remember { mutableStateOf<Location?>(null) }
    var previewLocation by remember { mutableStateOf<Location?>(null) }
    var gpsStatus by remember { mutableStateOf("Поиск GPS…") }
    var gpsFresh by remember { mutableStateOf(false) }
    val displayFix = location ?: previewLocation
    val rerouteGate = remember { RerouteGate() }
    var rerouteMessage by remember { mutableStateOf("") }
    var rerouteRequest by remember { mutableIntStateOf(0) }
    var statusMessage by remember { mutableStateOf("VEXA MAP: определяем GPS...") }
    var northUp by rememberSaveable { mutableStateOf(false) }
    // Yellow mode is camera-only. Keep its zoom separate from the driving zoom.
    var destinationCamera by remember { mutableStateOf(false) }
    var destinationZoom by remember { mutableStateOf<Double?>(null) }
    var followDriver by remember(autoCenter) { mutableStateOf(autoCenter && !northUp) }
    var nativeTouchDown by remember { mutableStateOf(false) }
    var composeTouchDown by remember { mutableStateOf(false) }
    val mapTouchDown = nativeTouchDown || composeTouchDown
    var resumeFollowPending by remember { mutableStateOf(false) }
    var zoomFollowPending by remember { mutableStateOf(false) }
    // Shared with camera callbacks so a new button press can cancel a stale pinch.
    var gestureStartZoom by remember { mutableStateOf<Double?>(null) }
    var interactionRevision by remember { mutableIntStateOf(0) }
    var routePanelVisible by remember { mutableStateOf(true) }
    var mapHeightPx by remember { mutableIntStateOf(0) }
    var bottomOverlayHeightPx by remember { mutableIntStateOf(0) }
    var manualZoom by rememberSaveable { mutableStateOf<Double?>(null) }
    var compassBearing by remember { mutableStateOf(0.0) }
    val speedZoomRevision = SpeedZoom92.revision.intValue
    val speedZoomConfig = remember(context, speedZoomRevision) { SpeedZoom92.load(context) }
    var filteredZoomSpeed by remember { mutableStateOf<Double?>(null) }
    LaunchedEffect(rawGuidanceFix, gpsFresh) {
        filteredZoomSpeed = ru.vexa.offline.MapCamera92.filteredSpeed(filteredZoomSpeed, actualSpeed(rawGuidanceFix, gpsFresh)?.toDouble())
    }
    val guidanceZoom = ru.vexa.offline.MapCamera92.speedZoom(visual.standardZoom, filteredZoomSpeed ?: 0.0,
        speedZoomConfig.enabled, speedZoomConfig.start, speedZoomConfig.step, speedZoomConfig.percent, manualZoom)
    var mapDataMessage by remember { mutableStateOf("Проверяем наличие карт...") }
    // Network can disappear or return while navigation remains open.
    LaunchedEffect(context) {
        while (true) {
            val online = OfflineMapConnectivity.validatedInternet(context)
            if (online != hasInternet) hasInternet = online
            delay(10_000L)
        }
    }
    LaunchedEffect(recheck) {
        mapMode = OfflineMapMode.load(context)
        appearance = MapAppearance.load(context)
        availableOffline = withContext(Dispatchers.IO) { offlineSource.refresh() > 0 }
        hasInternet = OfflineMapConnectivity.validatedInternet(context)
    }
    LaunchedEffect(map, mapMode, perspective, availableOffline, hasInternet, recheck, night, economy, visual) {
        val active = map ?: return@LaunchedEffect
        try {
            if (effectiveSource == EffectiveMapSource.UNAVAILABLE) {
                active.setStyle(Style.Builder().fromJson(
                    """{"version":8,"sources":{},"layers":[{"id":"background","type":"background","paint":{"background-color":"${if (night) "#151D21" else "#E8EFE0"}"}}]}"""
                )) { styleVersion++ }
                mapDataMessage = "Нет интернета и офлайн-карты. Подключитесь к сети или установите регион."
            } else if (offlineSelected) {
                if (!availableOffline) {
                    active.setStyle(Style.Builder().fromJson(
                        """{"version":8,"sources":{},"layers":[{"id":"background","type":"background","paint":{"background-color":"${if (night) "#151D21" else "#E8EFE0"}"}}]}"""
                    )) { styleVersion++ }
                    mapDataMessage = "Скачайте совместимый MBTiles/PBF округ в настройках карт."
                } else {
                    val json = withContext(Dispatchers.IO) {
                        offlineSource.styleJson(offlineSource.start(), OfflineMapMode.preferredRegion(context), buildings3d = visual.buildings3d && !economy && perspective == DriverMapPerspective.THREE_D, night = night, economy = economy)
                    }
                    active.setStyle(Style.Builder().fromJson(json)) { style ->
                        applyComfortableMapTypography(style, night)
                        DriverPoiIcons.apply(context, style)
                        style.installEntranceDoorIcon(context, night)
                        style.applyVisual63(visual, night)
                        if (!economy) style.installCanopy96(context, night)
                        style.installBuildings97(night, visual.buildings3d && !economy && perspective == DriverMapPerspective.THREE_D)
                        loadedStyleInfo = "FIX71: офлайн, ${if (night) "ночь" else "день"}, ${if (economy) "экономичный" else "максимальный"}; " +
                            offlineSource.mapDescription(OfflineMapMode.preferredRegion(context))
                        android.util.Log.i("VexaMapStyle", loadedStyleInfo)
                        styleVersion++
                        if (location == null && previewLocation == null && activeOrder == null && !destinationCamera) {
                            offlineSource.regionCenter(OfflineMapMode.preferredRegion(context))?.let { (lat, lon, zoom) ->
                                active.animateCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder()
                                    .target(LatLng(lat, lon)).zoom(guidanceZoom)
                                    .tilt(customTilt).build()))
                            }
                        }
                        mapDataMessage = offlineSource.mapDescription(OfflineMapMode.preferredRegion(context)) + " Маршрут — при наличии дорожного графа."
                    }
                }
            } else {
                val styleUrl = "${BuildConfig.VEXA_MAP_BASE_URL}/style.json" +
                    "?theme=${if (night) "night" else "day"}&rev=71" +
                    if (visual.buildings3d && !economy && perspective == DriverMapPerspective.THREE_D) "&view=3d" else ""
                active.setStyle(styleUrl) { style ->
                    applyComfortableMapTypography(style, night)
                    DriverPoiIcons.apply(context, style)
                    style.installEntranceDoorIcon(context, night)
                    style.applyVisual63(visual, night)
                        if (!economy) style.installCanopy96(context, night)
                        style.installBuildings97(night, visual.buildings3d && !economy && perspective == DriverMapPerspective.THREE_D)
                    loadedStyleInfo = "FIX71: онлайн, адаптивные подписи дорог"
                    android.util.Log.i("VexaMapStyle", loadedStyleInfo)
                    styleVersion++
                    mapDataMessage = ""
                }
            }
        } catch (error: Exception) {
            mapDataMessage = "Ошибка карты: ${error.message}"
        }
    }
    // Read only visible cells, on IO, and never re-query for identical bounds.
    LaunchedEffect(map, styleVersion, offlineSelected, recheck) {
        val active = map ?: return@LaunchedEffect
        if (!offlineSelected) return@LaunchedEffect
        var lastKey: List<Int>? = null
        while (true) {
            val source = active.style?.takeIf { it.isFullyLoaded }?.getSourceAs<GeoJsonSource>("vexa-detail")
            if (source != null) {
                val bounds = active.projection.visibleRegion.latLngBounds
                val zoom = active.cameraPosition.zoom
                val key = if (zoom < 14.5) emptyList() else listOf(bounds.latitudeSouth, bounds.longitudeWest,
                    bounds.latitudeNorth, bounds.longitudeEast).map { kotlin.math.floor(it * 100).toInt() }
                if (key != lastKey) {
                    val region = OfflineMapMode.preferredRegion(context)
                    val json = if (key.isEmpty()) """{"type":"FeatureCollection","features":[]}""" else
                        withContext(Dispatchers.IO) {
                            offlineSource.detailGeoJson(region, bounds.latitudeSouth, bounds.longitudeWest,
                                bounds.latitudeNorth, bounds.longitudeEast)
                        }
                    active.style?.takeIf { it.isFullyLoaded }?.getSourceAs<GeoJsonSource>("vexa-detail")?.let { current ->
                        if (runCatching { current.setGeoJson(json) }.isSuccess) {
                            lastKey = key
                            android.util.Log.d("VexaMapDetails", "Visible features: ${JSONObject(json).optJSONArray("features")?.length() ?: 0}")
                        }
                    }
                }
            }
            delay(900L)
        }
    }
    LaunchedEffect(effectiveSource, map, styleVersion) {
        if (effectiveSource != EffectiveMapSource.ONLINE || map == null) return@LaunchedEffect
        mapDataMessage = try {
            withContext(Dispatchers.IO) {
                routeHttp.newCall(Request.Builder().url("${BuildConfig.VEXA_MAP_BASE_URL}/health").build())
                    .execute().use { response ->
                        if (!response.isSuccessful) "Сервис карт не отвечает" else {
                            val health = JSONObject(response.body?.string().orEmpty())
                            if (health.optBoolean("map_ready")) "" else "На сервере нет пакета MBTiles"
                        }
                    }
            }
        } catch (_: Exception) { "VEXA MAP недоступна — проверьте адрес сервера" }
    }
    var roadMatch by remember { mutableStateOf<RoadMatch?>(null) }
    var previousRoadEdgeId by remember { mutableStateOf<String?>(null) }
    var visualRoadMatch by remember { mutableStateOf<DriverRoadCursor.Match?>(null) }
    var visualMatchTime by remember { mutableLongStateOf(-1L) }
    var visualPreviousTime by remember { mutableLongStateOf(-1L) }
    var lockedRoad by remember { mutableStateOf<ru.vexa.offline.RoadEdge?>(null) }
    var lockedPoint by remember { mutableStateOf<NavPoint?>(null) }
    var lockedAt by remember { mutableLongStateOf(-1L) }
    var weakRoadPoint by remember { mutableStateOf<NavPoint?>(null) }
    var weakRoadTime by remember { mutableLongStateOf(-1L) }
    LaunchedEffect(location, rawGuidanceFix, offlineSelected, availableOffline) {
        val fix = location
        val raw = rawGuidanceFix
        if (!availableOffline || fix == null || raw == null ||
            raw.elapsedRealtimeNanos != fix.elapsedRealtimeNanos ||
            raw.provider != LocationManager.GPS_PROVIDER || !raw.hasAccuracy() || raw.accuracy > 75f) {
            roadMatch = null; previousRoadEdgeId = null
            visualRoadMatch = null; visualMatchTime = -1L; visualPreviousTime = -1L
            weakRoadPoint = null; weakRoadTime = -1L; lockedRoad = null; lockedPoint = null; lockedAt = -1L
            return@LaunchedEffect
        }
        if (raw.accuracy > 35f) {
            roadMatch = null; previousRoadEdgeId = null
            visualRoadMatch = null; visualMatchTime = -1L; visualPreviousTime = -1L
            weakRoadPoint = CameraControl76.weakRoadLock(NavPoint(raw.latitude, raw.longitude), raw.accuracy.toDouble(),
                lockedRoad, lockedPoint, (raw.elapsedRealtimeNanos - lockedAt) / 1e9,
                raw.takeIf { it.hasSpeed() }?.speed?.toDouble(), raw.takeIf { it.hasBearing() }?.bearing?.toDouble())
            weakRoadTime = raw.elapsedRealtimeNanos
            return@LaunchedEffect
        }
        weakRoadPoint = null; weakRoadTime = -1L
        val candidates = OfflineNavigation(context).nearbyRoadEdges(raw.latitude, raw.longitude, radiusMeters = 200.0, limit = 200)
        val previous = visualRoadMatch?.takeIf { raw.elapsedRealtimeNanos - visualPreviousTime in 1L..3_000_000_000L }
        val result = DriverRoadCursor.match(NavPoint(raw.latitude, raw.longitude), raw.accuracy.toDouble(),
            raw.takeIf { it.hasSpeed() }?.speed?.toDouble(),
            raw.takeIf { it.hasBearing() }?.bearing?.toDouble(),
            candidates.takeIf { it.size < 200 }.orEmpty(), previous, NavPoint(fix.latitude, fix.longitude))
        visualRoadMatch = result
        visualPreviousTime = raw.elapsedRealtimeNanos
        visualMatchTime = raw.elapsedRealtimeNanos
        // Keep the existing independent reroute confidence check. Display-only matching
        // never substitutes the measured position in route or trip calculations.
        roadMatch = if (offlineSelected && fix.accuracy <= 25f) RoadAwareMatcher.match(
            NavPoint(fix.latitude, fix.longitude), fix.accuracy.toDouble(), candidates,
            if (fix.hasBearing() && fix.hasSpeed() && fix.speed > 2f) fix.bearing.toDouble() else null,
            previousRoadEdgeId) else null
        if (roadMatch?.confident == true && roadMatch?.ambiguous == false) previousRoadEdgeId = roadMatch?.edgeId
        val lock = if (raw.accuracy <= 25f && candidates.size < 200) RoadAwareMatcher.match(
            NavPoint(raw.latitude, raw.longitude), raw.accuracy.toDouble(), candidates,
            fix.takeIf { it.hasBearing() && it.hasSpeed() && it.speed > 2f }?.bearing?.toDouble(), lockedRoad?.id) else null
        if (lock?.confident == true && !lock.ambiguous) {
            lockedRoad = candidates.firstOrNull { it.id == lock.edgeId }
            lockedPoint = lock.projection.point
            lockedAt = raw.elapsedRealtimeNanos
        } else if (raw.accuracy <= 25f) { lockedRoad = null; lockedPoint = null; lockedAt = -1L }
    }
    val routeStore = remember(context) { DriverRouteStore90(context) }
    val restoredManual = remember(routeStore) { routeStore.loadManual() }
    var routeMessage by remember { mutableStateOf("") }
    var routeLine by remember { mutableStateOf<List<DriverPoint>>(emptyList()) }
    var manualTarget by remember { mutableStateOf(restoredManual?.target?.let { DriverPoint(it.latitude, it.longitude) }) }
    var navigator by remember(context) { mutableStateOf(DriverNavigator.load(context)) }
    DisposableEffect(context) {
        val prefs = context.getSharedPreferences("vexa_navigator", Context.MODE_PRIVATE)
        val listener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, key ->
            if (key == "choice") navigator = DriverNavigator.load(context)
        }
        prefs.registerOnSharedPreferenceChangeListener(listener)
        onDispose { prefs.unregisterOnSharedPreferenceChangeListener(listener) }
    }
    var navigatorError by remember { mutableStateOf<DriverNavigator?>(null) }

    var manualLine by remember { mutableStateOf(restoredManual?.line?.map { DriverPoint(it.latitude, it.longitude) }.orEmpty()) }
    var manualStatus by remember { mutableStateOf(if (restoredManual?.line?.isNotEmpty() == true) "Маршрут восстановлен" else "") }
    var manualRoute by remember { mutableStateOf(restoredManual?.offlineRoute) }
    var manualRequest by remember { mutableIntStateOf(0) }
    var alternativeRequest by remember { mutableIntStateOf(0) }
    var alternativeBusy by remember { mutableStateOf(false) }
    var alternatives by remember { mutableStateOf<List<OfflineRoute>>(emptyList()) }
    var alternativeStatus by remember { mutableStateOf("") }
    var manualRouting by remember { mutableStateOf(false) }
    var manualFollowing by remember { mutableStateOf(restoredManual?.following == true) }
    fun persistManual() {
        val target = manualTarget
        if (target == null) routeStore.clearManual()
        else routeStore.saveManual(StoredManualRoute90(NavPoint(target.latitude, target.longitude),
            manualLine.map { NavPoint(it.latitude, it.longitude) }, manualFollowing, manualRoute))
    }
    val orderActive = activeOrder != null
    // Keep an offline preview visible before the server confirms the active order list.
    val pendingOrder = remember(routeStore, orderActive, ordersConfirmed) {
        if (!orderActive && !ordersConfirmed) routeStore.loadCachedOrder() else null
    }
    val pendingTarget = pendingOrder?.target?.let { DriverPoint(it.latitude, it.longitude) }
    val pendingLine = remember(pendingOrder) { pendingOrder?.line?.map { DriverPoint(it.latitude, it.longitude) }.orEmpty() }
    val manualBlocked = orderActive || pendingOrder != null
    LaunchedEffect(Unit) {
        if (manualFollowing && !manualBlocked) { northUp = false; followDriver = true }
    }
    val followingRoute = orderActive || pendingOrder != null || manualFollowing
    val guidanceCallback by rememberUpdatedState(onGuidanceChanged)
    LaunchedEffect(followingRoute) { guidanceCallback(followingRoute) }
    DisposableEffect(Unit) { onDispose { guidanceCallback(false) } }
    // FIX92: speed zoom only while following, manual zoom takes priority.
    var recenterRequest by remember { mutableIntStateOf(0) }
    var appliedRecenterRequest by remember { mutableIntStateOf(0) }
    // Restart both inactivity timers only on user interaction, not on GPS updates.
    LaunchedEffect(followingRoute, mapTouchDown, interactionRevision) {
        routePanelVisible = true
        if (followingRoute && !mapTouchDown) { delay(5000L); routePanelVisible = false }
    }
    LaunchedEffect(mapTouchDown, interactionRevision, resumeFollowPending, zoomFollowPending, followingRoute, destinationCamera) {
        if (destinationCamera || mapTouchDown || !resumeFollowPending) return@LaunchedEffect
        lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            delay(CameraControl87.resumeDelayMs(zoomFollowPending))
            if (!destinationCamera && !mapTouchDown && resumeFollowPending) {
                resumeFollowPending = false; zoomFollowPending = false
                northUp = false
                followDriver = true
                recenterRequest++
            }
        }
    }
    val manualGate = remember { RerouteGate() }
    var lastManualFixMs by remember { mutableLongStateOf(-1L) }
    var manualDiagnostic by remember { mutableStateOf("") }
    val markerRevision = DriverMarkerStyle.revision.intValue
    val markerChoice = remember(context, perspective, markerRevision) { DriverMarkerStyle.load(context, perspective) }
    var cameraBearing by remember { mutableStateOf(0.0) }
    var cameraPitch by remember { mutableStateOf(0.0) }
    var streetCameraIdle by remember { mutableIntStateOf(0) }
    // An assigned order takes precedence without destroying a saved independent route.
    LaunchedEffect(orderActive) { if (orderActive) { alternatives = emptyList(); alternativeRequest = 0; alternativeStatus = "" } }
    LaunchedEffect(routeLine) { rerouteGate.reset(); rerouteMessage = "" }
    LaunchedEffect(location, routeLine, roadMatch, offlineSelected) {
        if (!orderActive || !gpsFresh || routeLine.size < 2) return@LaunchedEffect
        val fix = location ?: return@LaunchedEffect
        val deviation = RouteMatcher.project(
            NavPoint(fix.latitude, fix.longitude),
            routeLine.map { NavPoint(it.latitude, it.longitude) }
        )?.deviationMeters ?: return@LaunchedEffect
        // Offline: a graph-backed confident match is mandatory before automatic reroute.
        // If graph data are absent or multiple roads are indistinguishable, stay conservative.
        val trustworthy = fix.hasAccuracy() && fix.accuracy <= 25f &&
            (!offlineSelected || (roadMatch?.confident == true && roadMatch?.ambiguous == false))
        if (rerouteGate.observe(deviation, fix.elapsedRealtimeNanos / 1_000_000L, trustworthy)) {
            rerouteMessage = "Перестраиваем маршрут…"
            rerouteRequest++
        } else if (deviation < 20.0) rerouteMessage = ""
    }
    var permission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        )
    }
    val requestPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { grants ->
        permission = grants.values.any { it }
    }

    var objectInfo by remember { mutableStateOf<Pair<String, String>?>(null) }
    var objectPoint by remember { mutableStateOf<DriverPoint?>(null) }
    LaunchedEffect(manualBlocked, manualFollowing, styleVersion) { objectInfo = null }
    var searchOpen by remember { mutableStateOf(false) }
    val searchKeyboard = LocalSoftwareKeyboardController.current
    var searchText by remember { mutableStateOf("") }
    var submittedQuery by remember { mutableStateOf("") }
    var searchRevision by remember { mutableIntStateOf(0) }
    var searchBusy by remember { mutableStateOf(false) }
    var searchStatus by remember { mutableStateOf("") }
    var voiceStatus by remember { mutableStateOf("") }
    var searchResults by remember { mutableStateOf<List<DriverAddressResult>>(emptyList()) }
    var voiceListening by remember { mutableStateOf(false) }
    var voiceRecognizer by remember { mutableStateOf<SpeechRecognizer?>(null) }
    fun stopVoice() {
        val recognizer = voiceRecognizer
        voiceRecognizer = null
        voiceListening = false
        runCatching { recognizer?.cancel() }
        runCatching { recognizer?.destroy() }
    }
    var voiceFinishing by remember { mutableStateOf(false) }
    val canVoice by rememberUpdatedState(!manualBlocked && !manualFollowing)
    fun startVoice(localFallback: Boolean = false) {
        if (voiceListening || !canVoice) return
        searchOpen = true
        voiceStatus = "Подключение микрофона…"
        searchResults = emptyList()
        submittedQuery = ""
        searchStatus = ""
        searchText = ""
        voiceFinishing = false
        stopVoice()
        val localAvailable = Build.VERSION.SDK_INT >= 31 &&
            runCatching { SpeechRecognizer.isOnDeviceRecognitionAvailable(context) }.getOrDefault(false)
        val defaultAvailable = runCatching { SpeechRecognizer.isRecognitionAvailable(context) }.getOrDefault(false)
        val useLocal = localFallback || !defaultAvailable
        try {
            val recognizer = if (useLocal && localAvailable && Build.VERSION.SDK_INT >= 31) {
                SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
            } else {
                if (!defaultAvailable) error("Speech service unavailable")
                SpeechRecognizer.createSpeechRecognizer(context)
            }
            voiceRecognizer = recognizer
            recognizer.setRecognitionListener(object : RecognitionListener {
                override fun onReadyForSpeech(params: Bundle?) {
                    if (voiceRecognizer === recognizer && !voiceFinishing) voiceStatus = "Говорите адрес…"
                }
                override fun onBeginningOfSpeech() {
                    if (voiceRecognizer === recognizer && !voiceFinishing) voiceStatus = "Слушаю…"
                }
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {
                    if (voiceRecognizer === recognizer) { voiceFinishing = true; voiceStatus = "Распознаю…" }
                }
                override fun onPartialResults(partialResults: Bundle?) {
                    if (voiceRecognizer !== recognizer) return
                    partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        ?.firstOrNull()?.trim()?.take(200)?.takeIf { it.isNotBlank() }?.let { searchText = it }
                }
                override fun onEvent(eventType: Int, params: Bundle?) {}
                override fun onError(error: Int) {
                    if (voiceRecognizer !== recognizer) return
                    android.util.Log.w("VexaVoice", "Speech error=$error local=$useLocal")
                    val retry = !useLocal && localAvailable && !voiceFinishing && canVoice && error in setOf(1, 2, 4, 5, 8, 11, 12, 13)
                    stopVoice()
                    voiceFinishing = false
                    if (retry) { startVoice(true); return }
                    voiceStatus = when (error) {
                        3 -> "Ошибка микрофона"
                        6, 7 -> "Не расслышал. Повторите"
                        9 -> "Нет доступа к микрофону"
                        12, 13 -> "Русская речь недоступна"
                        1, 2 -> "Нет связи с речевым сервисом"
                        else -> "Ошибка распознавания ($error)"
                    }
                }
                override fun onResults(results: Bundle?) {
                    if (voiceRecognizer !== recognizer) return
                    val text = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        ?.firstOrNull()?.trim().orEmpty().take(200)
                    stopVoice()
                    voiceFinishing = false
                    if (text.length >= 2) {
                        voiceStatus = ""
                        searchText = text
                        submittedQuery = text
                        searchRevision++
                    } else voiceStatus = "Не расслышал. Повторите"
                }
            })
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU")
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                // Let the recognizer choose its supported online/offline mode.
            }
            voiceListening = true
            recognizer.startListening(intent)
        } catch (error: Exception) {
            android.util.Log.w("VexaVoice", "Cannot start recognition", error)
            stopVoice()
            if (!useLocal && localAvailable && canVoice) startVoice(true)
            else voiceStatus = "Речевой сервис недоступен"
        }
    }
    val voicePermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted && canVoice) startVoice()
        else if (canVoice) {
            voiceStatus = "Нет доступа к микрофону. Выберите точку на карте."
            searchOpen = true
        }
    }
    fun launchVoiceSearch() {
        if (voiceListening) {
            if (!voiceFinishing) {
                voiceFinishing = true
                voiceStatus = "Распознаю…"
                runCatching { voiceRecognizer?.stopListening() }.onFailure { stopVoice(); voiceFinishing = false }
            } else { stopVoice(); voiceFinishing = false; voiceStatus = "" }
            return
        }
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) startVoice()
        else voicePermission.launch(Manifest.permission.RECORD_AUDIO)
    }
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) stopVoice()
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer); stopVoice() }
    }
    LaunchedEffect(voiceListening, voiceFinishing, voiceRecognizer) {
        if (voiceListening) {
            delay(if (voiceFinishing) 5000L else 20000L)
            stopVoice()
            voiceFinishing = false
            if (canVoice) { voiceStatus = "Повторите голосовой поиск"; searchOpen = true }
        }
    }
    LaunchedEffect(manualBlocked, manualFollowing) {
        if (manualBlocked || manualFollowing) { stopVoice(); if (searchOpen) searchKeyboard?.hide(); searchOpen = false }
    }
    LaunchedEffect(searchOpen, searchText, voiceListening, voiceFinishing) {
        if (searchOpen && !voiceListening && !voiceFinishing) {
            delay(450)
            if (searchText.trim().length >= 2 && submittedQuery != searchText.trim()) submittedQuery = searchText.trim()
        }
    }
    LaunchedEffect(searchOpen, submittedQuery, searchRevision, mapMode, offlineSelected) {
        if (!searchOpen || submittedQuery.length < 2) { searchBusy = false; return@LaunchedEffect }
        searchBusy = true
        searchResults = emptyList()
        searchStatus = "Поиск…"
        try {
            val local = offlineSelected || mapMode == OfflineMapMode.OFFLINE ||
                (mapMode == OfflineMapMode.AUTO && !hasInternet)
            searchResults = try {
                searchDriverAddress(context, submittedQuery, local)
            } catch (error: kotlinx.coroutines.CancellationException) { throw error }
            catch (error: Exception) {
                if (local || mapMode != OfflineMapMode.AUTO) throw error
                searchDriverAddress(context, submittedQuery, true)
            }
            searchStatus = if (searchResults.isEmpty()) "Ничего не найдено. Уточните адрес." else "Выберите место"
        } catch (error: kotlinx.coroutines.CancellationException) { throw error }
        catch (error: Exception) { searchStatus = "Поиск недоступен: ${error.message.orEmpty().take(100)}" }
        finally { searchBusy = false }
    }
    fun selectManualDestination(point: DriverPoint) {
        if (manualBlocked) return
        objectInfo = null
        resumeFollowPending = false; zoomFollowPending = false
        manualTarget = point
        alternatives = emptyList(); alternativeRequest = 0; alternativeStatus = ""
        manualFollowing = false
        manualGate.reset()
        lastManualFixMs = -1L
        manualRoute = null
        manualLine = emptyList()
        manualDiagnostic = ""
        manualStatus = "Определяем маршрут…"
        persistManual()
        manualRequest++
        if (!permission) requestPermission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
    }

    val destinationHoldAction by rememberUpdatedState<(PointF) -> Unit>({ screenPoint ->
        if (!manualBlocked && !manualFollowing) {
            map?.projection?.fromScreenLocation(screenPoint)?.let { point ->
                selectManualDestination(DriverPoint(point.latitude, point.longitude))
            }
        }
    })
    val objectTapAction by rememberUpdatedState<(PointF) -> Unit>({ screenPoint ->
        val active = map
        val style = active?.style
        objectInfo = null
        if (active != null && style != null && style.isFullyLoaded && !manualBlocked && !manualFollowing && !searchOpen) {
            val groups = listOf(
                listOf("vexa-hd-symbols", "vexa-hd-symbols-16", "vexa-hd-symbols-17", "vexa-entrance-door", "vexa-entrance-labels", "entrance-points", "entrances-points", "entrance-labels", "entrances-labels", "vexa-detail-points", "vexa-detail-labels", "poi-points", "poi-labels"),
                listOf("house-numbers", "buildings-flat", "buildings-3d"),
                listOf("street-labels", "street-labels-local", "roads", "roads-bridge", "roads-tunnel", "vexa-yard-roads", "vexa-parking-outline", "park-fill", "park-labels", "water-labels", "place-labels")
            )
            for (group in groups) {
                val ids = group.filter { style.getLayer(it) != null }
                if (ids.isEmpty()) continue
                val features = runCatching { active.queryRenderedFeatures(screenPoint, *ids.toTypedArray()) }.getOrDefault(emptyList())
                for (feature in features) {
                    fun field(vararg keys: String): String = keys.asSequence().mapNotNull { key ->
                        runCatching { feature.getProperty(key)?.takeIf { it.isJsonPrimitive }?.asString }.getOrNull()
                    }.firstOrNull { it.isNotBlank() }?.take(160).orEmpty()
                    val kind = field("kind", "class", "amenity", "shop", "subclass")
                    val name = field("label", "name:ru", "name", "name:latin")
                    val house = field("addr:housenumber", "housenumber")
                    val street = field("addr:street")
                    val ref = field("entrance_number", "ref")
                    val category = when (kind) {
                        "traffic_signal" -> "Светофор"
                        "speed_camera", "camera" -> "Камера контроля"
                        "railway" -> "Железнодорожный переезд"
                        "crossing" -> "Пешеходный переход"
                        "bump" -> "Искусственная неровность"
                        "entrance" -> "Подъезд / вход"
                        "shop", "supermarket", "convenience" -> "Магазин"
                        "health", "pharmacy", "hospital", "clinic" -> "Медицина"
                        "parking", "parking_area" -> "Парковка"
                        "barrier" -> "Ограничение проезда"
                        "yard", "service" -> "Дворовой проезд"
                        "primary", "secondary", "tertiary", "minor", "residential", "unclassified", "motorway", "trunk" -> "Дорога"
                        "park" -> "Парк"
                        else -> if (group === groups[1]) "Здание" else "Объект карты"
                    }
                    val address = listOf(street, house).filter { it.isNotBlank() }.joinToString(", ")
                    val title = name.ifBlank { if (address.isNotBlank()) address else if (kind == "entrance" && ref.isNotBlank()) "Вход $ref" else category }
                    val access = field("access")
                    val accessText = when (access) { "private" -> "Частный доступ"; "no" -> "Проезд запрещён"; "destination" -> "Доступ к объектам"; else -> "" }
                    val extra = listOf(field("opening_hours").takeIf { it.isNotBlank() }?.let { "Часы: $it" }.orEmpty(), field("maxspeed").takeIf { it.isNotBlank() }?.let { "Лимит: $it" }.orEmpty(), field("capacity").takeIf { it.isNotBlank() }?.let { "Мест: $it" }.orEmpty()).filter { it.isNotBlank() }.joinToString(" · ")
                    val detail = listOf(extra, category.takeIf { it != title }.orEmpty(), address.takeIf { it != title }.orEmpty(), accessText).filter { it.isNotBlank() }.distinct().joinToString(" · ")
                    val target = active.projection.fromScreenLocation(screenPoint).let { DriverPoint(it.latitude, it.longitude) }
                    objectPoint = target
                    objectInfo = title to detail
                    break
                }
                if (objectInfo != null) break
            }
        }
    })
    DisposableEffect(map, mapView, manualBlocked, manualFollowing) {
        val active = map
        mapView.cancelDestinationHold()
        mapView.onDestinationHold = if (active != null && !manualBlocked && !manualFollowing)
            { point: PointF -> destinationHoldAction(point) } else null
        mapView.onObjectTap = if (active != null && !manualBlocked && !manualFollowing) { point: PointF -> objectTapAction(point) } else null
        val moving = MapLibreMap.OnCameraMoveListener {
            compassBearing = active?.cameraPosition?.bearing ?: 0.0
        }
        val idle = MapLibreMap.OnCameraIdleListener {
            val z = active?.cameraPosition?.zoom
            val start = gestureStartZoom
            val tiltStart = gestureStartTilt
            gestureStartZoom = null
            gestureStartTilt = null
            val actualTilt = active?.cameraPosition?.tilt
            if (tiltStart != null && actualTilt != null && CameraTilt90.changed(tiltStart, actualTilt)) {
                saveTilt(actualTilt)
                if (customTilt > 1.0 && perspective != DriverMapPerspective.THREE_D) {
                    perspective = DriverMapPerspective.THREE_D
                    DriverMapPreference.save(context, perspective)
                }
            }
            if (start != null && z != null && CameraControl87.zoomChanged(start, z)) {
                if (destinationCamera) {
                    destinationZoom = CameraControl76.zoom(z)
                    resumeFollowPending = false; zoomFollowPending = false
                } else {
                    manualZoom = CameraControl76.zoom(z)
                    followDriver = false
                    zoomFollowPending = true
                    resumeFollowPending = true
                    interactionRevision++
                }
            }
            compassBearing = active?.cameraPosition?.bearing ?: 0.0
            cameraBearing = active?.cameraPosition?.bearing ?: 0.0
            cameraPitch = active?.cameraPosition?.tilt ?: 0.0
            streetCameraIdle++
        }
        // Stop automatic camera motion before MapLibre processes the touch.
        mapView.onManualTouch = { down ->
            nativeTouchDown = down
            interactionRevision++
            if (down) {
                gestureStartTilt = active?.cameraPosition?.tilt
                if (!destinationCamera && (followDriver || (followingRoute && !northUp))) resumeFollowPending = true
                if (destinationCamera) active?.cancelTransitions()
                if (followDriver) {
                    followDriver = false
                    appliedRecenterRequest = recenterRequest
                    active?.cancelTransitions()
                }
            }
        }
        val gesture = MapLibreMap.OnCameraMoveStartedListener { reason ->
            if (reason == MapLibreMap.OnCameraMoveStartedListener.REASON_API_GESTURE) {
                if (gestureStartZoom == null) {
                    gestureStartZoom = active?.cameraPosition?.zoom
                    if (gestureStartTilt == null) gestureStartTilt = active?.cameraPosition?.tilt
                    // A fresh pan uses 15 seconds unless idle confirms a zoom gesture.
                    zoomFollowPending = false
                }
                if (!destinationCamera && (followDriver || (followingRoute && !northUp))) resumeFollowPending = true
                interactionRevision++
                followDriver = false
                appliedRecenterRequest = recenterRequest
            }
        }
        active?.addOnCameraMoveListener(moving)
        active?.addOnCameraIdleListener(idle)
        active?.addOnCameraMoveStartedListener(gesture)
        onDispose {
            gestureStartZoom = null
            gestureStartTilt = null
            mapView.cancelDestinationHold()
            mapView.onDestinationHold = null
            mapView.onObjectTap = null
            mapView.onManualTouch = null
            active?.removeOnCameraMoveListener(moving)
            active?.removeOnCameraIdleListener(idle)
            active?.removeOnCameraMoveStartedListener(gesture)
        }
    }
    // React to a usable fix, not merely the existence/provider of a Location object.
    // Never use cached/approximate display-only positions to start navigation.
    val manualFix = listOfNotNull(rawGuidanceFix, location).firstOrNull { fix ->
        gpsFresh && DriverPositionFix.valid(fix) && fix.accuracy <= DriverGpsQuality.ROUTE_ACCURACY_M &&
            (!manualFollowing || fix.provider == LocationManager.GPS_PROVIDER)
    }
    val manualFixReady = manualFix != null
    LaunchedEffect(manualTarget, manualFixReady, effectiveSource, manualBlocked, manualRequest) {
        val target = manualTarget ?: run { manualRouting = false; return@LaunchedEffect }
        if (manualBlocked) { manualRouting = false; return@LaunchedEffect }
        if (effectiveSource == EffectiveMapSource.UNAVAILABLE) {
            manualRouting = false
            manualStatus = "Карта недоступна · проверьте режим и установленный пакет"
            return@LaunchedEffect
        }
        val fix = manualFix
        if (fix == null) {
            manualRouting = false
            manualStatus = "Ожидаем точную позицию GPS (до 75 м)"
            android.util.Log.i("VexaDriverRoute", "manual: waiting for usable fix")
            return@LaunchedEffect
        }
        val rebuilding = manualLine.size > 1
        // Keep a restored preview intact; an active route can refresh from a fresh GPS fix.
        if (rebuilding && !manualFollowing && manualRequest == 0 && (!offlineSelected || manualRoute != null)) return@LaunchedEffect
        alternatives = emptyList(); alternativeRequest = 0; alternativeStatus = ""
        manualRouting = true
        manualDiagnostic = ""
        manualStatus = if (rebuilding) "Перестраиваем маршрут…" else "Строим маршрут…"
        try {
            val start = DriverPoint(fix.latitude, fix.longitude)
            val calculated = if (offlineSelected) {
                val navigation = OfflineNavigation(context)
                DriverRouteRecovery.calculate { nearest ->
                    android.util.Log.i("VexaDriverRoute", "manual: offline nearest=$nearest")
                    navigation.route(start.latitude, start.longitude, target.latitude, target.longitude,
                        allowNearestDestination = nearest)
                }
            } else null
            val points = if (offlineSelected) requireNotNull(calculated).points.map { DriverPoint(it.latitude, it.longitude) }
                else fetchDriverRoute(start, target)
            if (points.size < 2 && !(offlineSelected && points.size == 1 && calculated != null))
                throw IllegalStateException("Нет дорожного маршрута")
            if (kotlinx.coroutines.currentCoroutineContext()[kotlinx.coroutines.Job]?.isActive == false)
                throw kotlinx.coroutines.CancellationException("Route request cancelled")
            if (manualTarget != target) return@LaunchedEffect
            manualRoute = calculated
            manualLine = points
            android.util.Log.i("VexaDriverRoute", "manual: route ready, points=${points.size}")
            manualStatus = when {
                points.size == 1 -> "Уже у ближайшей дороги"
                (manualRoute?.endSnapMeters ?: 0.0) > 15.0 -> "Маршрут до ближайшей дороги"
                else -> "Маршрут готов"
            }
            if (points.size == 1) manualFollowing = false
            persistManual()
        } catch (e: Exception) {
            if (e is kotlinx.coroutines.CancellationException) throw e
            // A failed refresh never erases a saved route or its navigation intent.
            if (!rebuilding) { manualRoute = null }
            manualDiagnostic = e.message.orEmpty().ifBlank { e.javaClass.simpleName }
            android.util.Log.w("VexaDriverRoute", "manual: failed ${e.javaClass.simpleName}")
            manualStatus = if (offlineSelected) {
                if (manualDiagnostic.startsWith("Ошибка чтения графа")) "Ошибка чтения графа · подробнее"
                else manualDiagnostic.take(150).ifBlank { "Ошибка офлайн-маршрута" }
            } else "Сервис маршрутов недоступен"
            if (rebuilding) manualStatus = "Не удалось перестроить · повторим при отклонении"
        } finally { manualRouting = false }
    }

    LaunchedEffect(alternativeRequest, manualTarget, manualRequest, manualFollowing, manualBlocked, offlineSelected) {
        if (alternativeRequest == 0 || manualFollowing || manualBlocked || !offlineSelected || manualRouting) return@LaunchedEffect
        val target = manualTarget ?: return@LaunchedEffect
        val base = manualRoute ?: return@LaunchedEffect
        val fix = rawGuidanceFix ?: return@LaunchedEffect
        if (!fix.hasAccuracy() || fix.accuracy > 75f || (SystemClock.elapsedRealtimeNanos() - fix.elapsedRealtimeNanos) !in 0L..15_000_000_000L) return@LaunchedEffect
        alternativeBusy = true
        alternativeStatus = "Ищем варианты…"
        try {
            val arcs = base.points.zipWithNext().filter { (a,b) -> a.id > 0 && b.id > 0 }.map { (a,b) -> a.id to b.id }
            val candidates = mutableListOf<OfflineRoute>()
            if (arcs.size >= 4) for (fraction in listOf(0.4, 0.7)) {
                val arc = arcs[(arcs.lastIndex * fraction).toInt()]
                val candidate = try {
                    val navigation = OfflineNavigation(context)
                    DriverRouteRecovery.calculate { nearest ->
                        navigation.route(fix.latitude, fix.longitude, target.latitude, target.longitude,
                            allowNearestDestination = nearest, excludedArc = arc)
                    }
                }
                catch (cancel: kotlinx.coroutines.CancellationException) { throw cancel }
                catch (_: Exception) { null }
                if (candidate != null && candidate.sourceRegion == base.sourceRegion && candidate.points.size > 1 && candidate.endSnapMeters <= base.endSnapMeters + 15 &&
                    candidate.startSnapMeters <= base.startSnapMeters + 30 && candidate.seconds <= base.seconds * 1.8 &&
                    candidate.points != base.points && candidates.none { it.points == candidate.points }) candidates.add(candidate)
            }
            alternatives = candidates
            alternativeStatus = if (candidates.isEmpty()) "Других путей не найдено" else ""
        } finally { alternativeBusy = false }
    }

    val guidance = remember(manualLine, manualFollowing) { DriverGuidance(manualLine.map { NavPoint(it.latitude, it.longitude) }) }
    var guidanceSample by remember(guidance) { mutableStateOf<DriverGuidance.Sample?>(null) }
    val manualProgress = guidanceSample?.takeIf { it.onRoute && gpsFresh && !manualRouting }
    LaunchedEffect(rawGuidanceFix, gpsFresh, manualFollowing, guidance, manualBlocked, offlineSelected, manualRouting) {
        if (!manualFollowing || manualBlocked || !offlineSelected || manualRouting) return@LaunchedEffect
        if (!gpsFresh) { guidanceSample = null; manualGate.reset(); return@LaunchedEffect }
        val fix = rawGuidanceFix ?: return@LaunchedEffect
        if (fix.provider != LocationManager.GPS_PROVIDER || !fix.hasAccuracy() || fix.accuracy > 25f ||
            (SystemClock.elapsedRealtimeNanos() - fix.elapsedRealtimeNanos) !in 0L..5_000_000_000L) {
            guidanceSample = null
            manualGate.reset()
            return@LaunchedEffect
        }
        val fixMs = fix.elapsedRealtimeNanos / 1_000_000L
        val sample = guidance.update(NavPoint(fix.latitude, fix.longitude), fix.accuracy.toDouble(), fixMs,
            if (fix.hasSpeed()) fix.speed.toDouble() else null,
            if (fix.hasBearing()) fix.bearing.toDouble() else null) ?: return@LaunchedEffect
        guidanceSample = sample
        if (fixMs <= lastManualFixMs) return@LaunchedEffect
        lastManualFixMs = fixMs
        if (sample.atDestination) {
            manualFollowing = false
            persistManual()
            manualStatus = if ((manualRoute?.endSnapMeters ?: 0.0) > 15.0) "Достигнута ближайшая дорога · тест" else "Прибытие · тест"
            return@LaunchedEffect
        }
        val moving = fix.hasSpeed() && fix.speed > 2f
        val opposite = moving && fix.speed >= 3f && fix.hasBearing() && sample.onRoute &&
            (!fix.hasBearingAccuracy() || fix.bearingAccuracyDegrees <= 35f) &&
            guidance.oppositeCourse(sample, fix.bearing.toDouble())
        if (manualGate.observe(if (opposite) 36.0 else sample.deviation, fixMs,
                moving && (opposite || sample.deviation > fix.accuracy * 1.5))) {
            manualStatus = "Перестраиваем маршрут…"
            manualRouting = true
            manualRequest++
        }
    }

    DisposableEffect(lifecycleOwner, mapView) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> mapView.onStart()
                Lifecycle.Event.ON_RESUME -> { mapView.onResume(); recheck++; interactionRevision++ }
                Lifecycle.Event.ON_PAUSE -> { nativeTouchDown = false; composeTouchDown = false; interactionRevision++; mapView.cancelDestinationHold(); mapView.onPause() }
                Lifecycle.Event.ON_STOP -> mapView.onStop()
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        if (lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) mapView.onStart()
        if (lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) mapView.onResume()
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer); map = null; mapView.onDestroy(); offlineSource.close() }
    }

    LaunchedEffect(mapView) {
        mapView.getMapAsync { ready ->
            ready.cameraPosition = CameraPosition.Builder().target(LatLng(54.98, 37.23))
                .zoom(guidanceZoom).tilt(customTilt).build()
            map = ready
        }
    }

    // Tilt is independent from compass orientation in both 2D and 3D.
    LaunchedEffect(map, perspective, northUp, destinationCamera, customTilt) {
        val active = map ?: return@LaunchedEffect
        active.uiSettings.isTiltGesturesEnabled = true
        active.uiSettings.isRotateGesturesEnabled = !northUp && !destinationCamera
        active.setMaxPitchPreference(60.0)
        if (destinationCamera || followDriver || mapTouchDown) return@LaunchedEffect
        val previous = active.cameraPosition
        active.animateCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder()
            .target(previous.target).zoom(previous.zoom)
            .tilt(customTilt)
            .bearing(if (northUp) 0.0 else previous.bearing).build()))
    }

    // Visible map only: independent from authenticated dispatch reporting.
    var gpsActive by remember { mutableStateOf(lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) }
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_START || event == Lifecycle.Event.ON_RESUME) gpsActive = true
            if (event == Lifecycle.Event.ON_STOP) gpsActive = false
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }
    var finePermission by remember { mutableStateOf(false) }
    var providers by remember { mutableStateOf<List<String>>(emptyList()) }
    LaunchedEffect(gpsActive, permission) {
        if (!gpsActive) return@LaunchedEffect
        while (true) {
            finePermission = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
            val coarse = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
            permission = finePermission || coarse
            providers = listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
                .filter { (it != LocationManager.GPS_PROVIDER || finePermission) && permission &&
                    runCatching { locationManager.isProviderEnabled(it) }.getOrDefault(false) }
            delay(1000L)
        }
    }
    DisposableEffect(gpsActive, permission, finePermission, providers) {
        val recentHint = (rawGuidanceFix ?: previewLocation)?.takeIf { DriverPositionFix.valid(it, 30_000L) }
        val retainedFix = rawGuidanceFix?.takeIf { gpsActive && finePermission && it.provider in providers && DriverPositionFix.valid(it) }
        if (retainedFix == null) {
            location = null
            rawGuidanceFix = null
            previewLocation = if (gpsActive && permission) recentHint?.let { Location(it).apply { removeBearing(); removeSpeed() } } else null
            gpsFresh = false
        }
        val smoother = GpsSmoother()
        retainedFix?.let { smoother.update(NavFix(NavPoint(it.latitude, it.longitude), it.accuracy.toDouble(), it.elapsedRealtimeNanos / 1_000_000L)) }
        var lastAccepted: Location? = retainedFix
        var lastHeading: Float? = location?.takeIf { it.hasBearing() }?.bearing
        val listener = object : LocationListener {
            override fun onLocationChanged(newLocation: Location) {
                if (!DriverPositionFix.valid(newLocation)) return
                val old = lastAccepted
                val oldAge = old?.let { DriverPositionFix.age(it) } ?: Long.MAX_VALUE
                if (!DriverPositionFix.accept(newLocation, old)) return
                // Approximate network location helps locate the map, never starts a route.
                if (!finePermission || newLocation.accuracy > DriverGpsQuality.ROUTE_ACCURACY_M) {
                    if (location == null) {
                        val previous = previewLocation
                        if (DriverPositionFix.accept(newLocation, previous)) {
                            previewLocation = Location(newLocation).apply { removeBearing(); removeSpeed() }
                        }
                    }
                    return
                }
                if (oldAge > DriverGpsQuality.LIVE_MS || (old != null && old.provider != newLocation.provider && newLocation.accuracy <= 35f)) { smoother.reset(); lastHeading = null }
                val result = smoother.update(NavFix(NavPoint(newLocation.latitude, newLocation.longitude),
                    newLocation.accuracy.toDouble(), newLocation.elapsedRealtimeNanos / 1_000_000L))
                val point = result.point
                if (!result.accepted || point == null) return
                if (newLocation.hasBearing() && newLocation.hasSpeed() && newLocation.speed >= 1.5f && newLocation.accuracy <= 35f) {
                    lastHeading = lastHeading?.let { CameraMotion.bearing(it.toDouble(), newLocation.bearing.toDouble(), 0.55).toFloat() }
                        ?: newLocation.bearing
                }
                lastAccepted = Location(newLocation)
                rawGuidanceFix = Location(newLocation)
                location = Location(newLocation).apply {
                    latitude = point.latitude; longitude = point.longitude
                    val heading = lastHeading
                    if (heading == null) removeBearing() else bearing = heading
                }
                previewLocation = null
                gpsFresh = true
            }
            override fun onStatusChanged(p: String?, s: Int, extras: Bundle?) = Unit
            override fun onProviderEnabled(p: String) = Unit
            override fun onProviderDisabled(p: String) = Unit
        }
        if (gpsActive && permission) {
            val now = SystemClock.elapsedRealtimeNanos()
            // Recent cache is a visual hint only, not a current driving fix.
            if (retainedFix == null) previewLocation = (providers.mapNotNull { provider ->
                runCatching { locationManager.getLastKnownLocation(provider) }.getOrNull()
            } + listOfNotNull(previewLocation)).filter { DriverPositionFix.valid(it, 30_000L) }
                .minByOrNull { it.accuracy + (now - it.elapsedRealtimeNanos) / 1_000_000_000f * 2f }
                ?.let { Location(it).apply { removeBearing(); removeSpeed() } }
            for (provider in providers) {
                runCatching {
                    locationManager.requestLocationUpdates(provider,
                        if (provider == LocationManager.GPS_PROVIDER) 1000L else 2000L,
                        0f, listener, Looper.getMainLooper())
                }
            }
        }
        onDispose { runCatching { locationManager.removeUpdates(listener) } }
    }
    LaunchedEffect(gpsActive, permission, finePermission, providers) {
        while (true) {
            val now = SystemClock.elapsedRealtimeNanos()
            val fix = location
            if (fix != null && now - fix.elapsedRealtimeNanos > 15_000_000_000L) {
                previewLocation = Location(fix).apply { removeBearing(); removeSpeed() }
                location = null
                rawGuidanceFix = null
            }
            if (previewLocation?.let { now - it.elapsedRealtimeNanos > 30_000_000_000L } == true) previewLocation = null
            val current = location
            gpsFresh = gpsActive && current != null
            gpsStatus = when {
                !gpsActive -> "GPS приостановлен"
                !permission -> "Разрешить GPS"
                !finePermission -> "Включить точный GPS"
                providers.isEmpty() -> "Включить геолокацию"
                current != null -> (if (current.provider == LocationManager.GPS_PROVIDER) "GPS" else "Сеть") + " ±${current.accuracy.toInt()} м" +
                    if (current.accuracy > 35f) " · слабая точность" else ""
                previewLocation != null -> "Примерная/последняя позиция · поиск GPS…"
                else -> "Поиск GPS…"
            }
            statusMessage = gpsStatus
            delay(1000L)
        }
    }

    val pickup = activeOrder.point("pickup")
    val destination = activeOrder.point("destination")
    val orderId = activeOrder?.optString("id").orEmpty()
    val orderStatus = activeOrder?.optString("status").orEmpty()
    var passengerLocation by remember(orderId) { mutableStateOf<PassengerLocationFix?>(null) }
    var passengerLocationLastReceivedAt by remember(orderId) { mutableStateOf(0L) }
    LaunchedEffect(orderId, orderStatus) {
        passengerLocation = null
        if (orderId.isBlank() || orderStatus !in setOf("assigned", "arrived", "in_progress")) return@LaunchedEffect
        while (true) {
            try {
                val result = withContext(Dispatchers.IO) { DriverApiClient.getPassengerLocation(orderId) }
                val fix = result.optJSONObject("location")
                val latitude = fix?.optDouble("latitude", Double.NaN) ?: Double.NaN
                val longitude = fix?.optDouble("longitude", Double.NaN) ?: Double.NaN
                passengerLocation = if (result.optBoolean("sharing") && latitude in -90.0..90.0 && longitude in -180.0..180.0) {
                    passengerLocationLastReceivedAt = SystemClock.elapsedRealtime()
                    PassengerLocationFix(DriverPoint(latitude, longitude), fix?.optBoolean("stale") == true,
                        fix?.optString("updated_at")?.takeIf { !it.isNullOrBlank() })
                } else {
                    passengerLocationLastReceivedAt = 0L
                    null
                }
            } catch (cancel: kotlinx.coroutines.CancellationException) {
                throw cancel
            } catch (error: DriverApiHttpException) {
                if (error.statusCode in setOf(401, 403, 404, 409)) {
                    passengerLocation = null
                    passengerLocationLastReceivedAt = 0L
                }
            } catch (_: Exception) {
                val age = if (passengerLocationLastReceivedAt == 0L) Long.MAX_VALUE
                    else SystemClock.elapsedRealtime() - passengerLocationLastReceivedAt
                if (age > 90000L) passengerLocation = null
                else if (age > 20000L) passengerLocation = passengerLocation?.copy(stale = true)
            }
            delay(4000L)
        }
    }
    val orderTarget = when (DriverOrderNavigationRules.target(orderStatus)) {
        "pickup" -> pickup
        "destination" -> destination
        else -> null
    }
    // Only the marked route endpoint, never the separately shared passenger location.
    val compassTarget = pendingTarget ?: DestinationCompassRules.target(orderActive, manualTarget, orderTarget, destination, pickup)
    LaunchedEffect(destinationCamera, compassTarget) {
        if (destinationCamera && compassTarget == null) {
            destinationCamera = false
            destinationZoom = null
            northUp = false
            gestureStartZoom = null
            gestureStartTilt = null
            resumeFollowPending = false; zoomFollowPending = false
            followDriver = true
            recenterRequest++
        }
    }
    // Recenter on the accepted order / confirmed start of trip, not every GPS callback.
    LaunchedEffect(orderId, orderStatus) {
        if (orderId.isNotBlank() && orderTarget != null) {
            destinationCamera = false; destinationZoom = null
            gestureStartZoom = null
            gestureStartTilt = null
            appliedRecenterRequest = recenterRequest
            northUp = false
            zoomFollowPending = false
            if (!mapTouchDown) { resumeFollowPending = false; followDriver = true } else resumeFollowPending = true
        }
    }
    // One worker per order leg and map source. GPS loss keeps the previous line;
    // a failed calculation retries at most once every ten seconds.
    LaunchedEffect(orderId, orderStatus, orderTarget, effectiveSource) {
        val target = orderTarget
        val key = target?.takeIf { orderId.isNotBlank() }?.let { RouteIdentity90.key(orderId, orderStatus, it.latitude, it.longitude) }
        routeLine = key?.let { routeStore.loadOrder(it)?.map { point -> DriverPoint(point.latitude, point.longitude) } }.orEmpty()
        rerouteGate.reset()
        rerouteMessage = ""
        routeMessage = ""
        var handled = rerouteRequest
        var ready = false
        if (orderId.isBlank()) return@LaunchedEffect
        if (target == null) { routeMessage = "Координаты заказа отсутствуют"; return@LaunchedEffect }
        if (effectiveSource == EffectiveMapSource.UNAVAILABLE) {
            routeMessage = "Карта недоступна"; return@LaunchedEffect
        }
        while (true) {
            if (!gpsActive) { delay(1000L); continue }
            val fix = listOfNotNull(rawGuidanceFix, location).firstOrNull { it.hasAccuracy() && DriverPositionFix.valid(it) &&
                DriverOrderNavigationRules.validFix(it.accuracy, SystemClock.elapsedRealtimeNanos() - it.elapsedRealtimeNanos) }
            if (fix == null) {
                if (!ready) routeMessage = "Ожидаем точную позицию для маршрута заказа"
                delay(1000L); continue
            }
            if (ready && handled == rerouteRequest) { delay(1000L); continue }
            val requested = rerouteRequest
            routeMessage = if (ready) "Перестраиваем маршрут заказа…" else "Строим маршрут заказа…"
            try {
                val start = DriverPoint(fix.latitude, fix.longitude)
                val calculated = if (offlineSelected) {
                    val navigation = OfflineNavigation(context)
                    DriverRouteRecovery.calculate { nearest ->
                        android.util.Log.i("VexaDriverRoute", "order: offline nearest=$nearest")
                        navigation.route(start.latitude, start.longitude,
                            target.latitude, target.longitude, allowNearestDestination = nearest)
                    }
                } else null
                val points = if (offlineSelected) requireNotNull(calculated).points.map { DriverPoint(it.latitude, it.longitude) }
                else fetchDriverRoute(start, target)
                if (points.isEmpty() || (!offlineSelected && points.size < 2)) throw IllegalStateException("Нет дорожного маршрута")
                if (kotlinx.coroutines.currentCoroutineContext()[kotlinx.coroutines.Job]?.isActive == false)
                    throw kotlinx.coroutines.CancellationException("Order route cancelled")
                routeLine = points
                if (key != null) routeStore.saveOrder(key, orderId, NavPoint(target.latitude, target.longitude), points.map { NavPoint(it.latitude, it.longitude) })
                ready = true; handled = requested; rerouteGate.reset(); rerouteMessage = ""
                android.util.Log.i("VexaDriverRoute", "order: route ready, points=${points.size}")
                routeMessage = when {
                    points.size == 1 -> "Вы у ближайшей дороги"
                    calculated != null && calculated.endSnapMeters > 15.0 -> "От дороги до точки заказа: ${calculated.endSnapMeters.toInt()} м"
                    else -> ""
                }
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                routeMessage = e.message ?: "Маршрут заказа недоступен"
                android.util.Log.w("VexaDriverRoute", "order: failed ${e.javaClass.simpleName}")
                delay(10_000L)
            }
            delay(1000L)
        }
    }
    val orderGuidance = remember(routeLine, orderId, orderStatus) { DriverGuidance(routeLine.map { NavPoint(it.latitude, it.longitude) }) }
    var orderGuidanceSample by remember(orderGuidance) { mutableStateOf<DriverGuidance.Sample?>(null) }
    LaunchedEffect(orderGuidance, rawGuidanceFix, gpsFresh, orderActive, orderTarget) {
        val fix = rawGuidanceFix
        if (!orderActive || orderTarget == null || !gpsFresh || fix == null ||
            fix.provider != LocationManager.GPS_PROVIDER || !fix.hasAccuracy() || fix.accuracy > 35f) {
            orderGuidanceSample = null
            return@LaunchedEffect
        }
        orderGuidanceSample = orderGuidance.update(NavPoint(fix.latitude, fix.longitude), fix.accuracy.toDouble(),
            fix.elapsedRealtimeNanos / 1_000_000L, if (fix.hasSpeed()) fix.speed.toDouble() else null,
            if (fix.hasBearing()) fix.bearing.toDouble() else null)
    }
    val hdData = rememberRoadHd(rawGuidanceFix, offlineSelected, gpsFresh)
    LaunchedEffect(map, styleVersion, hdData, visual) {
        map?.style?.takeIf { it.isFullyLoaded }?.let { updateRoadHdLayer(it, hdData, visual.iconScale, visual.roadSigns) }
    }
    // Speech is independent from camera and visual GPS snapping.
    val spokenRoute = if (orderActive && orderTarget != null) routeLine else if (!manualBlocked && manualFollowing) manualLine else emptyList()
    DriverRouteVoice(
        points = spokenRoute.map { NavPoint(it.latitude, it.longitude) },
        fix = rawGuidanceFix, gpsFresh = gpsFresh,
        active = (orderActive && orderTarget != null) || (!manualBlocked && manualFollowing),
        rebuilding = if (orderActive) routeMessage.startsWith("Перестраиваем") || rerouteMessage.isNotBlank() else manualRouting,
        legKey = if (orderActive) "$orderId:$orderStatus" else manualTarget.toString(),
        arrival = !manualBlocked && guidanceSample?.atDestination == true,
        hdData = hdData
    )
    val waypointIcon = remember(context) { compactWaypointIcon(context) }
    var passengerMarker by remember(map) { mutableStateOf<Marker?>(null) }
    LaunchedEffect(map, styleVersion, pickup, destination, manualTarget, orderActive, pendingTarget) {
        val active = map ?: return@LaunchedEffect
        val style = active.style ?: return@LaunchedEffect
        if (!style.isFullyLoaded) return@LaunchedEffect
        active.clear()
        passengerMarker = null
        val targets = if (orderActive) listOfNotNull(destination) else listOfNotNull(pendingTarget ?: manualTarget)
        updateDestination76(style, context, targets)
        pickup?.let { active.addMarker(MarkerOptions().position(LatLng(it.latitude, it.longitude)).icon(waypointIcon).title("Подача")) }
    }
    LaunchedEffect(map, styleVersion, passengerLocation, orderId, orderStatus, pickup, destination, manualTarget, orderActive) {
        val active = map ?: return@LaunchedEffect
        val fix = passengerLocation
        val point = fix?.point
        if (!orderActive || orderStatus !in setOf("assigned", "arrived", "in_progress") || point == null) {
            passengerMarker?.let { runCatching { it.remove() } }
            passengerMarker = null
        } else {
            val title = if (fix.stale) "Пассажир · последняя точка" else "Пассажир · онлайн"
            val marker = passengerMarker
            if (marker == null) {
                passengerMarker = active.addMarker(
                    MarkerOptions().position(LatLng(point.latitude, point.longitude))
                        .title(title).snippet(fix.updatedAt.orEmpty()).icon(passengerLocationMarkerIcon)
                )
            } else {
                marker.position = LatLng(point.latitude, point.longitude)
                marker.title = title
                marker.snippet = fix.updatedAt.orEmpty()
            }
        }
    }
    var cursorFix by remember { mutableStateOf<Location?>(null) }
    LaunchedEffect(displayFix, location, rawGuidanceFix, availableOffline, visualRoadMatch, visualMatchTime, weakRoadPoint, weakRoadTime) {
        val fix = displayFix
        val raw = rawGuidanceFix
        val canMatch = availableOffline && location != null && fix != null && raw != null &&
            raw.elapsedRealtimeNanos == fix.elapsedRealtimeNanos && raw.provider == LocationManager.GPS_PROVIDER &&
            raw.hasAccuracy() && raw.accuracy <= 35f
        // Hold the previous display briefly while the new graph query is pending.
        // Never flash the unsnapped point before a normal fast match completes.
        if (canMatch && visualMatchTime != fix?.elapsedRealtimeNanos && cursorFix != null) delay(350L)
        val match = visualRoadMatch
        val candidate = if (canMatch && fix != null && visualMatchTime == fix.elapsedRealtimeNanos && match != null) {
            Location(fix).apply { latitude = match.point.latitude; longitude = match.point.longitude }
        } else if (fix != null && raw != null && weakRoadTime == fix.elapsedRealtimeNanos && weakRoadPoint != null && gpsFresh) {
            Location(fix).apply { weakRoadPoint?.let { latitude = it.latitude; longitude = it.longitude } }
        } else fix
        val previous = cursorFix
        // Suppress small stationary GPS oscillations without changing raw telemetry.
        cursorFix = if (candidate != null && previous != null && gpsFresh &&
            candidate.hasSpeed() && candidate.speed < 1.0f &&
            ru.vexa.offline.distanceMeters(NavPoint(previous.latitude, previous.longitude),
                NavPoint(candidate.latitude, candidate.longitude)) <
                (candidate.accuracy.toDouble() * 0.75).coerceIn(3.0, 12.0)) {
            Location(candidate).apply {
                latitude = previous.latitude; longitude = previous.longitude
                if (previous.hasBearing()) bearing = previous.bearing else removeBearing()
            }
        } else candidate
    }
    val streetConfig = rememberCurrentStreetConfig()
    var currentStreet by remember { mutableStateOf<String?>(null) }
    val streetRoute = remember(spokenRoute) { spokenRoute.map { NavPoint(it.latitude, it.longitude) } }
    LaunchedEffect(map, styleVersion, streetCameraIdle, rawGuidanceFix, gpsFresh, followingRoute,
        streetRoute, streetConfig.enabled, visualRoadMatch, visualMatchTime) {
        val raw = rawGuidanceFix
        if (!streetConfig.enabled || !gpsFresh || raw == null) {
            currentStreet = null
            return@LaunchedEffect
        }
        val snapped = visualRoadMatch?.point?.takeIf { visualMatchTime == raw.elapsedRealtimeNanos }
        currentStreet = runCatching { findCurrentStreet(map, raw, streetRoute, snapped) }.getOrNull()
    }
    var renderedCursor by remember { mutableStateOf<Location?>(null) }
    val iconHeading = cursorFix?.takeIf { it.hasBearing() }?.bearing?.let { kotlin.math.round(it / 3f) * 3f }
    LaunchedEffect(map, styleVersion, cursorFix != null, iconHeading, markerChoice, cameraBearing, cameraPitch, perspective, followingRoute, followDriver, northUp) {
        val style = map?.style ?: return@LaunchedEffect
        if (!style.isFullyLoaded) return@LaunchedEffect
        try {
            val markerFix = cursorFix?.let { target -> Location(target).apply {
                renderedCursor?.let { old -> latitude = old.latitude; longitude = old.longitude }
            } }
            val symbolBearing = if (!northUp && followDriver && markerFix?.hasBearing() == true)
                markerFix?.bearing?.toDouble() ?: cameraBearing else cameraBearing
            updateDriverSymbol(style, context, markerFix, markerChoice, symbolBearing,
                cameraPitch)
        } catch (error: Exception) {
            if (error is kotlinx.coroutines.CancellationException) throw error
            routeMessage = "Ошибка отображения курсора: ${error.message}"
        }
    }
    LaunchedEffect(map, styleVersion, cursorFix, manualFollowing, gpsFresh) {
        val target = cursorFix
        val old = renderedCursor
        if (target == null || old == null || !gpsFresh ||
            ru.vexa.offline.distanceMeters(NavPoint(old.latitude, old.longitude), NavPoint(target.latitude, target.longitude)) > 100.0) {
            renderedCursor = target
            map?.style?.takeIf { it.isFullyLoaded }?.let { style -> runCatching { updateDriverPosition(style, target) } }
            return@LaunchedEffect
        }
        // Interpolate between measured positions; never extrapolate beyond the last GPS fix.
        for (frame in 1..18) {
            val t = frame / 18.0
            val position = Location(target).apply {
                latitude = old.latitude + (target.latitude - old.latitude) * t
                longitude = old.longitude + (target.longitude - old.longitude) * t
            }
            renderedCursor = position
            map?.style?.takeIf { it.isFullyLoaded }?.let { style -> runCatching { updateDriverPosition(style, position) } }
            if (frame < 18) delay(33L)
        }
    }
    val visibleManualLine = remember(manualLine, manualFollowing, manualProgress) {
        if (manualFollowing && manualProgress != null) guidance.remainingLine(manualProgress).map { DriverPoint(it.latitude, it.longitude) } else manualLine
    }
    LaunchedEffect(map, styleVersion, routeLine, visibleManualLine, orderActive, economy, alternatives, manualFollowing, manualTarget, manualLine, orderTarget, pendingTarget, pendingLine) {
        val active = map ?: return@LaunchedEffect
        val style = active.style ?: return@LaunchedEffect
        if (!style.isFullyLoaded) return@LaunchedEffect
        try {
            updateSoftGreenRoute(style, if (orderActive) routeLine else if (pendingOrder != null) pendingLine else visibleManualLine)
            updateAlternativeRoutes(style, if (manualBlocked || manualFollowing) emptyList() else alternatives)
            updateDestinationGap76(style, if (orderActive) routeLine.lastOrNull() else if (pendingOrder != null) pendingLine.lastOrNull() else manualLine.lastOrNull(),
                if (orderActive) orderTarget else pendingTarget ?: manualTarget)
        } catch (error: Exception) {
            if (error is kotlinx.coroutines.CancellationException) throw error
            routeMessage = "Ошибка отрисовки маршрута: ${error.message}"
        }
    }
    var lastDrivingBearing by remember { mutableStateOf<Double?>(null) }
    LaunchedEffect(location, gpsFresh) {
        val fix = location
        if (gpsFresh && fix != null && fix.hasBearing() && fix.hasSpeed() &&
            fix.speed >= 2.5f && fix.hasAccuracy() && fix.accuracy <= 25f) lastDrivingBearing = fix.bearing.toDouble()
    }
    var lastFollowCamera by remember(map, followingRoute, perspective, northUp, styleVersion, mapHeightPx, routePanelVisible, bottomOverlayHeightPx, manualFollowing) { mutableStateOf<CameraPosition?>(null) }
    LaunchedEffect(map, displayFix, cursorFix, pickup, followDriver, perspective, northUp,
        followingRoute, guidanceZoom, styleVersion, recenterRequest, mapHeightPx, mapTouchDown, lastDrivingBearing, visual.standardZoom, routePanelVisible, bottomOverlayHeightPx, manualFollowing, destinationCamera, customTilt) {
        val active = map ?: return@LaunchedEffect
        if (destinationCamera || !followDriver || mapTouchDown) { lastFollowCamera = null; return@LaunchedEffect }
        // Follow the displayed car (including confident road matching), not the destination.
        val explicitRecenter = recenterRequest != appliedRecenterRequest
        // Do not recenter on the passenger instead of the car if GPS is still pending.
        if (explicitRecenter && cursorFix == null) return@LaunchedEffect
        val focus = cursorFix
            ?.let { DriverPoint(it.latitude, it.longitude) }
        if (focus == null) return@LaunchedEffect
        val requestedZoom = guidanceZoom
        if (explicitRecenter) {
            appliedRecenterRequest = recenterRequest
        }
        val stableBearing = lastDrivingBearing ?: lastFollowCamera?.bearing ?: active.cameraPosition.bearing
        val bearing = CameraControl76.bearing(northUp, lastDrivingBearing, stableBearing)
        // FIX85: 81% without route, 75% with route; preserve the FIX76 safe-area cap.
        val targetPadding = CameraControl87.topPadding(mapHeightPx, followingRoute, followingRoute && routePanelVisible && manualFollowing && !orderActive)
        val safeY = mapHeightPx - bottomOverlayHeightPx - (40 * context.resources.displayMetrics.density)
        val topPadding = minOf(targetPadding, (2.0 * safeY - mapHeightPx).coerceAtLeast(0.0))
        val camera = CameraPosition.Builder()
            .target(LatLng(focus.latitude, focus.longitude))
            .zoom(requestedZoom)
            .tilt(customTilt)
            .bearing(bearing)
            .padding(0.0, topPadding, 0.0, 0.0)
            .build()
        val last = lastFollowCamera
        if (!explicitRecenter && last != null && last.target != null && camera.target != null) {
            val distance = FloatArray(1)
            Location.distanceBetween(last.target!!.latitude, last.target!!.longitude,
                camera.target!!.latitude, camera.target!!.longitude, distance)
            val turn = kotlin.math.abs((camera.bearing - last.bearing + 540.0) % 360.0 - 180.0)
            if (distance[0] < 3.0f && turn < 3.0 &&
                kotlin.math.abs(camera.zoom - last.zoom) < 0.045 &&
                kotlin.math.abs(camera.tilt - last.tilt) < 0.1) return@LaunchedEffect
        }
        lastFollowCamera = camera
        active.animateCamera(CameraUpdateFactory.newCameraPosition(camera), if (explicitRecenter) 500 else 650)
    }

    // No GPS, route calculation, or passenger updates in the camera effect keys.
    LaunchedEffect(map, destinationCamera, compassTarget, perspective, styleVersion, customTilt) {
        if (!destinationCamera) return@LaunchedEffect
        val active = map ?: return@LaunchedEffect
        val target = compassTarget ?: return@LaunchedEffect
        active.cancelTransitions()
        val camera = CameraPosition.Builder()
            .target(LatLng(target.latitude, target.longitude))
            .zoom(CameraControl76.zoom(destinationZoom ?: guidanceZoom))
            .tilt(customTilt)
            .bearing(0.0)
            .padding(0.0, 0.0, 0.0, 0.0)
            .build()
        active.animateCamera(CameraUpdateFactory.newCameraPosition(camera), 550)
    }

    fun showManualRouteOverview() {
        if (destinationCamera) return
        appliedRecenterRequest = recenterRequest
        val active = map ?: return
        val points = manualLine.map { LatLng(it.latitude, it.longitude) }.toMutableList()
        manualTarget?.let { points.add(LatLng(it.latitude, it.longitude)) }
        val unique = points.distinctBy { it.latitude to it.longitude }
        // Remove the driving-mode viewport offset before fitting the route.
        active.moveCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition)
            .padding(0.0, 0.0, 0.0, 0.0).build()))
        if (unique.size < 2 || mapView.width <= 0 || mapView.height <= 0) return
        val bounds = LatLngBounds.Builder().apply { unique.forEach { include(it) } }.build()
        val side = (mapView.width * 0.10).toInt()
        val top = (mapView.height * 0.18).toInt()
        val bottom = (mapView.height * 0.32).toInt()
        active.animateCamera(CameraUpdateFactory.newLatLngBounds(bounds, 0.0,
            customTilt, side, top, side, bottom), 600)
    }

    LaunchedEffect(map, manualTarget, manualLine, manualFollowing, manualBlocked) {
        if (!destinationCamera && !manualBlocked && !manualFollowing && manualTarget != null && manualLine.size >= 2) {
            resumeFollowPending = false; zoomFollowPending = false
            followDriver = false
            runCatching { showManualRouteOverview() }
                .onFailure { android.util.Log.w("VexaDriverRoute", "overview: ${it.javaClass.simpleName}") }
        }
    }

    Box(modifier.pointerInput(Unit) {
        awaitPointerEventScope {
            var wasDown = false
            while (true) {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                val down = event.changes.any { it.pressed }
                if (down != wasDown) {
                    wasDown = down
                    interactionRevision++
                    // Also pause timers during a press on Compose controls outside MapView.
                    composeTouchDown = down
                }
            }
        }
    }) {
        AndroidView(factory = { mapView }, modifier = Modifier.fillMaxSize().onSizeChanged { mapHeightPx = it.height })
        LaunchedEffect(map, bottomOverlayHeightPx) { map?.let { configureMapBrand96(it, context, bottomOverlayHeightPx) } }
        MapBrand96(Modifier.align(Alignment.BottomStart).padding(start=4.dp,bottom=(bottomOverlayHeightPx/context.resources.displayMetrics.density+8).dp), night)
        val speedConfig = rememberSpeedometerConfig()
        val currentSpeed = actualSpeed(rawGuidanceFix, gpsFresh)
        val speedLimit = matchedHdRoad(hdData, rawGuidanceFix, gpsFresh)?.limit
        val speedOver = currentSpeed != null && speedLimit != null && (rawGuidanceFix?.speed ?: 0f)*3.6 >= speedLimit + speedConfig.threshold
        SpeedometerAlertSound(speedOver, speedConfig.sound)
        SpeedometerFace(speedConfig, currentSpeed, speedLimit, speedOver,
            Modifier.align(if(speedConfig.left) Alignment.TopStart else Alignment.TopEnd).padding(12.dp))
        val speedInset = (speedConfig.size + 24).dp
        DriverRoadHdOverlay(hdData, rawGuidanceFix, gpsFresh, spokenRoute.map { NavPoint(it.latitude, it.longitude) }, Modifier.align(if(speedConfig.left) Alignment.TopEnd else Alignment.TopStart).padding(top = 72.dp, start = if(speedConfig.left) speedInset else 8.dp, end = if(speedConfig.left) 8.dp else speedInset).widthIn(max = 176.dp), speedConfig)
        // Four equal slots mirror the right column: 2D/3D opposite +, theme opposite −.
        Column(modifier = Modifier.align(Alignment.CenterStart).padding(start = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            MapSideControl(perspective.label, "Переключить 2D/3D") {
                perspective = perspective.next()
                saveTilt(NavigationCameraRules.driverTilt(perspective))
                DriverMapPreference.save(context, perspective)
            }
            MapSideControl(appearance.label, "Оформление карты: ${appearance.label}") {
                appearance = appearance.next()
                MapAppearance.save(context, appearance)
            }
            Spacer(Modifier.size(48.dp))
        }
        Column(Modifier.align(if(speedConfig.left) Alignment.TopEnd else Alignment.TopStart).padding(start = if(speedConfig.left) speedInset else 8.dp, top = 8.dp, end = if(speedConfig.left) 8.dp else speedInset).widthIn(max = 176.dp)) {
            Text(gpsStatus, color = Color(0xFFB7D0D2), fontSize = 11.sp, lineHeight = 14.sp, maxLines = 1)
            if (pendingOrder != null) Text("Сохранённый маршрут · статус не подтверждён", color = Color(0xFFFFCE29), fontSize = 11.sp, maxLines = 3)
            val notice = listOf(manualStatus.takeIf { !manualBlocked && manualTarget != null && it != "Маршрут готов" }, alternativeStatus,
                rerouteMessage, routeMessage, mapDataMessage.takeIf { it.startsWith("Ошибка") })
                .filterNotNull().filter { it.isNotBlank() }.distinct().joinToString(" · ")
            var showNotice by remember { mutableStateOf(true) }
            LaunchedEffect(notice) { showNotice = true; delay(5000L); showNotice = false }
            if (notice.isNotBlank() && (showNotice || manualRouting || alternativeBusy || manualDiagnostic.isNotBlank()))
                Text(notice, color = Color(0xFFB7D0D2), fontSize = 11.sp, lineHeight = 14.sp, maxLines = 3)
            if (followingRoute && !gpsFresh) Text("Нет точной позиции", color = Color(0xFF528CCB), fontSize = 12.sp)
            if (followingRoute && pendingOrder == null && gpsFresh && !manualRouting) (if (orderActive) orderGuidanceSample else guidanceSample)?.let { sample ->
                if (sample.onRoute) Surface(shape = RoundedCornerShape(10.dp), color = Color(0xF01A3035)) {
                    Text("${sample.instruction} · ${(sample.instructionMeters ?: 0.0).toInt()} м",
                        modifier = Modifier.padding(8.dp), color = Color.White, fontSize = 13.sp)
                }
            }
        }
        Column(modifier = Modifier.align(Alignment.CenterEnd).padding(end = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
            fun changeZoom(delta: Double) {
                val active = map ?: return
                val next = CameraControl87.nextZoom(active.cameraPosition.zoom,
                    if (destinationCamera) destinationZoom else manualZoom.takeIf { zoomFollowPending }, delta)
                gestureStartZoom = null
                gestureStartTilt = null
                if (destinationCamera) {
                    destinationZoom = next
                    resumeFollowPending = false; zoomFollowPending = false
                } else {
                    manualZoom = next
                    followDriver = false
                    zoomFollowPending = true
                    resumeFollowPending = true
                }
                appliedRecenterRequest = recenterRequest
                interactionRevision++
                active.cancelTransitions()
                active.animateCamera(CameraUpdateFactory.zoomTo(next), 350)
            }
            ZoomControl("+", "Приблизить") { changeZoom(1.0) }
            ZoomControl("−", "Отдалить") { changeZoom(-1.0) }
            val redTracking = followDriver && !northUp && !destinationCamera
            val compassMode = DestinationCompassRules.displayMode(redTracking, destinationCamera)
            val pulse = if (redTracking) rememberInfiniteTransition(label = "VEXA cursor").animateFloat(
                initialValue = 1f, targetValue = 1.14f,
                animationSpec = infiniteRepeatable(tween(durationMillis = 850), RepeatMode.Reverse),
                label = "Active follow pulse"
            ).value else 1f
            Surface(
                onClick = {
                    val next = DestinationCompassRules.nextAction(redTracking, northUp, destinationCamera, compassTarget != null)
                    if (next == DestinationCompassMode.COURSE && !permission) {
                        requestPermission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                    } else {
                        gestureStartZoom = null
                        gestureStartTilt = null
                        resumeFollowPending = false; zoomFollowPending = false
                        appliedRecenterRequest = recenterRequest
                        interactionRevision++
                        map?.cancelTransitions()
                        when (next) {
                            DestinationCompassMode.NORTH -> {
                                destinationCamera = false; destinationZoom = null
                                followDriver = false
                                northUp = true
                                map?.let { active ->
                                    active.animateCamera(CameraUpdateFactory.newCameraPosition(
                                        CameraPosition.Builder(active.cameraPosition).bearing(0.0).build()), 450)
                                }
                            }
                            DestinationCompassMode.TARGET -> {
                                destinationZoom = CameraControl76.zoom(guidanceZoom)
                                destinationCamera = true
                                northUp = true
                                followDriver = false
                            }
                            DestinationCompassMode.COURSE -> {
                                destinationCamera = false; destinationZoom = null
                                northUp = false
                                manualZoom = null
                                followDriver = true
                                recenterRequest++
                                if (displayFix == null || map == null) gpsStatus = "Ожидаем позицию…"
                            }
                        }
                    }
                },
                modifier = Modifier.size(48.dp),
                shape = CircleShape,
                color = Color(0xF01A3035),
                border = BorderStroke(1.dp, when (compassMode) {
                    DestinationCompassMode.COURSE -> Color(0xFFFF4B55)
                    DestinationCompassMode.NORTH -> Color(0xFF82999D)
                    DestinationCompassMode.TARGET -> Color(0xFFFFCE29)
                })
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Canvas(Modifier.size(25.dp).rotate(if (redTracking) 0f else CameraControl76.northArrow(compassBearing).toFloat())
                        .graphicsLayer { scaleX = pulse; scaleY = pulse }
                        .semantics { contentDescription = when (compassMode) {
                            DestinationCompassMode.COURSE -> "Слежение по курсу. Переключить на север"
                            DestinationCompassMode.TARGET -> "Камера на метке. Вернуться к машине"
                            DestinationCompassMode.NORTH -> if (northUp && compassTarget != null) "Север сверху. Перейти к метке" else "Север. Вернуться к машине"
                        } }) {
                        val arrow = Path().apply {
                            moveTo(size.width * .5f, size.height * .06f)
                            lineTo(size.width * .90f, size.height * .91f)
                            lineTo(size.width * .5f, size.height * .72f)
                            lineTo(size.width * .10f, size.height * .91f)
                            close()
                        }
                        drawPath(arrow, when (compassMode) {
                            DestinationCompassMode.COURSE -> Color(0xFFFF354F)
                            DestinationCompassMode.NORTH -> Color(0xFF101315)
                            DestinationCompassMode.TARGET -> Color(0xFFFFCE29)
                        })
                        if (compassMode == DestinationCompassMode.NORTH) drawPath(arrow, Color(0xFFB7C7CA), style = Stroke(width = 1.4.dp.toPx(), join = StrokeJoin.Round))
                    }
                }
            }
            // Reserve the microphone slot so the red recenter button does not jump.
            Box(modifier = Modifier.size(48.dp), contentAlignment = Alignment.Center) {
                if (!manualFollowing && !manualBlocked) Surface(
                    onClick = { launchVoiceSearch() },
                    modifier = Modifier.size(48.dp),
                    shape = CircleShape, color = if (voiceListening && !voiceFinishing) Color(0xFF19FF45) else Color(0xF01A3035),
                    border = BorderStroke(1.dp, if (voiceListening && !voiceFinishing) Color(0xFF19FF45) else Color(0xFF54B6AA))
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(Icons.Filled.Mic, contentDescription = if (voiceListening) "Остановить запись" else "Голосовой поиск адреса", tint = if (voiceListening && !voiceFinishing) Color(0xFF073315) else Color(0xFF66FFF0), modifier = Modifier.size(24.dp))
                    }
                }
            }
        }
        if (!manualBlocked && manualFollowing && !routePanelVisible) {
            Surface(onClick = { interactionRevision++ },
                modifier = Modifier.align(Alignment.BottomEnd).padding(end = 12.dp, bottom = 52.dp).size(40.dp),
                shape = RoundedCornerShape(10.dp), color = Color(0xF01A3035),
                border = BorderStroke(1.dp, Color(0xFF54B6AA))) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(Icons.Filled.List, contentDescription = "Открыть сведения о маршруте",
                        tint = Color(0xFF66FFF0), modifier = Modifier.size(24.dp))
                }
            }
        }
        Column(modifier = Modifier.align(Alignment.BottomCenter).fillMaxWidth().onSizeChanged { bottomOverlayHeightPx = it.height }.padding(bottom = 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (gpsFresh && streetConfig.enabled) currentStreet?.let { name ->
            CurrentStreetBadge(name, streetConfig)
        }
        if (manualTarget != null && !manualBlocked && (!manualFollowing || routePanelVisible)) {
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp), color = Color(0xF01A3035)
            ) {
                Column(Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                    verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    if (!manualFollowing && manualStatus.isNotBlank()) {
                        Text(manualStatus, color = Color.White, fontSize = 12.sp, lineHeight = 15.sp, maxLines = 4)
                    }
                    if (!manualFollowing && manualDiagnostic.isNotBlank()) {
                        TextButton(onClick = { diagnosticsOpen = true }) { Text("Подробнее об ошибке", color = Color(0xFF66FFF0), fontSize = 12.sp) }
                    }
                    val hint = guidanceSample?.takeIf { gpsFresh && !manualRouting }?.let { p ->
                        if (!p.onRoute) return@let "Отклонение от маршрута"
                        val d = p.instructionMeters ?: 0.0
                        val distance = if (d >= 1000) "%.1f км".format(java.util.Locale("ru", "RU"), d / 1000) else "${(d / 10).toInt() * 10} м"
                        "${p.instruction} · $distance"
                    }
                    val panelStatus = if (manualFollowing && gpsFresh && !manualRouting) hint.orEmpty() else ""
                    if (panelStatus.isNotBlank()) Text(panelStatus, color = Color.White, fontSize = 12.sp, lineHeight = 15.sp, maxLines = 2)
                    if (!manualFollowing && offlineSelected && navigator == DriverNavigator.BUILTIN && manualRoute != null && !manualRouting) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            if (alternatives.isEmpty()) TextButton(enabled = !alternativeBusy, onClick = { alternativeRequest++ }) { Text("Варианты", color = Color(0xFF66FFF0), fontSize = 11.sp) }
                            else alternatives.forEachIndexed { index, choice ->
                                TextButton(modifier = Modifier.weight(1f), onClick = {
                                    val old = manualRoute
                                    manualRoute = choice; manualLine = choice.points.map { DriverPoint(it.latitude, it.longitude) }
                                    persistManual()
                                    alternatives = (alternatives.filter { it != choice } + listOfNotNull(old)).take(2)
                                }) { Text("${index+1}: ~${kotlin.math.ceil(choice.seconds/60).toInt()} мин", color = Color(0xFFB6D0DC), fontSize = 11.sp) }
                            }
                        }
                    }
                    manualRoute?.let { r ->
                        val remaining = if (manualFollowing) manualProgress?.remainingMeters else r.meters
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            if (remaining != null) {
                                val eta = kotlin.math.ceil(r.seconds * (remaining / r.meters.coerceAtLeast(1.0)).coerceIn(0.0, 1.0) / 60.0).toInt()
                                Text("%.1f км · ~%d мин".format(java.util.Locale("ru", "RU"), remaining / 1000.0, eta),
                                    color = Color(0xFF66FFF0), fontSize = 13.sp, lineHeight = 16.sp,
                                    modifier = Modifier.weight(1f))
                            } else Spacer(Modifier.weight(1f))
                            val fix = location
                            if (fix != null && fix.hasSpeed() && fix.hasAccuracy() && fix.accuracy <= 25f)
                                Text("${(fix.speed * 3.6f).toInt()} км/ч", color = Color.White, fontSize = 11.sp)
                        }
                        if (r.endSnapMeters > 15.0) Text("По прямой от дороги до метки: ${r.endSnapMeters.toInt()} м",
                            color = Color.White, fontSize = 11.sp, lineHeight = 14.sp)
                    }
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        if (navigator != DriverNavigator.BUILTIN && !manualFollowing) Button(
                            onClick = { manualTarget?.let { target -> if (!navigator.launch(context, target.latitude, target.longitude)) navigatorError = navigator } },
                            modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF00C8BB), contentColor = Color(0xFF092520))
                        ) { Text("ПОЕХАЛИ", fontSize = 13.sp) }
                        else if (manualFollowing || (manualRoute != null && manualLine.size > 1 && offlineSelected)) Button(
                            enabled = manualFollowing || (!manualRouting && !alternativeBusy && gpsFresh && location?.provider == LocationManager.GPS_PROVIDER),
                            onClick = {
                                manualFollowing = !manualFollowing
                                persistManual()
                                manualGate.reset()
                                lastManualFixMs = -1L
                                if (manualFollowing) {
                                    destinationCamera = false; destinationZoom = null
                                    gestureStartZoom = null
                                    gestureStartTilt = null
                                    alternatives = emptyList(); alternativeRequest = 0; alternativeStatus = ""
                                    appliedRecenterRequest = recenterRequest
                                    northUp = false
                                    resumeFollowPending = false; zoomFollowPending = false
                                    interactionRevision++
                                    followDriver = true
                                } else {
                                    resumeFollowPending = false; zoomFollowPending = false
                                    followDriver = false
                                    showManualRouteOverview()
                                }
                            },
                            modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = if (manualFollowing) Color(0xFFB83C50) else Color(0xFF00C8BB),
                                contentColor = if (manualFollowing) Color.White else Color(0xFF092520)),
                            contentPadding = PaddingValues(horizontal = 4.dp, vertical = 4.dp)
                        ) { Text(if (manualFollowing) "СТОП" else "ПОЕХАЛИ", fontSize = 13.sp, maxLines = 1) }
                        else if (!manualFollowing && !manualRouting && manualLine.size < 2) TextButton(
                            onClick = { manualRequest++ }, modifier = Modifier.weight(1f)
                        ) { Text("Повторить", color = Color(0xFF66FFF0), fontSize = 12.sp) }
                        else Spacer(Modifier.weight(1f))
                        TextButton(onClick = {
                            manualTarget = null; manualLine = emptyList(); manualRoute = null
                            resumeFollowPending = false; zoomFollowPending = false
                            manualFollowing = false; manualStatus = ""; manualDiagnostic = ""; alternatives = emptyList(); alternativeRequest = 0; alternativeStatus = ""
                            persistManual()
                            map?.let { active -> active.moveCamera(CameraUpdateFactory.newCameraPosition(
                                CameraPosition.Builder(active.cameraPosition).padding(0.0, 0.0, 0.0, 0.0).build())) }
                        },
                            modifier = Modifier.heightIn(min = 48.dp),
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp)) {
                            Text("Сброс", color = Color(0xFF66FFF0), fontSize = 12.sp, maxLines = 1)
                        }
                    }
                }
            }
        }
        }
        navigatorError?.let { choice ->
            AlertDialog(onDismissRequest = { navigatorError = null },
                title = { Text(choice.title) }, text = { Text("Не удалось открыть навигатор. Проверьте, установлен ли он.") },
                confirmButton = { TextButton(onClick = { if (choice.install(context)) navigatorError = null else { navigatorError = null; manualStatus = "Магазин приложений недоступен" } }) { Text("Установить") } },
                dismissButton = { TextButton(onClick = { DriverNavigator.save(context, DriverNavigator.BUILTIN); navigator = DriverNavigator.BUILTIN; navigatorError = null; manualRequest++ }) { Text("VEXA MAP") } })
        }
        if (!searchOpen && !manualBlocked && !manualFollowing) objectInfo?.let { info ->
            Surface(modifier = Modifier.align(Alignment.TopStart).padding(start = 8.dp, end = 64.dp,
                top = (speedConfig.size + 76).dp).fillMaxWidth(),
                shape = RoundedCornerShape(12.dp), color = Color(0xD91A3035)) {
                Row(Modifier.padding(start = 12.dp, top = 5.dp, bottom = 5.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(info.first, color = Color(0xFF66FFF0), fontSize = 14.sp, maxLines = 2)
                        if (info.second.isNotBlank()) Text(info.second, color = Color(0xFFB7D0D2), fontSize = 12.sp, maxLines = 2)
                    }
                    TextButton(onClick = { objectPoint?.let { selectManualDestination(it) } }) { Text("Маршрут", color = Color(0xFF66FFF0)) }
                    IconButton(onClick = { objectInfo = null; objectPoint = null }) { Text("×", color = Color.White, fontSize = 22.sp) }
                }
            }
        }
        // FIX97: voice-only results, no editable search field or keyboard.
        if (searchOpen && !manualBlocked && !manualFollowing) Column(
            modifier = Modifier.align(Alignment.TopStart)
                .padding(start = 8.dp, end = 64.dp, top = (speedConfig.size + 76).dp)
                .fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(3.dp)
        ) {
            TextButton(onClick = { stopVoice(); voiceFinishing = false; searchOpen = false; submittedQuery = ""; searchResults = emptyList() }) { Text("Закрыть голосовой поиск") }
            val inlineStatus = voiceStatus.ifBlank { searchStatus }
            if (inlineStatus.isNotBlank() && searchResults.isEmpty()) Text(inlineStatus, color = Color(0xFFB7D0D2), fontSize = 11.sp, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
            if (searchResults.isNotEmpty()) Surface(shape = RoundedCornerShape(10.dp), color = Color(0xB31A3035)) {
                Column(Modifier.fillMaxWidth().heightIn(max = 144.dp).verticalScroll(rememberScrollState())) {
                    searchResults.forEach { result ->
                        TextButton(onClick = {
                            stopVoice(); voiceFinishing = false; searchKeyboard?.hide(); searchOpen = false
                            objectPoint = DriverPoint(result.latitude, result.longitude)
                            objectInfo = result.name to "Результат адресного поиска"
                            resumeFollowPending = false; zoomFollowPending = false
                            if (destinationCamera) { destinationCamera = false; destinationZoom = null; northUp = false }
                            followDriver = false
                            map?.animateCamera(CameraUpdateFactory.newLatLngZoom(LatLng(result.latitude, result.longitude), 17.0))
                        }, modifier = Modifier.fillMaxWidth()) {
                            Text(result.name, color = Color(0xFF66FFF0), fontSize = 12.sp, maxLines = 2)
                        }
                    }
                }
            }
        }
    }
    if (diagnosticsOpen) AlertDialog(onDismissRequest = { diagnosticsOpen = false },
        title = { Text("Диагностика VEXA MAP") },
        text = { Text(listOf(loadedStyleInfo, mapDataMessage, statusMessage, rerouteMessage, routeMessage, manualDiagnostic).filter { it.isNotBlank() }.joinToString("\n\n")) },
        confirmButton = { Button(onClick = { diagnosticsOpen = false }) { Text("Закрыть") } })
}

@Composable
private fun MapSideControl(text: String, label: String, enabled: Boolean = true, onClick: () -> Unit) {
    Box(modifier = Modifier.size(48.dp).semantics { contentDescription = label }
        .clickable(enabled = enabled, onClick = onClick), contentAlignment = Alignment.Center) {
        Surface(modifier = Modifier.size(40.dp), shape = RoundedCornerShape(10.dp),
            color = Color(0xF01A3035), border = BorderStroke(1.dp, Color(0xFF54B6AA))) {
            Box(contentAlignment = Alignment.Center) {
                Text(text, color = Color(0xFFF0FAFA), fontSize = 10.sp, maxLines = 1, softWrap = false)
            }
        }
    }
}

@Composable
private fun ZoomControl(symbol: String, label: String, onClick: () -> Unit) {
    // 40 dp visible button, 48 dp touch area; large high-contrast symbol.
    Box(modifier = Modifier.size(48.dp).semantics { contentDescription = label }
        .clickable(onClick = onClick), contentAlignment = Alignment.Center) {
        Surface(modifier = Modifier.size(40.dp), shape = RoundedCornerShape(10.dp),
            color = Color(0xF01A3035), border = BorderStroke(1.dp, Color(0xFF54B6AA))) {
            Box(contentAlignment = Alignment.Center) {
                Text(symbol, color = Color(0xFFF0FAFA), fontSize = 20.sp, maxLines = 1)
            }
        }
    }
}
