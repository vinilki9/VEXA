package ru.vexa.driver

import android.content.Context
import android.graphics.BitmapFactory
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*

/** FIX55: local category sprites; no network request during rendering. */
internal object DriverPoiIcons {
    fun apply(context: Context, style: Style) {
        val files = context.assets.list("vexa_poi") ?: return
        val classification = context.assets.open("vexa_poi/classification.json").bufferedReader().use { Expression.raw(it.readText()) }
        files.filter { it.endsWith(".png") }.forEach { file ->
            val bitmap = context.assets.open("vexa_poi/$file").use { BitmapFactory.decodeStream(it) } ?: return@forEach
            style.addImage("vexa-poi-${file.removeSuffix(".png")}", bitmap)
        }
        listOf("poi-labels" to "poi-points", "vexa-detail-labels" to "vexa-detail-points").forEach { (labelId, pointId) ->
            val layer = style.getLayer(labelId) as? SymbolLayer ?: return@forEach
            layer.setProperties(
                iconImage(classification), iconSize(0.75f), iconAnchor("center"),
                iconAllowOverlap(false), iconIgnorePlacement(false), iconOptional(false),
                textOptional(true), textAnchor("top"), textOffset(arrayOf(0f, 1.25f)),
                textAllowOverlap(false), textIgnorePlacement(false),
                iconPitchAlignment("viewport"), iconRotationAlignment("viewport")
            )
            if (pointId == "vexa-detail-points") {
                // Preserve entrance markers, which use their own label layer.
                (style.getLayer(pointId) as? org.maplibre.android.style.layers.CircleLayer)?.setProperties(
                    circleOpacity(Expression.raw("""["case",["==",["get","kind"],"entrance"],1,0]""")),
                    circleStrokeOpacity(Expression.raw("""["case",["==",["get","kind"],"entrance"],1,0]"""))
                )
            } else {
                style.getLayer(pointId)?.setProperties(visibility("none"))
            }
        }
    }
}
