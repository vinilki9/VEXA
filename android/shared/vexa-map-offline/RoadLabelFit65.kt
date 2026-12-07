package ru.vexa.offline

import org.json.JSONArray

/** FIX67: preserve FIX66 road geometry; independent street typography.
 * Ground-aligned text, no halo. The em includes ascender/descender space;
 * actual ink height differs by font and glyph. The budget is adjustable.
 * This is a layout budget, not a geometric glyph-clipping guarantee.
 */
object RoadLabelFit65 {
    private val classes = listOf(
        listOf("motorway", "trunk", "motorway_link", "trunk_link"),
        listOf("primary", "secondary", "primary_link", "secondary_link"),
        listOf("tertiary", "tertiary_link", "minor", "unclassified"),
        listOf("residential", "living_street")
    )
    private val stops = listOf(
        5 to doubleArrayOf(0.504, 0.504, 0.35, 0.15, 0.05),
        9 to doubleArrayOf(1.3, 1.0, 0.65, 0.3, 0.05),
        10 to doubleArrayOf(1.68, 1.4, 1.0, 0.4, 0.05),
        12 to doubleArrayOf(4.0, 3.0, 2.0, 1.0, 0.15),
        13 to doubleArrayOf(7.0, 5.5, 4.0, 2.3, 0.4),
        14 to doubleArrayOf(10.0, 8.0, 5.5, 3.5, 1.0),
        15 to doubleArrayOf(16.0, 13.0, 9.0, 6.0, 2.0),
        16 to doubleArrayOf(22.0, 18.0, 13.0, 9.0, 3.5),
        17 to doubleArrayOf(30.0, 25.0, 18.0, 13.0, 5.0),
        18 to doubleArrayOf(40.0, 33.0, 25.0, 18.0, 7.0),
        19 to doubleArrayOf(52.0, 43.0, 33.0, 24.0, 10.0),
        20 to doubleArrayOf(65.0, 54.0, 42.0, 32.0, 14.0),
        22 to doubleArrayOf(65.0, 54.0, 42.0, 32.0, 14.0)
    )
    private val requested = doubleArrayOf(20.0, 19.0, 18.0, 16.0, 15.0)
    /** Absolute style-pixel values at a zoom; custom points interpolate between neighbouring knots. */
    fun values(zoom: Double, scale: Float = 1f, profile: String = "{}"): List<Float> {
        val knots = knots(scale, profile)
        val lo = knots.lastOrNull { it.first <= zoom } ?: knots.first()
        val hi = knots.firstOrNull { it.first >= zoom } ?: knots.last()
        val t = if (hi.first == lo.first) 0.0 else ((zoom-lo.first)/(hi.first-lo.first)).coerceIn(0.0,1.0)
        return lo.second.zip(hi.second).map { (a,b) -> (a+(b-a)*t).toFloat() }
    }
    private fun knots(scale: Float, profile: String): List<Pair<Double,List<Double>>> {
        val f = scale.toDouble().coerceIn(75.0/180.0,250.0/180.0)
        val map = sortedMapOf<Double,List<Double>>()
        for ((z,w) in stops) map[z.toDouble()] = w.toList() + w.mapIndexed { i,x -> minOf(x*(1.2075*f).coerceIn(.35,1.25),requested[i]*1.15*f) }
        val json = runCatching { org.json.JSONObject(profile) }.getOrNull()
        if (json != null) for (key in json.keys()) {
            val z = key.toDoubleOrNull() ?: continue
            if (!z.isFinite() || z !in 0.0..22.0) continue
            val row = json.optJSONArray(key) ?: continue
            if (row.length()!=10) continue
            val a = (0..9).map { row.optDouble(it,Double.NaN) }
            if (a.any { !it.isFinite() }) continue
            map[z] = a.mapIndexed { i,x -> x.coerceIn(if(i<5) .05 else 0.0,if(i<5) 65.0 else 40.0) }
        }
        return map.toList()
    }
    private fun expression(mode: Int, scale: Float = 1f, profile: String = "{}"): String {
        val result = JSONArray().put("interpolate").put(JSONArray().put("linear")).put(JSONArray().put("zoom"))
        for ((zoom, row) in knots(scale,profile)) {
            val values = (0..4).map { i -> when(mode) { 1 -> row[i]/.88; 2 -> minOf(row[i+5],row[i]*1.25); else -> row[i] } }
            val match = JSONArray().put("match").put(JSONArray("""["coalesce",["get","class"],["get","highway"],""]"""))
            for (i in classes.indices) match.put(JSONArray(classes[i])).put(values[i])
            match.put(values.last()); result.put(zoom).put(match)
        }
        return result.toString()
    }
    fun fill(profile: String = "{}"): String = expression(0,profile=profile)
    fun casing(profile: String = "{}"): String = expression(1,profile=profile)
    fun text(scale: Float = 1f, profile: String = "{}"): String = expression(2,scale,profile)
}
