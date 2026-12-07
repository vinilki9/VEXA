package ru.vexa.client

import android.graphics.PointF
import android.graphics.Bitmap
import android.Manifest
import android.content.pm.PackageManager
import android.view.MotionEvent
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.ui.graphics.graphicsLayer
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.graphics.Path as ComposePath
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.lifecycle.repeatOnLifecycle
import org.maplibre.android.camera.CameraPosition
import ru.vexa.offline.MapCamera92
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.util.Locale
import kotlin.coroutines.resume
import kotlin.math.min
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.Request
import okhttp3.HttpUrl.Companion.toHttpUrl
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import org.json.JSONObject
import org.maplibre.android.MapLibre
import org.maplibre.android.annotations.MarkerOptions
import org.maplibre.android.annotations.IconFactory
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import ru.vexa.offline.EffectiveMapSource
import ru.vexa.offline.MapVisualSettings
import ru.vexa.offline.MapAppearance
import ru.vexa.offline.MapSourcePolicy
import ru.vexa.offline.OfflineMapConnectivity
import ru.vexa.offline.OfflineMapMode
import ru.vexa.offline.OfflineMbtilesServer
import ru.vexa.offline.rememberMapNight
import ru.vexa.offline.installEntranceDoorIcon
import ru.vexa.offline.installBuildings97
import ru.vexa.offline.loadRoadObjects97
import ru.vexa.offline.updateRoadObjects97
import ru.vexa.offline.RoadObject97
import ru.vexa.offline.updateGreenRoute96
import ru.vexa.offline.updateFinish96
import ru.vexa.offline.configureMapBrand96
import ru.vexa.offline.MapBrand96
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search

/** Observe touch before MapLibre processes it, without consuming its gestures. */
private class PassengerGestureMapView(context: android.content.Context) : MapView(context) {
    var onTouchState: ((Boolean) -> Unit)? = null
    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if(event.actionMasked == MotionEvent.ACTION_DOWN) onTouchState?.invoke(true)
        val handled = super.dispatchTouchEvent(event)
        if(event.actionMasked == MotionEvent.ACTION_UP || event.actionMasked == MotionEvent.ACTION_CANCEL ||
            (event.actionMasked == MotionEvent.ACTION_DOWN && !handled)) onTouchState?.invoke(false)
        return handled
    }
}

