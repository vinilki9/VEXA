package ru.vexa.driver

import org.json.JSONArray
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.BackgroundLayer
import org.maplibre.android.style.layers.FillLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import ru.vexa.offline.MapVisualSettings
import ru.vexa.offline.RoadLabelFit65

/** Runs once on each fresh online/offline vector style. Route, cursor and overlays are not restyled. */
internal fun Style.applyVisual63(v: MapVisualSettings, night: Boolean) {
    if (!night) {
        for (id in listOf("background","vexa-background")) (getLayer(id) as? BackgroundLayer)?.setProperties(backgroundColor("#F5F0D9"))
        (getLayer("landuse") as? FillLayer)?.setProperties(fillColor(Expression.raw("""["match",["coalesce",["get","class"],["get","landuse"],""],["forest","grass","meadow","park","recreation_ground","village_green","orchard","allotments","greenfield"],"#BBD9AC","#F5F0D9"]""")))
    }
    val cls = """["coalesce",["get","class"],["get","highway"],""]"""
    // FIX71: distinct layers allow fractional minzoom without integer layout zoom steps.
    val major = """["motorway","trunk","primary","secondary","motorway_link","trunk_link","primary_link","secondary_link"]"""
    val name = """["to-string",["coalesce",["get","name:ru"],["get","name"],["get","name:latin"],""]]"""
    val f = v.labelScale
    val placeScale = v.placeLabelScale
    // Keep the road fill identical to the label-width budget even with a cached FIX64 online style.
    for (suffix in listOf("", "-bridge", "-tunnel")) {
        (getLayer("roads$suffix") as? LineLayer)?.setProperties(lineWidth(Expression.raw(RoadLabelFit65.fill(v.roadProfile))))
        (getLayer("road-casing$suffix") as? LineLayer)?.setProperties(lineWidth(Expression.raw(RoadLabelFit65.casing(v.roadProfile))))
    }
    for (id in listOf("street-labels", "street-labels-local")) (getLayer(id) as? SymbolLayer)?.apply {
        val isMajor = id == "street-labels"
        setMinZoom(if (isMajor) 11.5f else 14.5f)
        val filter = """["match",$cls,$major,true,false]"""
        setFilter(Expression.raw(if (isMajor) filter else """["!",$filter]"""))
        setProperties(visibility(if(v.streets) "visible" else "none"), symbolPlacement("line"),
            textField(Expression.raw(name)),
            textSize(Expression.raw(RoadLabelFit65.text(v.streetLabelScale,v.roadProfile))),
            symbolSortKey(Expression.raw("""["match",$cls,["motorway","trunk"],0,"primary",1,["secondary","tertiary"],2,["minor","residential","unclassified"],3,4]""")),
            textAnchor("center"), textOffset(arrayOf(0f,0f)), textTranslate(arrayOf(0f,0f)),
            textRotationAlignment("map"),textPitchAlignment("viewport"),textKeepUpright(true),
            textColor(if(night) "#E6EDE7" else "#34483E"),textHaloColor(if(night) "#263B35" else "#FFFDF5"),
            textHaloWidth(0f),textHaloBlur(0f),textMaxAngle(12f),textPadding(4f),symbolSpacing(v.streetSpacing.toFloat()),
            textAllowOverlap(false),textIgnorePlacement(false))
    }
    // Place labels remain available on zoom-out; prioritize cities and towns.
    (getLayer("place-labels") as? SymbolLayer)?.apply {
        setProperties(textSize(Expression.raw("""["match",["coalesce",["get","class"],["get","place"],""],"city",${19*placeScale},"town",${17*placeScale},["village","hamlet"],${15*placeScale},${13*placeScale}]""")),
            symbolSortKey(Expression.raw("""["match",["coalesce",["get","class"],["get","place"],""],"city",0,"town",1,["village","hamlet"],2,["suburb","quarter","neighbourhood"],3,4]""")),
            textHaloColor(if(night) "#263B35" else "#FFFDF5"),textHaloWidth(1.2f),
            textAllowOverlap(false),textIgnorePlacement(false))
    }
    (getLayer("park-labels") as? SymbolLayer)?.setMinZoom(14.5f)
    fun labels(ids:List<String>,size:Float,zoom:Float,show:Boolean,scale:Float=f) {
        ids.forEach { id -> (getLayer(id) as? SymbolLayer)?.apply {
            setMinZoom(zoom); setProperties(visibility(if(show) "visible" else "none"),textSize(size*scale),
                textHaloWidth(.8f),textHaloColor(if(night) "#263B35" else "#FFFDF5"),
                textPadding(2f),textAllowOverlap(false),textIgnorePlacement(false))
        } }
    }
    labels(listOf("house-numbers"),13f,15.5f,v.houses,v.addressLabelScale)
    labels(listOf("entrance-labels","entrances-labels","vexa-entrance-labels"),12f,18f,v.entrances,v.addressLabelScale)
    labels(listOf("poi-labels","vexa-detail-labels"),12f,14.5f,v.poi)
    for (layer in layers.toList()) {
        val id = layer.id.lowercase()
        if(id in listOf("road-center-marking","road-oneway-forward","road-oneway-reverse") || id.contains("lane-mark")) {
            layer.setProperties(visibility(if(v.markings) "visible" else "none")); continue
        }
        val entrance = id.contains("entrance")
        val poi = id.contains("poi") || id.contains("brand") || id == "vexa-detail-points" || id == "vexa-detail-labels"
        if(!entrance && !poi) continue
        if (!(if(entrance) v.entrances else v.poi)) layer.setProperties(visibility("none"))
        when(layer) {
            is SymbolLayer -> {
                // Scale the original layout value, including step/interpolate outputs, not the bitmap pixels.
                val base = layer.iconSize
                if(base.isExpression) {
                    scale63(base.expression.toString(),v.iconScale)?.let { layer.setProperties(iconSize(it)) }
                } else if (layer.iconImage.isExpression || !layer.iconImage.value.isNullOrBlank()) {
                    layer.setProperties(iconSize((base.value ?: 1f)*v.iconScale))
                }
                layer.setProperties(iconAllowOverlap(false),iconIgnorePlacement(false))
            }
            // FIX64: plain circles keep the native style radius (100%).
            // SymbolLayer icons still use the chosen FIX63 multiplier (250% default).
            is CircleLayer -> Unit
        }
    }
    for(id in listOf("roads","road-casing","vexa-yard-roads")) (getLayer(id) as? LineLayer)?.setProperties(lineCap("round"),lineJoin("round"))
}
/** Zoom expressions must remain top-level; multiply the output stops instead. */
private fun scale63(raw:String,f:Float):Expression? = runCatching {
    val x=JSONArray(raw)
    fun mul(v:Any):Any = if(v is Number) v.toDouble()*f else JSONArray().put("*").put(v).put(f.toDouble())
    when(x.optString(0)) {
        "interpolate" -> {for(i in 4 until x.length() step 2) x.put(i,mul(x.get(i)));Expression.raw(x.toString())}
        "step" -> {for(i in 2 until x.length() step 2) x.put(i,mul(x.get(i)));Expression.raw(x.toString())}
        else -> Expression.raw(mul(x).toString())
    }
}.getOrNull()
