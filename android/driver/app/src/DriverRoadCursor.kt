package ru.vexa.driver

import ru.vexa.offline.NavPoint
import ru.vexa.offline.RoadEdge
import ru.vexa.offline.RouteMatcher
import ru.vexa.offline.distanceMeters
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** Display-only map matching. Never pass these points to the server or reroute logic. */
internal object DriverRoadCursor {
    data class Match(val key: String, val point: NavPoint, val deviation: Double)
    private data class Candidate(val match: Match, val score: Double, val edge: RoadEdge)

    // The offline v1 graph contains separate directed edges for the same physical segment.
    private fun key(edge: RoadEdge): String {
        val parts = edge.id.split(':')
        if (parts.size == 3) {
            val a = parts[1].toLongOrNull()
            val b = parts[2].toLongOrNull()
            if (a != null && b != null) return "${parts[0]}:${min(a,b)}:${max(a,b)}"
        }
        return edge.id
    }

    fun match(fix: NavPoint, accuracy: Double, speed: Double?, heading: Double?,
              edges: List<RoadEdge>, previous: Match?, filtered: NavPoint? = null): Match? {
        if (!accuracy.isFinite() || accuracy !in 0.0..35.0 || edges.isEmpty()) return null
        val radius = (accuracy * 1.35 + 3.0).coerceIn(10.0, 28.0)
        val moving = speed != null && speed.isFinite() && speed >= 3.0
        val ranked = edges.asSequence().filter { it.accessibleByCar && it.points.size >= 2 }
            .mapNotNull { edge ->
                val p = RouteMatcher.project(fix, edge.points) ?: return@mapNotNull null
                if (p.deviationMeters > radius) return@mapNotNull null
                val roadBearing = edge.bearingDegrees
                val angle = if (moving && heading != null && heading.isFinite() &&
                    roadBearing != null && roadBearing.isFinite())
                    abs(((heading - roadBearing + 540.0) % 360.0) - 180.0) else 0.0
                if (angle > 75.0) return@mapNotNull null
                val k = key(edge)
                // Small continuity preference, not a lock to the previously used road.
                val continuity = if (previous?.key == k) 2.0 else 0.0
                Candidate(Match(k, p.point, p.deviationMeters), p.deviationMeters + angle / 9.0 - continuity, edge)
            }.groupBy { it.match.key }.values.mapNotNull { group -> group.minByOrNull { it.score } }
            .sortedBy { it.score }
        val best = ranked.firstOrNull() ?: return null
        // Adjacent segments meeting at the same point are not a visually different road.
        // Distinct parallel roads or different branches with similar scores are ambiguous.
        val ambiguous = ranked.drop(1).any {
            it.score - best.score < max(5.0, accuracy * 0.5) &&
                distanceMeters(it.match.point, best.match.point) > 3.0
        }
        if (ambiguous) return null
        val result = best.match.let { match ->
            // Smooth longitudinal noise without letting the filter lag into another road.
            val projected = filtered?.let { RouteMatcher.project(it, best.edge.points) }
            if (projected != null && distanceMeters(projected.point, match.point) <=
                (if (moving) 5.0 else 10.0) && distanceMeters(projected.point, fix) <= radius)
                match.copy(point = projected.point) else match
        }
        // Suppress tiny along-road jitter while stationary; never extrapolate a missing fix.
        if (speed != null && speed in 0.0..0.8 && previous?.key == result.key &&
            distanceMeters(previous.point, result.point) <= 2.5 && distanceMeters(previous.point, fix) <= radius) {
            return result.copy(point = previous.point)
        }
        return result
    }
}
