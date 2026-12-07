package ru.vexa.offline

import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.FillLayer
import org.maplibre.android.style.layers.FillExtrusionLayer
import org.maplibre.android.style.layers.LineLayer
import org.maplibre.android.style.layers.PropertyFactory.*

/** Illustrative roof shades and cartographic shadows, never inferred architectural geometry. */
fun Style.installBuildings97(night: Boolean, threeD: Boolean) {
    val flat = getLayer("buildings-flat") as? FillLayer
    val extruded = getLayer("buildings-3d") as? FillExtrusionLayer
    val source = flat?.sourceId ?: extruded?.sourceId ?: return
    val sourceLayer = flat?.sourceLayer ?: extruded?.sourceLayer ?: return
    val anchor = flat?.id ?: extruded?.id ?: return
    val roof = Expression.raw(if (night) """["match",["coalesce",["get","building"],["get","class"],""],["industrial","warehouse"],"#3D5158",["house","detached","residential","apartments"],"#4D6269",["commercial","retail","office"],"#52656D","#425960"]""" else """["match",["coalesce",["get","building"],["get","class"],""],["industrial","warehouse"],"#B8B8B1",["house","detached","residential","apartments"],"#C7BFB1",["commercial","retail","office"],"#C1C3C0","#C9C4B8"]""")
    if (getLayer("vexa-building-shadow97") == null) {
        val shadow = FillLayer("vexa-building-shadow97", source).withSourceLayer(sourceLayer)
            .withProperties(fillColor(if(night) "#071B20" else "#726B5B"),
                fillOpacity(Expression.raw("""["interpolate",["linear"],["zoom"],15,0.06,17,0.24,20,0.32]""")),
                fillTranslate(arrayOf(2.5f,3.5f)), fillTranslateAnchor("viewport"))
        shadow.setMinZoom(15f)
        addLayerBelow(shadow, anchor)
    }
    val surface = flat ?: FillLayer("vexa-building-base97",source).withSourceLayer(sourceLayer).also {
        it.setMinZoom(13f); addLayerBelow(it,anchor)
    }
    surface.setProperties(fillColor(roof), fillOutlineColor(if(night) "#677F86" else "#A7A194"), fillOpacity(.98f), fillAntialias(true))
    if (!threeD && getLayer("vexa-building-edge97") == null) {
        val edge = LineLayer("vexa-building-edge97", source).withSourceLayer(sourceLayer)
            .withProperties(lineColor(if(night) "#8CA2A6" else "#F8F5EA"), lineWidth(.7f), lineOpacity(.62f), lineJoin("round"))
        edge.setMinZoom(16f); addLayerAbove(edge,surface.id)
    }
    // Use real height/level attributes only; unknown heights retain their flat footprint.
    if (threeD && extruded != null) {
        val height = """["max",0,["to-number",["coalesce",["get","render_height"],["get","height"],["*",["to-number",["get","building:levels"],0],3]],0]]"""
        extruded.setProperties(fillExtrusionColor(roof),fillExtrusionHeight(Expression.raw(height)),
            fillExtrusionBase(Expression.raw("""["min",$height,["max",0,["to-number",["coalesce",["get","render_min_height"],["get","min_height"],0],0]]]""")),
            fillExtrusionVerticalGradient(true))
        extruded.setFilter(Expression.raw("""[">",$height,0]"""))
    }
}
