package ru.vexa.client

import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression.interpolate
import org.maplibre.android.style.expressions.Expression.linear
import org.maplibre.android.style.expressions.Expression.stop
import org.maplibre.android.style.expressions.Expression.zoom
import org.maplibre.android.style.layers.PropertyFactory.symbolPlacement
import org.maplibre.android.style.layers.PropertyFactory.textAllowOverlap
import org.maplibre.android.style.layers.PropertyFactory.textAnchor
import org.maplibre.android.style.layers.PropertyFactory.textHaloWidth
import org.maplibre.android.style.layers.PropertyFactory.textOffset
import org.maplibre.android.style.layers.PropertyFactory.textPadding
import org.maplibre.android.style.layers.PropertyFactory.textSize
import org.maplibre.android.style.layers.SymbolLayer

/** Adjust the VEXA layers supplied by this style, retaining its fonts, colors and data. */
internal fun Style.applyPassengerLabels() {
    (getLayer("street-labels") as? SymbolLayer)?.setProperties(
        symbolPlacement("line"),
        textHaloWidth(0f), textPadding(3f), textAllowOverlap(false)
    )
    (getLayer("house-numbers") as? SymbolLayer)?.setProperties(
        textSize(interpolate(linear(), zoom(), stop(16, 10), stop(18, 11), stop(20, 12))),
        textHaloWidth(0.6f), textPadding(2f), textAllowOverlap(false)
    )
    for (id in listOf("entrance-labels", "entrances-labels", "vexa-detail-labels")) {
        (getLayer(id) as? SymbolLayer)?.setProperties(
            textSize(interpolate(linear(), zoom(), stop(18, 12), stop(20, 15))),
            textAnchor("top"), textOffset(arrayOf(0f, 0.5f)),
            textHaloWidth(0.6f), textPadding(2f), textAllowOverlap(false)
        )
    }
}