@Composable
fun VexaMapView(
    pickup: AddressResult?,
    destination: AddressResult?,
    route: List<MapPoint>,
    modifier: Modifier = Modifier,
    driverPoint: MapPoint? = null,
    passengerPoint: MapPoint? = null,
    choosingPickup: Boolean = false,
    pickingDestination: Boolean = false,
    onConfirmPickup: (AddressResult, String?) -> Unit = { _, _ -> },
    onCancelPickup: () -> Unit = {},
    onEditPickupAddress: () -> Unit = {},
    searchingCar: Boolean = false,
    controlsVisible: Boolean = true,
    compassVisible: Boolean = true,
    panelOverlap: androidx.compose.ui.unit.Dp = 0.dp,
    onChoosePickupAtGps: () -> Unit = {},
    canSelectSearch: Boolean = false,
    onSelectSearch: (AddressResult, Boolean, String?) -> Unit = { _, _, _ -> }
) {
    val context = LocalContext.current
    val mapWindowFocused = androidx.compose.ui.platform.LocalWindowInfo.current.isWindowFocused
    val owner = LocalLifecycleOwner.current
    val offline = remember(context) { OfflineMbtilesServer(context) }
    val mapChange = OfflineMapMode.changeCounter.intValue
    val visualRevision = MapVisualSettings.revision.intValue
    val visual = remember(context, visualRevision) { MapVisualSettings.load(context) }
    val mode = remember(mapChange) { OfflineMapMode.load(context) }
    val region = remember(mapChange) { OfflineMapMode.preferredRegion(context) }
    val night = rememberMapNight(remember(mapChange) { MapAppearance.load(context) })
    var hasPack by remember { mutableStateOf(false) }
    var hasInternet by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var retry by remember { mutableIntStateOf(0) }
    val effective = MapSourcePolicy.choose(mode, hasPack, hasInternet)
    val view = remember(context) {
        MapLibre.getInstance(context)
        PassengerGestureMapView(context).apply { onCreate(null) }
    }
    var map by remember(view) { mutableStateOf<MapLibreMap?>(null) }
    var viewport by remember { mutableStateOf(IntSize.Zero) }
    var loadedStyle by remember { mutableStateOf<Style?>(null) }
    var hasMapData by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    val currentPickup by rememberUpdatedState(pickup)
    val currentDestination by rememberUpdatedState(destination)
    val picking by rememberUpdatedState(choosingPickup)
    var centeredRegion by remember { mutableStateOf<String?>(null) }
    var inspected by remember { mutableStateOf<AddressResult?>(null) }
    var inspectedEntrance by remember { mutableStateOf<String?>(null) }
    var cameraMode by remember { mutableStateOf(PassengerCamera92.FOLLOW) }
    var routeOverview by remember { mutableStateOf(false) }
    var manualZoom by rememberSaveable { mutableStateOf<Double?>(null) }
    var gestureStart by remember { mutableStateOf<Double?>(null) }
    var touchStartZoom by remember { mutableStateOf<Double?>(null) }
    var touching by remember { mutableStateOf(false) }
    var idleWhileTouching by remember { mutableStateOf(false) }
    var cameraBearing by remember { mutableStateOf(0.0) }
    var targetZoom by remember { mutableStateOf<Double?>(null) }
    var resumeAfter by remember { mutableStateOf<Long?>(null) }
    var cameraRevision by remember { mutableIntStateOf(0) }
    var localFix by remember { mutableStateOf<android.location.Location?>(null) }
    var locationRevision by remember { mutableIntStateOf(0) }
    var gpsNotice by remember { mutableStateOf("") }
    var gpsPickupPending by remember { mutableStateOf(false) }
    var hdAnchor by remember { mutableStateOf<LatLng?>(null) }
    var hdZoom by remember { mutableStateOf(0.0) }
    var roadObjects by remember { mutableStateOf<List<RoadObject97>>(emptyList()) }
    val permissionRequest = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.any { it }) locationRevision++ else gpsNotice = "Разрешите геопозицию для возврата к курсору"
    }
    fun hasLocationPermission(): Boolean = listOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        .any { ContextCompat.checkSelfPermission(context,it) == PackageManager.PERMISSION_GRANTED }
    LaunchedEffect(owner, locationRevision, hasLocationPermission()) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            if (!hasLocationPermission()) { localFix = null; return@repeatOnLifecycle }
            while (true) {
                val fix = freshPassengerLocation(context)
                if (fix != null) { localFix = fix; gpsNotice = "" }
                else if (localFix?.let(::usablePassengerLocation) != true) localFix = null
                delay(3000L)
            }
        }
    }
    val cursorPoint = localFix?.takeIf(::usablePassengerLocation)?.let { MapPoint(it.latitude,it.longitude) } ?: passengerPoint
    val compassTarget = inspected ?: destination ?: pickup
    val isPicking by rememberUpdatedState(choosingPickup)
    fun finishGesture(end:Double?) {
        val start = gestureStart ?: return
        if (end == null) return
        gestureStart = null
        if (isPicking) return
        val zoomChanged = kotlin.math.abs(start-end) > 0.03
        if (cameraMode == PassengerCamera92.TARGET) {
            if (zoomChanged) targetZoom = end
            return
        }
        if (zoomChanged) manualZoom = end
        resumeAfter = if (zoomChanged) MapCamera92.ZOOM_RESUME_MS else MapCamera92.PAN_RESUME_MS
        cameraRevision++
    }
    DisposableEffect(map) {
        val active = map
        view.onTouchState = { down ->
            touching = down
            cameraRevision++
            if (down) {
                if (isPicking) gpsPickupPending = false
                touchStartZoom = active?.cameraPosition?.zoom
                idleWhileTouching = false
                if (cameraMode == PassengerCamera92.FOLLOW) active?.cancelTransitions()
            } else {
                if (idleWhileTouching) finishGesture(active?.cameraPosition?.zoom)
                touchStartZoom = null
            }
        }
        val gesture = MapLibreMap.OnCameraMoveStartedListener { reason ->
            if (reason == MapLibreMap.OnCameraMoveStartedListener.REASON_API_GESTURE) {
                if (gestureStart == null) gestureStart = touchStartZoom ?: active?.cameraPosition?.zoom
                idleWhileTouching = false
                resumeAfter = null
                if (isPicking) { inspected = null; inspectedEntrance = null; gpsPickupPending = false }
                if (!isPicking && cameraMode != PassengerCamera92.TARGET) { routeOverview = false; cameraMode = PassengerCamera92.MANUAL }
                cameraRevision++
            }
        }
        val idle = MapLibreMap.OnCameraIdleListener {
            cameraBearing = active?.cameraPosition?.bearing ?: 0.0
            hdAnchor = active?.cameraPosition?.target
            hdZoom = active?.cameraPosition?.zoom ?: 0.0
            if(touching) idleWhileTouching = true else finishGesture(active?.cameraPosition?.zoom)
        }
        val moving = MapLibreMap.OnCameraMoveListener { cameraBearing = active?.cameraPosition?.bearing ?: 0.0 }
        active?.addOnCameraMoveStartedListener(gesture)
        active?.addOnCameraIdleListener(idle)
        active?.addOnCameraMoveListener(moving)
        onDispose {
            view.onTouchState = null
            active?.removeOnCameraMoveStartedListener(gesture)
            active?.removeOnCameraIdleListener(idle)
            active?.removeOnCameraMoveListener(moving)
        }
    }
    LaunchedEffect(touching, gestureStart, cameraRevision) {
        // Fallback for a cancelled gesture with no idle event; normal gestures finish on camera idle.
        if (!touching && gestureStart != null) { delay(300L); finishGesture(map?.cameraPosition?.zoom) }
    }
    LaunchedEffect(resumeAfter, cameraRevision, choosingPickup, touching, owner) {
        val wait = resumeAfter ?: return@LaunchedEffect
        if (choosingPickup || touching) return@LaunchedEffect
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            delay(wait)
            if (cameraMode == PassengerCamera92.MANUAL) { cameraMode = PassengerCamera92.FOLLOW; resumeAfter = null }
        }
    }
    LaunchedEffect(map, cameraMode, cursorPoint, manualZoom, visual.standardZoom, choosingPickup, localFix, cameraRevision, touching, viewport) {
        val active = map ?: return@LaunchedEffect
        if (choosingPickup || touching || cameraMode != PassengerCamera92.FOLLOW) return@LaunchedEffect
        val point = cursorPoint ?: return@LaunchedEffect
        val previous = active.cameraPosition
        val heading = localFix?.takeIf { it.hasBearing() && it.hasSpeed() && it.speed >= 2.5f && it.accuracy <= 25f }?.bearing?.toDouble() ?: previous.bearing
        active.animateCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(previous)
            .target(LatLng(point.latitude,point.longitude)).zoom(manualZoom ?: visual.standardZoom).bearing(heading).tilt(0.0)
            .padding(0.0, viewport.height * 0.40, 0.0, 0.0).build()),500)
    }
    LaunchedEffect(cameraMode, compassTarget, map, choosingPickup) {
        val active = map ?: return@LaunchedEffect
        if (choosingPickup) return@LaunchedEffect
        if (cameraMode == PassengerCamera92.TARGET) {
            val target = compassTarget
            if (target == null) cameraMode = PassengerCamera92.FOLLOW
            else active.animateCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition)
                .target(target.point()).zoom(targetZoom ?: active.cameraPosition.zoom).bearing(0.0).tilt(0.0).padding(0.0,0.0,0.0,0.0).build()),500)
        }
    }
    var details by remember { mutableStateOf("") }
    DisposableEffect(map, loadedStyle, choosingPickup) {
        val active = map
        val listener = MapLibreMap.OnMapClickListener { point ->
            val style = loadedStyle
            if (active == null || style == null) false else {
                val entranceIds = listOf("vexa-entrance-door", "vexa-entrance-labels", "entrance-points", "entrances-points")
                    .filter { style.getLayer(it) != null }
                val otherIds = listOf("vexa-hd-symbols", "vexa-hd-symbols-16", "vexa-hd-symbols-17", "vexa-detail-points", "poi-points", "poi-labels", "house-numbers",
                    "buildings-flat", "buildings-3d", "street-labels", "street-labels-local", "roads", "place-labels")
                    .filter { style.getLayer(it) != null }
                val screenPoint = active.projection.toScreenLocation(point)
                val entranceFeature = if (entranceIds.isEmpty()) null else runCatching {
                    active.queryRenderedFeatures(screenPoint, *entranceIds.toTypedArray()).firstOrNull()
                }.getOrNull()
                val feature = entranceFeature ?: if (otherIds.isEmpty()) null else runCatching {
                    active.queryRenderedFeatures(screenPoint, *otherIds.toTypedArray()).firstOrNull()
                }.getOrNull()
                if (feature == null) { inspected = null; inspectedEntrance = null; false } else {
                    fun field(key: String) = runCatching { feature.getProperty(key)?.takeIf { it.isJsonPrimitive }?.asString }.getOrNull().orEmpty().take(160)
                    val address = listOf(field("addr:street"),field("addr:housenumber").ifBlank { field("housenumber") }).filter { it.isNotBlank() }.joinToString(", ")
                    val entrance = field("entrance_number")
                        .ifBlank { if (entranceFeature != null) field("ref") else "" }
                        .ifBlank {
                            if (field("kind") == "entrance")
                                Regex("^(?:Подъезд|Вход)\\s+([\\p{L}\\p{N}/-]{1,12})$", RegexOption.IGNORE_CASE)
                                    .find(field("label"))?.groupValues?.get(1).orEmpty()
                            else ""
                        }
                        .takeIf { it.matches(Regex("[\\p{L}\\p{N}/-]{1,12}")) }
                    val name = if (entrance != null) {
                        if (address.isNotBlank()) "$address · подъезд $entrance" else "Подъезд $entrance"
                    } else field("name:ru").ifBlank { field("name") }.ifBlank { field("label") }.ifBlank { address }.ifBlank { "Объект карты" }
                    inspected = AddressResult(name,point.latitude,point.longitude)
                    inspectedEntrance = entrance
                    if (choosingPickup) active.moveCamera(CameraUpdateFactory.newCameraPosition(
                        CameraPosition.Builder(active.cameraPosition).target(point).build()))
                    details = listOf(address.takeIf { it != name }.orEmpty(),field("opening_hours"),entrance?.let { "Подъезд $it" }.orEmpty()).filter { it.isNotBlank() }.joinToString(" · ")
                    true
                }
            }
        }
        active?.addOnMapClickListener(listener)
        onDispose { active?.removeOnMapClickListener(listener) }
    }
    DisposableEffect(map, loadedStyle, inspected) {
        val active = map
        val marker = if (active != null && loadedStyle != null) inspected?.let { active.addMarker(MarkerOptions().position(it.point()).title(it.name)) } else null
        onDispose { if (marker != null) active?.removeAnnotation(marker) }
    }

    DisposableEffect(view, owner) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> view.onStart()
                Lifecycle.Event.ON_RESUME -> { view.onResume(); refresh++ }
                Lifecycle.Event.ON_PAUSE -> view.onPause()
                Lifecycle.Event.ON_STOP -> view.onStop()
                else -> Unit
            }
        }
        owner.lifecycle.addObserver(observer)
        onDispose {
            owner.lifecycle.removeObserver(observer)
            if (owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) view.onPause()
            if (owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) view.onStop()
            map = null
            view.onDestroy()
            offline.close()
        }
    }
    LaunchedEffect(view) {
        val ready = suspendCancellableCoroutine<MapLibreMap> { pending ->
            view.getMapAsync { if (pending.isActive) pending.resume(it) }
        }
        ready.uiSettings.isCompassEnabled = false
        ready.uiSettings.isTiltGesturesEnabled = false
        ready.uiSettings.isRotateGesturesEnabled = false
        ready.setMaxPitchPreference(0.0)
        ready.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(55.751244, 37.618423), visual.standardZoom))
        map = ready
    }
    LaunchedEffect(refresh, mapChange, retry) {
        hasPack = withContext(Dispatchers.IO) { offline.refresh() > 0 }
        while (true) {
            hasInternet = OfflineMapConnectivity.validatedInternet(context)
            delay(10_000)
        }
    }
    LaunchedEffect(map, effective, region, night, mapChange, retry, visual) {
        val active = map ?: return@LaunchedEffect
        loadedStyle = null
        hasMapData = false
        status = ""
        try {
            val builder = when (effective) {
                EffectiveMapSource.UNAVAILABLE -> Style.Builder().fromJson(
                    """{"version":8,"sources":{},"layers":[{"id":"background","type":"background","paint":{"background-color":"${if (night) "#151D21" else "#F1F0EA"}"}}]}"""
                )
                EffectiveMapSource.OFFLINE -> {
                    val json = withContext(Dispatchers.IO) { offline.styleJson(offline.start(), region, buildings3d = false, night = night) }
                    Style.Builder().fromJson(json)
                }
                EffectiveMapSource.ONLINE -> Style.Builder().fromUri("${BuildConfig.VEXA_MAP_BASE_URL}/style.json?theme=${if (night) "night" else "day"}&rev=71")
            }
            val style = withTimeoutOrNull(30_000) {
                suspendCancellableCoroutine<Style> { pending ->
                    active.setStyle(builder) { if (pending.isActive) pending.resume(it) }
                }
            }
            if (style == null) {
                status = "Не удалось загрузить карту"
                return@LaunchedEffect
            }
            style.applyPassengerLabels()
            style.installEntranceDoorIcon(context, night)
            style.applyVisual63(visual, night)
            style.installBuildings97(night, false)
            loadedStyle = style
            hdAnchor = active.cameraPosition.target
            hdZoom = active.cameraPosition.zoom
            when (effective) {
                EffectiveMapSource.UNAVAILABLE -> status = "Подключитесь к сети или установите офлайн-карту"
                EffectiveMapSource.OFFLINE -> {
                    hasMapData = true
                    val key = region.orEmpty()
                    if (centeredRegion != key && currentPickup == null && currentDestination == null && cursorPoint == null && manualZoom == null && cameraMode == PassengerCamera92.FOLLOW) {
                        if (!picking || centeredRegion == null) offline.regionCenter(region)?.let { (lat, lon, zoom) ->
                            active.moveCamera(CameraUpdateFactory.newLatLngZoom(LatLng(lat, lon), visual.standardZoom))
                        }
                    }
                    centeredRegion = key
                }
                EffectiveMapSource.ONLINE -> {
                    val ready = withContext(Dispatchers.IO) {
                        val req = Request.Builder().url("${BuildConfig.VEXA_MAP_BASE_URL}/health").build()
                        ApiClient.client.newCall(req).execute().use { response ->
                            response.isSuccessful && JSONObject(response.body?.string().orEmpty()).optBoolean("map_ready")
                        }
                    }
                    hasMapData = ready
                    if (!ready) status = "Сервис VEXA MAP пока не предоставил карту"
                }
            }
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (error: Exception) {
            status = if (effective == EffectiveMapSource.ONLINE) "Нет связи с VEXA MAP" else "Не удалось открыть офлайн-карту"
        }
    }
    LaunchedEffect(map, loadedStyle, region, effective) {
        val active = map ?: return@LaunchedEffect
        val style = loadedStyle ?: return@LaunchedEffect
        if (effective == EffectiveMapSource.OFFLINE) loadPassengerYards(active, style, offline, region)
    }

    // A symbol layer (like Driver) anchors the pin at the exact pickup coordinate.
    // Unlike the legacy annotation, it cannot open an info-window bubble.
    LaunchedEffect(loadedStyle, pickup, choosingPickup) {
        loadedStyle?.let { updateClientPickupPin94(it, context, pickup.takeUnless { choosingPickup }) }
    }
    LaunchedEffect(loadedStyle, destination, route, choosingPickup) {
        loadedStyle?.let { style ->
            style.updateGreenRoute96("vexa-client-route96",route.map { it.latitude to it.longitude }, "vexa-client-pickup94")
            style.updateFinish96(context,"vexa-client-finish96",listOfNotNull(destination).map { it.latitude to it.longitude })
        }
    }
    val carIcon = remember(context) {
        org.maplibre.android.annotations.IconFactory.getInstance(context)
            .fromBitmap(android.graphics.BitmapFactory.decodeResource(context.resources, R.drawable.vexa_passenger_car))
    }
    DisposableEffect(map, loadedStyle, driverPoint) {
        val active = map
        val marker = if (active != null && loadedStyle != null && driverPoint != null) {
            active.addMarker(MarkerOptions().position(LatLng(driverPoint.latitude, driverPoint.longitude))
                .icon(carIcon).title("Ваша машина"))
        } else null
        onDispose { if (marker != null) active?.removeAnnotation(marker) }
    }
    val passengerIcon = remember(context) {
        val density = context.resources.displayMetrics.density
        val source = android.graphics.BitmapFactory.decodeResource(context.resources, R.drawable.vexa_pedestrian94)
        val scaled = Bitmap.createScaledBitmap(source, (32 * density).toInt().coerceAtLeast(1),
            (44 * density).toInt().coerceAtLeast(1), true)
        scaled.density = context.resources.displayMetrics.densityDpi
        IconFactory.getInstance(context).fromBitmap(scaled)
    }
    var passengerMarker by remember(map) { mutableStateOf<org.maplibre.android.annotations.Marker?>(null) }
    DisposableEffect(map, loadedStyle) {
        onDispose {
            passengerMarker?.let { marker -> map?.removeAnnotation(marker) }
            passengerMarker = null
        }
    }
    LaunchedEffect(map, loadedStyle, cursorPoint, passengerIcon) {
        val active = map ?: return@LaunchedEffect
        if (loadedStyle == null || cursorPoint == null) {
            passengerMarker?.let { active.removeAnnotation(it) }
            passengerMarker = null
        } else {
            val point = LatLng(cursorPoint.latitude, cursorPoint.longitude)
            val marker = passengerMarker
            if (marker == null) {
                passengerMarker = active.addMarker(MarkerOptions().position(point)
                    .icon(passengerIcon).title("Ваше местоположение"))
            } else {
                marker.position = point
            }
        }
    }
    LaunchedEffect(map, choosingPickup) {
        val active = map ?: return@LaunchedEffect
        if (choosingPickup) {
            inspected = null; inspectedEntrance = null
            resumeAfter = null
            gestureStart = null
            active.cancelTransitions()
            active.moveCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition)
                .padding(0.0,0.0,0.0,0.0).bearing(0.0).build()))
            if (!gpsPickupPending) (if (pickingDestination) currentDestination ?: currentPickup else currentPickup)?.let { active.moveCamera(CameraUpdateFactory.newLatLngZoom(it.point(), 18.0)) }
        } else {
            gpsPickupPending = false
            gpsNotice = ""
            inspected = null; inspectedEntrance = null
        }
    }
    LaunchedEffect(map, choosingPickup, gpsPickupPending, localFix) {
        if (!choosingPickup || !gpsPickupPending) return@LaunchedEffect
        val active = map ?: return@LaunchedEffect
        val fix = localFix?.takeIf(::usablePassengerLocation) ?: return@LaunchedEffect
        active.moveCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition)
            .target(LatLng(fix.latitude, fix.longitude)).zoom(18.0).bearing(0.0).tilt(0.0)
            .padding(0.0,0.0,0.0,0.0).build()))
        gpsPickupPending = false
        gpsNotice = ""
    }
    // Fetch surveyed signs around the settled camera, not on each GPS or animation frame.
    val hdCell = hdAnchor?.let { Pair(kotlin.math.floor(it.latitude * 500).toInt(), kotlin.math.floor(it.longitude * 500).toInt()) }
    LaunchedEffect(hdCell, hdZoom >= 15.0, effective, region, mapChange, controlsVisible, visual.roadSigns) {
        roadObjects = emptyList()
        val point = hdAnchor ?: return@LaunchedEffect
        if (!controlsVisible || !visual.roadSigns || hdZoom < 15.0 || effective == EffectiveMapSource.UNAVAILABLE) return@LaunchedEffect
        delay(400)
        roadObjects = loadRoadObjects97(context, point.latitude, point.longitude,
            effective == EffectiveMapSource.OFFLINE, BuildConfig.VEXA_MAP_BASE_URL)
    }
    LaunchedEffect(loadedStyle, roadObjects, visual.roadSigns) {
        loadedStyle?.let { updateRoadObjects97(it, roadObjects, visual.roadSigns) }
    }
    val margin = with(LocalDensity.current) { 36.dp.roundToPx() }
    LaunchedEffect(map, pickup, destination, route, choosingPickup, viewport != IntSize.Zero) {
        val active = map ?: return@LaunchedEffect
        if (choosingPickup || manualZoom != null || (cameraMode != PassengerCamera92.FOLLOW && !routeOverview)) return@LaunchedEffect
        // Wait for the order sheet to settle before fitting the visible part of the map.
        delay(280)
        if (min(viewport.width, viewport.height) < 4 || (cameraMode != PassengerCamera92.FOLLOW && !routeOverview) || manualZoom != null || touching) return@LaunchedEffect
        val points = buildList {
            pickup?.let { add(it.point()) }
            destination?.let { add(it.point()) }
            route.forEach { add(LatLng(it.latitude, it.longitude)) }
        }
        if (points.isEmpty() || (points.all { it == points.first() } && cursorPoint != null)) return@LaunchedEffect
        // Address/route preview is a separate north-up mode; GPS cannot immediately overwrite the overview.
        routeOverview = true
        cameraMode = PassengerCamera92.NORTH
        active.moveCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition)
            .bearing(0.0).padding(0.0,0.0,0.0,0.0).build()))
        val update = if (points.all { it == points.first() }) {
            CameraUpdateFactory.newLatLngZoom(points.first(), visual.standardZoom)
        } else {
            val padding = min(margin, min(viewport.width, viewport.height) / 6)
            CameraUpdateFactory.newLatLngBounds(LatLngBounds.Builder().includes(points).build(), padding)
        }
        active.animateCamera(update)
    }
    Column(modifier) {
        Box(Modifier.fillMaxWidth().weight(1f)) {
            AndroidView(factory = { view }, modifier = Modifier.fillMaxSize().onSizeChanged { viewport = it })
            val brandBottomPx = with(LocalDensity.current) { panelOverlap.roundToPx() }
            LaunchedEffect(map, brandBottomPx) { map?.let { configureMapBrand96(it,context,brandBottomPx) } }
            MapBrand96(Modifier.align(Alignment.BottomStart).padding(start=4.dp,bottom=panelOverlap+8.dp), night)
            androidx.compose.animation.AnimatedVisibility(
                visible = searchingCar && !choosingPickup,
                enter = androidx.compose.animation.fadeIn(androidx.compose.animation.core.tween(220)),
                exit = androidx.compose.animation.fadeOut(androidx.compose.animation.core.tween(220)),
                modifier = Modifier.matchParentSize()
            ) {
                PassengerSearchPulse(Modifier.fillMaxSize())
            }
            Column(
                modifier = Modifier.align(Alignment.BottomStart).padding(start = 8.dp, bottom = panelOverlap + 46.dp, end = 70.dp),
                horizontalAlignment = Alignment.Start
            ) {
                if (!choosingPickup && driverPoint != null) {
                    Surface(shape = RoundedCornerShape(12.dp), shadowElevation = 2.dp) {
                        TextButton(onClick = {
                            routeOverview = false; cameraMode = PassengerCamera92.NORTH; resumeAfter = null
                            map?.animateCamera(CameraUpdateFactory.newLatLngZoom(
                                LatLng(driverPoint.latitude, driverPoint.longitude), 13.0))
                        }) { Text("Показать машину", style = MaterialTheme.typography.bodySmall) }
                    }
                }
                if (status.isNotBlank()) Surface(shape = RoundedCornerShape(10.dp)) {
                    Column(modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)) {
                        Text(status, style = MaterialTheme.typography.bodySmall)
                        if (effective != EffectiveMapSource.UNAVAILABLE) TextButton(onClick = { retry++ }) { Text("Повторить") }
                    }
                }
            }
            if (controlsVisible && compassVisible && mapWindowFocused && !choosingPickup) {
                if (canSelectSearch) Surface(onClick={
                    inspected = null; inspectedEntrance = null; gpsPickupPending = true
                    gpsNotice = "Ожидаем GPS · можно выбрать точку вручную"
                    onChoosePickupAtGps()
                    if (!hasLocationPermission()) permissionRequest.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                    else locationRevision++
                }, modifier=Modifier.align(Alignment.BottomEnd).padding(end=8.dp,bottom=panelOverlap+(if(inspected!=null) 176.dp else 68.dp)).size(48.dp),shape=CircleShape,color=Color(0xF01A3035),border=BorderStroke(1.5.dp,Color(0xFF24D5C2))) {
                    Box(contentAlignment=Alignment.Center) { Icon(Icons.Default.Search,"Выбрать место подачи по GPS",Modifier.size(25.dp),tint=Color.White) }
                }
                val compassColor = when(cameraMode) {
                    PassengerCamera92.FOLLOW -> Color(0xFFFF354F)
                    PassengerCamera92.TARGET -> Color(0xFFFFCE29)
                    else -> Color(0xFF171A1D)
                }
                val pulse = if(cameraMode == PassengerCamera92.FOLLOW) rememberInfiniteTransition(label="VEXA Client compass").animateFloat(
                    initialValue=1f,targetValue=1.14f,animationSpec=infiniteRepeatable(tween(850),RepeatMode.Reverse),label="GPS follow").value else 1f
                Surface(onClick = {
                    val next = if(cameraMode == PassengerCamera92.FOLLOW && cursorPoint == null) PassengerCamera92.FOLLOW else cameraMode.next(compassTarget != null)
                    if (next == PassengerCamera92.FOLLOW && !hasLocationPermission()) {
                        permissionRequest.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION))
                    }
                    routeOverview = false
                    gestureStart = null; resumeAfter = null
                    map?.cancelTransitions()
                    if (next == PassengerCamera92.TARGET) targetZoom = map?.cameraPosition?.zoom ?: visual.standardZoom
                    else targetZoom = null
                    cameraMode = next
                    cameraRevision++
                    if (next == PassengerCamera92.FOLLOW) {
                        if (cursorPoint == null) { gpsNotice = "Ожидаем GPS…"; locationRevision++ }
                        // Manual gesture zoom stays selected on automatic recenter; explicit compass returns to standard.
                        manualZoom = null
                    } else if (next == PassengerCamera92.NORTH) {
                        map?.let { active -> active.animateCamera(CameraUpdateFactory.newCameraPosition(CameraPosition.Builder(active.cameraPosition).bearing(0.0).tilt(0.0).padding(0.0,0.0,0.0,0.0).build()),450) }
                    }
                }, modifier=Modifier.align(Alignment.BottomEnd).padding(end=8.dp,bottom=panelOverlap+(if(inspected!=null) 120.dp else 12.dp)).size(48.dp),
                    shape=CircleShape,color=Color(0xF01A3035),border=BorderStroke(1.dp,if(cameraMode==PassengerCamera92.FOLLOW) Color(0xFFFF4B55) else if(cameraMode==PassengerCamera92.TARGET) Color(0xFFFFCE29) else Color(0xFF82999D))) {
                    Box(contentAlignment=Alignment.Center) {
                        Canvas(Modifier.size(25.dp).rotate(if(cameraMode==PassengerCamera92.FOLLOW) 0f else -cameraBearing.toFloat()).graphicsLayer { scaleX=pulse;scaleY=pulse }.semantics { contentDescription=when(cameraMode){
                            PassengerCamera92.FOLLOW -> "Слежение. Переключить на север"
                            PassengerCamera92.TARGET -> "Камера на метке. Вернуться к курсору"
                            PassengerCamera92.NORTH -> "Север сверху"
                            PassengerCamera92.MANUAL -> "Вернуться к курсору"
                        } }) {
                            val arrow=ComposePath().apply { moveTo(size.width*.5f,size.height*.06f);lineTo(size.width*.90f,size.height*.91f);lineTo(size.width*.5f,size.height*.72f);lineTo(size.width*.10f,size.height*.91f);close() }
                            drawPath(arrow,compassColor)
                            drawPath(arrow,Color(0xFFF0FAFA),style=Stroke(1.dp.toPx()))
                        }
                    }
                }
                if(gpsNotice.isNotBlank()) Text(gpsNotice,Modifier.align(Alignment.BottomCenter).padding(start=64.dp,end=64.dp,bottom=panelOverlap+8.dp),style=MaterialTheme.typography.bodySmall)
            }
            inspected?.takeIf { controlsVisible && !choosingPickup }?.let { item ->
                Surface(Modifier.align(Alignment.BottomCenter).padding(start=8.dp,end=8.dp,bottom=panelOverlap+8.dp).fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(8.dp)) {
                        Text(item.name, style = MaterialTheme.typography.titleSmall)
                        if (details.isNotBlank()) Text(details, style = MaterialTheme.typography.bodySmall)
                        if (canSelectSearch) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            PassengerYellowAddressButton(passengerMapAction98(false), Modifier.weight(1f), destination = false, onClick={
                                cameraMode = if(destination != null && manualZoom == null) PassengerCamera92.FOLLOW else PassengerCamera92.NORTH
                                onSelectSearch(item,false,inspectedEntrance); inspected=null; inspectedEntrance=null
                            })
                            PassengerYellowAddressButton(passengerMapAction98(true), Modifier.weight(1f), destination = true, onClick={
                                cameraMode = if(pickup != null && manualZoom == null) PassengerCamera92.FOLLOW else PassengerCamera92.NORTH
                                onSelectSearch(item,true,null); inspected=null; inspectedEntrance=null
                            })
                        }
                        TextButton(onClick = { if(cameraMode==PassengerCamera92.TARGET) cameraMode=PassengerCamera92.NORTH; inspected = null; inspectedEntrance = null }) { Text("Закрыть") }
                    }
                }
            }
            if (choosingPickup) {
                if (gpsPickupPending) Text(gpsNotice.ifBlank { "Ожидаем GPS · можно выбрать точку вручную" }, Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(12.dp), style = MaterialTheme.typography.bodySmall)
                // The dot and the MapLibre camera target share the exact center of the MapView.
                Canvas(Modifier.align(Alignment.Center).size(22.dp)) {
                    drawCircle(Color.White, radius = 8.dp.toPx())
                    drawCircle(Color(0xFF104B48), radius = 8.dp.toPx(), style = Stroke(2.dp.toPx()))
                    drawCircle(Color(0xFF008579), radius = 3.dp.toPx())
                }
            }
        }
        if (choosingPickup) {
            Surface(
                modifier = Modifier.align(Alignment.CenterHorizontally).navigationBarsPadding().padding(12.dp).widthIn(max = 480.dp).fillMaxWidth(),
                shape = RoundedCornerShape(20.dp), shadowElevation = 6.dp
            ) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(if (pickingDestination) "Куда" else "Откуда", style = MaterialTheme.typography.titleMedium)
                    Text(inspected?.name ?: "Передвиньте карту или нажмите на нужный объект.",
                        style = MaterialTheme.typography.bodySmall, maxLines = 2)
                    PassengerYellowAddressButton(
                        if (!hasMapData && status.isBlank()) "Загрузка карты…" else passengerMapAction98(pickingDestination),
                        modifier = Modifier.fillMaxWidth(),
                        destination = pickingDestination.takeIf { hasMapData || status.isNotBlank() },
                        enabled = canSelectSearch && hasMapData && loadedStyle != null && viewport != IntSize.Zero,
                        onClick = {
                            val chosen = inspected
                            if (chosen != null) {
                                onConfirmPickup(chosen, if (pickingDestination) null else inspectedEntrance)
                            } else {
                                val center = PointF(view.width / 2f, view.height / 2f)
                                map?.projection?.fromScreenLocation(center)?.let { target ->
                                    val label = String.format(Locale.ROOT, "Точка на карте (%.5f, %.5f)", target.latitude, target.longitude)
                                    onConfirmPickup(AddressResult(label, target.latitude, target.longitude), null)
                                }
                            }
                        })
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        TextButton(onClick = onCancelPickup) { Text("Отмена") }
                        TextButton(onClick = onEditPickupAddress, enabled = canSelectSearch) { Text("Ввести адрес") }
                    }
                }
            }
        }
    }
}

private fun AddressResult.point() = LatLng(latitude, longitude)
