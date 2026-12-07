package ru.vexa.driver

import ru.vexa.offline.NavPoint
import ru.vexa.offline.RouteMatcher
import ru.vexa.offline.distanceMeters
import kotlin.math.*

internal data class StreetGeometry(val name: String?, val points: List<NavPoint>)

/** A conservative name resolver; never changes the GPS fix, graph or route. */
internal object CurrentStreetMatching {
    private fun heading(a: NavPoint, b: NavPoint): Double = Math.toDegrees(atan2(
        (b.longitude - a.longitude) * cos(Math.toRadians(a.latitude)), b.latitude - a.latitude))
    private fun angle(a: Double, b: Double): Double = abs(((a - b + 540.0) % 360.0) - 180.0)
    private fun axis(a: Double, b: Double): Double = angle(a, b).let { min(it, 180.0 - it) }

    /** Join the separate transportation_name lines to actual road geometry, not to label positions.
     * A nearby parallel road or crossing is not sufficient. Unmatched/ambiguous roads remain unnamed. */
    fun attachNames(fix: NavPoint, roads: List<StreetGeometry>, names: List<StreetGeometry>): List<StreetGeometry> {
        return roads.map { road ->
            if (!road.name.isNullOrBlank()) return@map road
            val rp = RouteMatcher.project(fix, road.points) ?: return@map road
            if (rp.deviationMeters > 28.0) return@map road
            val a = road.points[rp.segmentIndex]; val b = road.points[rp.segmentIndex+1]
            val length = distanceMeters(a,b)
            if (length < 4.0) return@map road
            val direction = heading(a,b)
            val lo = (rp.fraction-6.0/length).coerceIn(0.0,1.0)
            val hi = (rp.fraction+6.0/length).coerceIn(0.0,1.0)
            if ((hi-lo)*length < 4.0) return@map road
            fun at(t:Double) = NavPoint(a.latitude+(b.latitude-a.latitude)*t, a.longitude+(b.longitude-a.longitude)*t)
            val candidates = names.mapNotNull { named ->
                val name = named.name?.trim()?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                val np = RouteMatcher.project(rp.point,named.points) ?: return@mapNotNull null
                val na=named.points[np.segmentIndex]; val nb=named.points[np.segmentIndex+1]
                if (distanceMeters(na,nb)<0.5 || axis(direction,heading(na,nb))>20.0 || np.deviationMeters>2.0) return@mapNotNull null
                if (listOf(at(lo),at(hi)).any { (RouteMatcher.project(it,named.points)?.deviationMeters ?: Double.POSITIVE_INFINITY)>2.0 }) return@mapNotNull null
                name
            }.distinct()
            road.copy(name=candidates.singleOrNull())
        }
    }

    fun resolve(fix: NavPoint, accuracy: Double, course: Double?, route: List<NavPoint>,
                roads: List<StreetGeometry>, snapped: NavPoint? = null): String? {
        if (!accuracy.isFinite() || accuracy !in 0.0..25.0) return null
        val rp = RouteMatcher.project(fix, route)
        val routeDirection = rp?.takeIf { it.deviationMeters <= min(22.0, max(8.0, accuracy * 1.4)) }?.let {
            val a = route[it.segmentIndex]; val b = route[it.segmentIndex + 1]
            if (distanceMeters(a,b) >= 0.5) heading(a,b) else null
        }
        if (course != null && !course.isFinite()) return null
        if (routeDirection != null && course != null && angle(course, routeDirection) > 65.0) return null
        val direction = routeDirection ?: course
        val base = if (routeDirection != null) rp.point else fix
        val anchor = snapped?.takeIf { distanceMeters(it, fix) <= min(25.0, max(8.0, accuracy * 1.5)) &&
            distanceMeters(it, base) <= 10.0 } ?: base
        val ranked = roads.mapNotNull { road ->
            val p = RouteMatcher.project(anchor, road.points) ?: return@mapNotNull null
            val a = road.points[p.segmentIndex]; val b = road.points[p.segmentIndex + 1]
            if (distanceMeters(a,b) < 0.5) return@mapNotNull null
            val da = direction?.let { axis(it, heading(a,b)) } ?: 0.0
            val rawDistance = RouteMatcher.project(fix, road.points)?.deviationMeters ?: return@mapNotNull null
            if (da > 35.0 || p.deviationMeters > 10.0 || rawDistance > min(28.0, max(8.0, accuracy * 1.6))) return@mapNotNull null
            road.name?.trim()?.takeIf { it.isNotBlank() } to (p.deviationMeters + rawDistance * 0.35 + da * 0.12)
        }.groupBy { it.first }.map { (name, matches) -> name to matches.minOf { it.second } }.sortedBy { it.second }
        val best = ranked.firstOrNull() ?: return null
        // Unknown/unnamed road geometry is also a competitor; do not borrow its neighbour's name.
        if (ranked.getOrNull(1)?.let { it.second - best.second < max(3.0, accuracy * 0.25) } == true) return null
        return best.first
    }
}
