package ru.vexa.offline

import java.util.PriorityQueue
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

/** Read-only, bounded road-graph search. No straight-line route substitution. */
data class OfflineNode(val id: Long, val latitude: Double, val longitude: Double)
data class OfflineEdge(val from: Long, val to: Long, val meters: Double, val seconds: Double)
/** A restriction applies to two consecutive directed arcs through a via node. */
data class OfflineTurnRestriction(val from: Long, val via: Long, val to: Long)
data class OfflineRoute(val points: List<OfflineNode>, val meters: Double, val seconds: Double,
                        val sourceRegion: String, val startSnapMeters: Double, val endSnapMeters: Double)

object OfflineGraph {
    fun distanceMeters(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val p1 = Math.toRadians(lat1)
        val p2 = Math.toRadians(lat2)
        val dLat = p2 - p1
        val dLon = Math.toRadians(lon2 - lon1)
        val a = sin(dLat / 2).pow(2) + cos(p1) * cos(p2) * sin(dLon / 2).pow(2)
        return 6371000.0 * 2 * asin(min(1.0, sqrt(a.coerceIn(0.0, 1.0))))
    }

    fun findRoute(nodes: List<OfflineNode>, edges: List<OfflineEdge>,
                  startLat: Double, startLon: Double, endLat: Double, endLon: Double,
                  region: String, maxSnapMeters: Double = 350.0,
                  forbiddenTurns: Set<OfflineTurnRestriction> = emptySet()): OfflineRoute? {
        if (nodes.isEmpty() || edges.isEmpty() || !listOf(startLat, startLon, endLat, endLon).all { it.isFinite() }) return null
        val nearestStart = nodes.minByOrNull { distanceMeters(startLat, startLon, it.latitude, it.longitude) } ?: return null
        val nearestEnd = nodes.minByOrNull { distanceMeters(endLat, endLon, it.latitude, it.longitude) } ?: return null
        val snapStart = distanceMeters(startLat, startLon, nearestStart.latitude, nearestStart.longitude)
        val snapEnd = distanceMeters(endLat, endLon, nearestEnd.latitude, nearestEnd.longitude)
        if (snapStart > maxSnapMeters || snapEnd > maxSnapMeters) return null
        val vertices = nodes.associateBy { it.id }
        val adjacency = HashMap<Long, MutableList<OfflineEdge>>()
        edges.forEach { e ->
            if (vertices.containsKey(e.from) && vertices.containsKey(e.to) &&
                e.meters.isFinite() && e.seconds.isFinite() && e.meters > 0 && e.seconds > 0) {
                adjacency.getOrPut(e.from) { mutableListOf() }.add(e)
            }
        }
        // State includes the preceding node; node-only Dijkstra can violate turn restrictions.
        data class State(val previous: Long?, val current: Long)
        val start = State(null, nearestStart.id)
        val best = HashMap<State, Double>()
        val parents = HashMap<State, Pair<State, OfflineEdge>>()
        val queue = PriorityQueue(compareBy<Pair<Double, State>> { it.first })
        best[start] = 0.0
        queue.add(0.0 to start)
        var goal: State? = null
        while (queue.isNotEmpty()) {
            val (cost, state) = queue.remove()
            if (cost > (best[state] ?: Double.POSITIVE_INFINITY)) continue
            if (state.current == nearestEnd.id) { goal = state; break }
            for (edge in adjacency[state.current].orEmpty()) {
                if (state.previous != null && OfflineTurnRestriction(
                        state.previous, state.current, edge.to) in forbiddenTurns) continue
                val nextState = State(state.current, edge.to)
                val nextCost = cost + edge.seconds
                if (nextCost < (best[nextState] ?: Double.POSITIVE_INFINITY)) {
                    best[nextState] = nextCost
                    parents[nextState] = state to edge
                    queue.add(nextCost to nextState)
                }
            }
        }
        var state = goal ?: return null
        val reverse = mutableListOf(vertices[state.current] ?: return null)
        var meters = 0.0
        var steps = 0
        while (state != start) {
            val (parent, edge) = parents[state] ?: return null
            meters += edge.meters
            state = parent
            reverse.add(vertices[state.current] ?: return null)
            if (++steps > parents.size + 1) return null
        }
        return OfflineRoute(reverse.asReversed(), meters, best[goal]!!,
            region, snapStart, snapEnd)
    }

