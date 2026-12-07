package ru.vexa.client

import kotlin.math.floor
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.withContext
import org.maplibre.android.geometry.LatLngBounds
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.Style
import org.maplibre.android.style.sources.GeoJsonSource
import ru.vexa.offline.OfflineMbtilesServer

/** The package index stores whole 0.01 degree cells. Reuse them while panning within the same cells. */
internal suspend fun loadPassengerYards(
    map: MapLibreMap,
    style: Style,
    offline: OfflineMbtilesServer,
    region: String?
) {
    val source = style.getSourceAs<GeoJsonSource>("vexa-detail") ?: return
    callbackFlow<LatLngBounds?> {
        fun publishBounds() {
            trySend(if (map.cameraPosition.zoom >= 17.0) map.projection.visibleRegion.latLngBounds else null)
        }
        val listener = MapLibreMap.OnCameraIdleListener { publishBounds() }
        map.addOnCameraIdleListener(listener)
        publishBounds()
        awaitClose { map.removeOnCameraIdleListener(listener) }
    }.distinctUntilChangedBy { bounds ->
        bounds?.let {
            listOf(it.latitudeSouth, it.longitudeWest, it.latitudeNorth, it.longitudeEast)
                .map { value -> floor(value * 100).toInt() }
        }
    }.collectLatest { bounds ->
        val geoJson = if (bounds == null) {
            """{"type":"FeatureCollection","features":[]}"""
        } else withContext(Dispatchers.IO) {
            offline.detailGeoJson(region, bounds.latitudeSouth, bounds.longitudeWest, bounds.latitudeNorth, bounds.longitudeEast)
        }
        if (map.style === style) source.setGeoJson(geoJson)
    }
}
