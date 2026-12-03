package ru.vexa.driver

import ru.vexa.offline.NavPoint
import ru.vexa.offline.RoadEdge
import ru.vexa.offline.RouteMatcher
import ru.vexa.offline.distanceMeters
import kotlin.math.abs

/** Pure camera / display-only rules. No effect on reported GPS or trip state. */
internal object CameraControl76 {
    fun zoom(value: Double): Double = if (value.isFinite()) value.coerceIn(2.0, 22.0) else 16.5
    private fun normalize(value: Double): Double = ((value % 360.0) + 360.0) % 360.0
    fun bearing(northUp: Boolean, course: Double?, fallback: Double): Double =
        if (northUp) 0.0 else normalize(course?.takeIf { it.isFinite() } ?: fallback.takeIf { it.isFinite() } ?: 0.0)
    fun northArrow(mapBearing: Double): Double = -normalize(mapBearing.takeIf { it.isFinite() } ?: 0.0)
    fun topPadding(height: Int, panelOpen: Boolean): Double = height.coerceAtLeast(0) * if (panelOpen) 0.40 else 0.64

    /** Project only onto a recently confirmed directed segment, never jump to a different road.
     * No dead reckoning: the projection is based on the received fix, not predicted motion. */
    fun weakRoadLock(fix: NavPoint, accuracy: Double, road: RoadEdge?, previous: NavPoint?, ageSeconds: Double,
                     speed: Double?, heading: Double?): NavPoint? {
        if (road == null || previous == null || !road.accessibleByCar || accuracy !in 35.0..75.0 ||
            !ageSeconds.isFinite() || ageSeconds !in 0.001..8.0) return null
        val velocity = speed?.takeIf { it.isFinite() && it >= 0.0 } ?: return null
        if (velocity > 65.0) return null
        val roadBearing = road.bearingDegrees
        if (velocity >= 2.5 && heading != null && heading.isFinite() && roadBearing != null && roadBearing.isFinite()) {
            val difference = abs(normalize(heading - roadBearing + 180.0) - 180.0)
            if (difference > 50.0) return null
        }
        val projection = RouteMatcher.project(fix, road.points) ?: return null
        if (projection.deviationMeters > accuracy.coerceAtMost(55.0)) return null
        val movement = distanceMeters(previous, projection.point)
        if (movement > velocity * ageSeconds + 8.0 || movement > 90.0) return null
        if (velocity < 1.0) return previous
        val before = RouteMatcher.project(previous, road.points) ?: return null
        if (projection.segmentIndex < before.segmentIndex ||
            (projection.segmentIndex == before.segmentIndex && projection.fraction + 0.015 < before.fraction)) return null
        return projection.point
    }
}