    /** Experimental manual navigation. Snap the destination to a reachable directed road segment,
     * not just a node. Never append an off-road straight line to the selected destination.
     * The caller limits the corridor and number of nodes/edges. Known turn restrictions
     * apply to both complete traversals and the final projected edge.
     */
    fun findRouteToNearestRoad(nodes: List<OfflineNode>, edges: List<OfflineEdge>,
                              startLat: Double, startLon: Double, endLat: Double, endLon: Double,
                              region: String, maxStartSnapMeters: Double = 350.0,
                              maxEndSnapMeters: Double = 5000.0,
                              checkCancelled: () -> Unit = {},
                              forbiddenTurns: Set<OfflineTurnRestriction> = emptySet()): OfflineRoute? {
        if (nodes.isEmpty() || edges.isEmpty() ||
            !listOf(startLat, startLon, endLat, endLon, maxStartSnapMeters, maxEndSnapMeters).all { it.isFinite() } ||
            maxStartSnapMeters <= 0 || maxEndSnapMeters <= 0) return null
        val vertices = nodes.associateBy { it.id }
        val adjacency = HashMap<Long, MutableList<OfflineEdge>>()
        val lonScale = cos(Math.toRadians(endLat)).coerceAtLeast(0.000001)
        data class Snap(val fraction: Double, val point: OfflineNode, val distance: Double)
        fun project(a: OfflineNode, b: OfflineNode): Snap {
            val ax = (a.longitude - endLon) * lonScale
            val ay = a.latitude - endLat
            val dx = (b.longitude - a.longitude) * lonScale
            val dy = b.latitude - a.latitude
            val length2 = dx * dx + dy * dy
            val t = if (length2 > 0.0) (-(ax * dx + ay * dy) / length2).coerceIn(0.0, 1.0) else 0.0
            val point = when (t) {
                0.0 -> a
                1.0 -> b
                else -> OfflineNode(Long.MIN_VALUE, a.latitude + (b.latitude - a.latitude) * t,
                    a.longitude + (b.longitude - a.longitude) * t)
            }
            return Snap(t, point, distanceMeters(endLat, endLon, point.latitude, point.longitude))
        }
        var nearestPossible = Double.POSITIVE_INFINITY
        edges.forEachIndexed { index, edge ->
            if (index % 1024 == 0) checkCancelled()
            val a = vertices[edge.from]
            val b = vertices[edge.to]
            if (a != null && b != null && edge.from != edge.to && edge.meters.isFinite() &&
                edge.seconds.isFinite() && edge.meters > 0 && edge.seconds > 0) {
                adjacency.getOrPut(edge.from) { mutableListOf() }.add(edge)
                nearestPossible = min(nearestPossible, project(a, b).distance)
            }
        }
        if (nearestPossible > maxEndSnapMeters) return null
        val start = adjacency.keys.asSequence().mapNotNull { vertices[it] }
            .minByOrNull { distanceMeters(startLat, startLon, it.latitude, it.longitude) } ?: return null
        val snapStart = distanceMeters(startLat, startLon, start.latitude, start.longitude)
        if (snapStart > maxStartSnapMeters) return null

        // A state includes the preceding node to enforce directed turn restrictions.
        data class State(val previous: Long?, val current: Long)
        val origin = State(null, start.id)
        val costs = HashMap<State, Double>()
        val parents = HashMap<State, Pair<State, OfflineEdge>>()
        val queue = PriorityQueue(compareBy<Pair<Double, State>> { it.first })
        costs[origin] = 0.0
        queue.add(0.0 to origin)
        var bestSnap: Snap? = null
        var bestEdge: OfflineEdge? = null
        var bestState: State? = null
        var bestSeconds = Double.POSITIVE_INFINITY
        var visits = 0
        val epsilon = 0.001 // one millimetre tolerance for floating-point ties
        while (queue.isNotEmpty()) {
            if (visits++ % 256 == 0) checkCancelled()
            val (cost, state) = queue.remove()
            if (cost > (costs[state] ?: Double.POSITIVE_INFINITY)) continue
            val previousBest = bestSnap
            if (previousBest != null && previousBest.distance <= nearestPossible + epsilon && cost > bestSeconds) break
            val a = vertices[state.current] ?: continue
            for (edge in adjacency[state.current].orEmpty()) {
                if (state.previous != null && OfflineTurnRestriction(state.previous, state.current, edge.to) in forbiddenTurns) continue
                val b = vertices[edge.to] ?: continue
                val snap = project(a, b)
                val time = cost + snap.fraction * edge.seconds
                val oldDistance = bestSnap?.distance ?: Double.POSITIVE_INFINITY
                if (snap.distance <= maxEndSnapMeters && (snap.distance < oldDistance - epsilon ||
                        (kotlin.math.abs(snap.distance - oldDistance) <= epsilon && time < bestSeconds))) {
                    bestSnap = snap
                    bestEdge = edge
                    bestState = state
                    bestSeconds = time
                }
                val next = cost + edge.seconds
                val nextState = State(state.current, edge.to)
                if (next < (costs[nextState] ?: Double.POSITIVE_INFINITY)) {
                    costs[nextState] = next
                    parents[nextState] = state to edge
                    queue.add(next to nextState)
                }
            }
        }
        val snap = bestSnap ?: return null
        val edge = bestEdge ?: return null
        var current = bestState ?: return null
        var meters = edge.meters * snap.fraction
        val reverse = mutableListOf(vertices[current.current] ?: return null)
        var steps = 0
        while (current != origin) {
            if (steps++ % 256 == 0) checkCancelled()
            val (parent, traversed) = parents[current] ?: return null
            meters += traversed.meters
            current = parent
            reverse.add(vertices[current.current] ?: return null)
            if (steps > parents.size + 1) return null
        }
        val path = reverse.asReversed().toMutableList()
        if (snap.fraction > 0.0) path.add(snap.point)
        return OfflineRoute(path, meters, bestSeconds, region, snapStart, snap.distance)
    }

}
