package ru.vexa.client

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.maps.Style
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import org.maplibre.android.style.sources.GeoJsonSource

/** FIX94: same shape and dimensions as Driver FIX90/FIX76, with a bottom anchor. */
internal fun updateClientPickupPin94(style: Style, context: Context, pickup: AddressResult?) {
    val id = "vexa-client-pickup94"
    val source = style.getSourceAs<GeoJsonSource>(id) ?: GeoJsonSource(id).also { style.addSource(it) }
    if (style.getLayer(id) == null) {
        val density = context.resources.displayMetrics.density
        val bitmap = android.graphics.Bitmap.createBitmap((25 * density).toInt().coerceAtLeast(1),
            (33 * density).toInt().coerceAtLeast(1), android.graphics.Bitmap.Config.ARGB_8888)
        bitmap.density = context.resources.displayMetrics.densityDpi
        val canvas = android.graphics.Canvas(bitmap)
        canvas.scale(bitmap.width / 32f, bitmap.height / 40f)
        val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
        val path = android.graphics.Path().apply {
            moveTo(16f, 39f); cubicTo(12f, 31f, 1.5f, 23f, 1.5f, 15.5f)
            cubicTo(1.5f, 7.5f, 7.5f, 1.2f, 16f, 1.2f)
            cubicTo(24.5f, 1.2f, 30.5f, 7.5f, 30.5f, 15.5f)
            cubicTo(30.5f, 23f, 20f, 31f, 16f, 39f); close()
        }
        fun fill(color: String) { paint.style = android.graphics.Paint.Style.FILL; paint.color = android.graphics.Color.parseColor(color) }
        fun stroke(width: Float) { paint.style = android.graphics.Paint.Style.STROKE; paint.color = android.graphics.Color.parseColor("#1B2A2F"); paint.strokeWidth = width; paint.strokeJoin = android.graphics.Paint.Join.ROUND }
        fill("#12CFC4"); canvas.drawPath(path, paint)
        stroke(1.2f); canvas.drawPath(path, paint)
        fill("#E7A93B"); canvas.drawCircle(16f, 15.5f, 9.2f, paint)
        stroke(.7f); canvas.drawCircle(16f, 15.5f, 9.2f, paint)
        fill("#FFFFFF"); canvas.drawCircle(16f, 15.5f, 5.5f, paint)
        style.addImage(id, bitmap)
        style.addLayer(SymbolLayer(id, id).withProperties(iconImage(id), iconAnchor("bottom"), iconSize(1f),
            iconAllowOverlap(true), iconIgnorePlacement(true), iconPitchAlignment("viewport"), iconRotationAlignment("viewport")))
    }
    val features = JSONArray()
    listOfNotNull(pickup).forEach { point -> features.put(JSONObject().put("type", "Feature").put("properties", JSONObject())
        .put("geometry", JSONObject().put("type", "Point").put("coordinates", JSONArray().put(point.longitude).put(point.latitude)))) }
    source.setGeoJson(JSONObject().put("type", "FeatureCollection").put("features", features).toString())
}

