package ru.vexa.offline

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.background
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.maplibre.android.maps.Style
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.style.layers.FillLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.sources.GeoJsonSource
import org.json.JSONArray
import org.json.JSONObject

/** Preserve native data attribution dialog; replace only the engine wordmark. */
fun configureMapBrand96(map: MapLibreMap, context: Context, bottomPx: Int) {
    val density = context.resources.displayMetrics.density
    map.uiSettings.setLogoEnabled(false)
    map.uiSettings.setAttributionEnabled(true)
    map.uiSettings.setAttributionMargins((116*density).toInt(), 0, 0, bottomPx + (8*density).toInt())
}

@Composable
fun MapBrand96(modifier: Modifier = Modifier, night: Boolean = true) {
    val ink = if (night) Color.White else Color(0xFF16353A)
    val halo = if (night) Color(0xFF10262A) else Color(0xFFF9F8E9)
    val textStyle = TextStyle(shadow = Shadow(halo, Offset(0f,1f), 3f))
    Row(modifier.padding(horizontal=3.dp, vertical=2.dp), verticalAlignment=Alignment.CenterVertically) {
        Icon(Icons.Default.LocationOn, null, Modifier.size(15.dp), tint=ink)
        Column {
            Row { Text("VEXA ",color=ink,fontWeight=FontWeight.Bold,fontSize=11.sp,style=textStyle); Text("MAP",color=if(night) Color(0xFF24D5C2) else Color(0xFF087C74),fontWeight=FontWeight.Bold,fontSize=11.sp,style=textStyle) }
            // Visible compact data credit, with native attribution dialog still enabled.
            Text("© OpenStreetMap",color=ink,fontSize=9.sp,style=textStyle)
        }
    }
}

/** Decorative canopy texture, not surveyed positions of individual trees. */
fun Style.installCanopy96(context: Context, night: Boolean) {
    val image = "vexa-canopy97"
    val bitmap = BitmapFactory.decodeResource(context.resources, if(night) R.drawable.vexa_canopy97_night else R.drawable.vexa_canopy97_day)
    bitmap.density = android.util.DisplayMetrics.DENSITY_DEFAULT
    addImage(image, bitmap)
    val woody = Expression.raw("""["match",["coalesce",["get","class"],["get","landuse"],["get","natural"],""],["forest","wood","trees","woodland","orchard"],true,false]""")
    for (baseId in listOf("landcover","landuse","park-fill")) {
        val base = getLayer(baseId) as? FillLayer ?: continue
        val id = "vexa-canopy97-$baseId"
        if (getLayer(id) != null) continue
        val layer = FillLayer(id,base.sourceId).withSourceLayer(base.sourceLayer)
            .withProperties(fillPattern(image), fillOpacity(Expression.raw("""["interpolate",["linear"],["zoom"],15,0.12,16,0.72,17,0.94]""")))
        layer.setMinZoom(15f)
        if (baseId != "park-fill") layer.setFilter(woody)
        addLayerAbove(layer,baseId)
    }
}

private fun routeWidth96(factor: Double): Expression {
    val stops = listOf(5 to 0.4,10 to 0.8,12 to 1.6,13 to 3.2,14 to 4.5,15 to 6.0,16 to 9.0,17 to 13.0,18 to 18.0,19 to 24.0,20 to 30.0,22 to 30.0)
    val raw = JSONArray().put("interpolate").put(JSONArray().put("linear")).put(JSONArray().put("zoom"))
    stops.forEach { (zoom,width) -> raw.put(zoom).put(width*factor) }
    return Expression.raw(raw.toString())
}
/** All strokes share identical route geometry; no changes to routing. */
fun Style.updateGreenRoute96(sourceId: String, points: List<Pair<Double,Double>>, belowFallback: String? = null) {
    val source = getSourceAs<GeoJsonSource>(sourceId) ?: GeoJsonSource(sourceId).also { addSource(it) }
    fun add(id: String, factor: Double, color: String, opacity: Float, blur: Float) {
        if(getLayer(id)!=null) return
        val layer=LineLayer(id,sourceId).withProperties(lineCap("round"),lineJoin("round"),lineWidth(routeWidth96(factor)),lineColor(color),lineOpacity(opacity),lineBlur(blur),lineOffset(0f))
        val anchor=listOfNotNull("street-labels",belowFallback).firstOrNull { getLayer(it)!=null }
        if(anchor!=null) addLayerBelow(layer,anchor) else addLayer(layer)
    }
    add("vexa-route-glow96",1.30,"#45F52C",.32f,3f)
    add("vexa-route-neon-edge",1.0,"#227C36",.94f,0f)
    add("vexa-route-soft-top",.76,"#45F52C",1f,0f)
    val features=JSONArray()
    if(points.size>1) {
        val coords=JSONArray(); points.forEach { (lat,lon) -> coords.put(JSONArray().put(lon).put(lat)) }
        features.put(JSONObject().put("type","Feature").put("properties",JSONObject()).put("geometry",JSONObject().put("type","LineString").put("coordinates",coords)))
    }
    source.setGeoJson(JSONObject().put("type","FeatureCollection").put("features",features).toString())
}

fun Style.updateFinish96(context: Context, id: String, points: List<Pair<Double,Double>>) {
    val source=getSourceAs<GeoJsonSource>(id) ?: GeoJsonSource(id).also { addSource(it) }
    if(getLayer(id)==null) {
        val density=context.resources.displayMetrics.density
        val original=BitmapFactory.decodeResource(context.resources,R.drawable.vexa_finish96)
        val bitmap=Bitmap.createScaledBitmap(original,(38*density).toInt().coerceAtLeast(1),(42*density).toInt().coerceAtLeast(1),true)
        bitmap.density=context.resources.displayMetrics.densityDpi
        addImage(id,bitmap)
        addLayer(SymbolLayer(id,id).withProperties(iconImage(id),iconAnchor("bottom"),iconAllowOverlap(true),iconIgnorePlacement(true),iconPitchAlignment("viewport"),iconRotationAlignment("viewport")))
    }
    val features=JSONArray()
    points.forEach { (lat,lon) -> features.put(JSONObject().put("type","Feature").put("properties",JSONObject()).put("geometry",JSONObject().put("type","Point").put("coordinates",JSONArray().put(lon).put(lat)))) }
    source.setGeoJson(JSONObject().put("type","FeatureCollection").put("features",features).toString())
}
