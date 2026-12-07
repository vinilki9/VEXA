package ru.vexa.offline

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlin.coroutines.coroutineContext
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.IOException
import kotlin.math.max
import kotlin.math.min

/** Optional VEXA v1 navigation extension tables inside installed raster MBTiles. */
data class OfflinePlace(val name: String, val latitude: Double, val longitude: Double,
                        val region: String, val rank: Int)
data class OfflineNavigationStatus(val addressRegions: Set<String>, val routingRegions: Set<String>)

class OfflineNavigation(context: Context) {
    private val root = File(context.applicationContext.filesDir, "vexa-map/offline")

    private fun installedFiles(): List<Pair<String, File>> = OfflineMapRules.districts.keys.mapNotNull { region ->
        val file = File(root, "$region.mbtiles")
        val marker = File(root, "$region.installed.json")
        val ok = runCatching {
            val meta = JSONObject(marker.readText())
            meta.optString("region_id") == region &&
                OfflineMapRules.validDigest(meta.optString("sha256")) &&
                meta.optLong("size_bytes", -1) == file.length() && file.length() > 0L
        }.getOrDefault(false)
        if (ok && file.isFile) region to file else null
    }

    private fun <T> withRegion(file: File, region: String, strict: Boolean = false, block: (SQLiteDatabase) -> T): T? = try {
        SQLiteDatabase.openDatabase(file.absolutePath, null,
            SQLiteDatabase.OPEN_READONLY or SQLiteDatabase.NO_LOCALIZED_COLLATORS).use { db ->
            val values = HashMap<String, String>()
            db.rawQuery("SELECT name, value FROM metadata WHERE name IN ('vexa_navigation_schema','vexa_region_id')", null).use {
                while (it.moveToNext()) values[it.getString(0)] = it.getString(1)
            }
            if (values["vexa_navigation_schema"] != "v1" || values["vexa_region_id"]?.let(OfflineMapRules::localId) != region) null
            else block(db)
        }
    } catch (tooLarge: IOException) {
        throw tooLarge
    } catch (cancel: kotlinx.coroutines.CancellationException) {
        throw cancel
    } catch (error: Exception) {
        if (strict) throw IOException("Ошибка чтения графа $region: ${error.message}", error)
        null // missing navigation tables, malformed package, etc.
    }

    suspend fun status(): OfflineNavigationStatus = withContext(Dispatchers.IO) {
        val addresses = mutableSetOf<String>()
        val routing = mutableSetOf<String>()
        installedFiles().forEach { (region, file) ->
            withRegion(file, region) { db ->
                db.rawQuery("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('vexa_places','vexa_terms','vexa_nodes','vexa_edges')", null).use { cursor ->
                    val tables = mutableSetOf<String>()
                    while (cursor.moveToNext()) tables.add(cursor.getString(0))
                    if (tables.containsAll(setOf("vexa_places", "vexa_terms"))) addresses.add(region)
                    if (tables.containsAll(setOf("vexa_nodes", "vexa_edges"))) routing.add(region)
                }
            }
        }
        OfflineNavigationStatus(addresses, routing)
    }

    /** Nearby directed road edges from an installed v1 graph. No invented layer/legality metadata. */
    suspend fun nearbyRoadEdges(latitude: Double, longitude: Double, radiusMeters: Double = 120.0,
                                limit: Int = 160): List<RoadEdge> = withContext(Dispatchers.IO) {
        if (!latitude.isFinite() || !longitude.isFinite() || latitude !in -90.0..90.0 ||
            longitude !in -180.0..180.0 || radiusMeters !in 10.0..250.0) return@withContext emptyList()
        val latDelta = radiusMeters / 111_195.0
        val lonDelta = radiusMeters / (111_195.0 * kotlin.math.cos(Math.toRadians(latitude))
            .coerceAtLeast(0.05))
        val result = ArrayList<RoadEdge>()
        for ((region, file) in installedFiles()) {
            if (result.size >= limit) break
            withRegion(file, region) { db ->
                val rowsLimit = (limit - result.size).coerceIn(1, 200)
                // The v1 schema stores directed source/target edges. Direction is preserved.
                db.rawQuery("SELECT e.source_id,e.target_id,a.latitude,a.longitude,b.latitude,b.longitude " +
                    "FROM vexa_edges e JOIN vexa_nodes a ON a.node_id=e.source_id " +
                    "JOIN vexa_nodes b ON b.node_id=e.target_id " +
                    "WHERE a.latitude BETWEEN ? AND ? AND a.longitude BETWEEN ? AND ? " +
                    "AND b.latitude BETWEEN ? AND ? AND b.longitude BETWEEN ? AND ? LIMIT $rowsLimit",
                    arrayOf((latitude-latDelta).toString(), (latitude+latDelta).toString(),
                        (longitude-lonDelta).toString(), (longitude+lonDelta).toString(),
                        (latitude-latDelta).toString(), (latitude+latDelta).toString(),
                        (longitude-lonDelta).toString(), (longitude+lonDelta).toString())).use { rows ->
                    while (rows.moveToNext()) {
                        val a = NavPoint(rows.getDouble(2), rows.getDouble(3))
                        val b = NavPoint(rows.getDouble(4), rows.getDouble(5))
                        val projection = RouteMatcher.project(NavPoint(latitude, longitude), listOf(a,b))
                        if (projection != null && projection.deviationMeters <= radiusMeters) {
                            val y = Math.toRadians(b.longitude - a.longitude) * kotlin.math.cos(Math.toRadians(b.latitude))
                            val x = Math.toRadians(b.latitude - a.latitude)
                            val bearing = (Math.toDegrees(kotlin.math.atan2(y, x)) + 360.0) % 360.0
                            result.add(RoadEdge("$region:${rows.getLong(0)}:${rows.getLong(1)}",
                                listOf(a,b), bearingDegrees=bearing))
                        }
                    }
                }
            }
        }
        result
    }

    /** Search using pre-normalised prefix tokens; no full-db scan or network request. */
    suspend fun search(query: String, limit: Int = 15): List<OfflinePlace> = withContext(Dispatchers.IO) {
        val tokens = OfflineSearchTerms.tokens(query)
        val lead = tokens.maxByOrNull { it.length } ?: ""
        if (tokens.isEmpty()) return@withContext emptyList()
        val result = mutableListOf<OfflinePlace>()
        for ((region, file) in installedFiles()) {
            withRegion(file, region) { db ->
                db.rawQuery("SELECT DISTINCT p.name,p.latitude,p.longitude,p.rank FROM vexa_terms t " +
                    "JOIN vexa_places p ON p.place_id=t.place_id " +
                    "WHERE t.term >= ? AND t.term < ? ORDER BY p.rank DESC LIMIT 250",
                    arrayOf(lead, lead + "\uffff")).use { rows ->
                    while (rows.moveToNext()) {
                        val name = rows.getString(0)
                        val words = OfflineSearchTerms.tokens(name)
                        if (!tokens.all { t -> words.any { it.startsWith(t) } }) continue
                        val lat = rows.getDouble(1)
                        val lon = rows.getDouble(2)
                        if (lat in -90.0..90.0 && lon in -180.0..180.0) {
                            result.add(OfflinePlace(name, lat, lon, region, rows.getInt(3)))
                        }
                    }
                }
            }
        }
        result.distinctBy { Triple(it.name, it.latitude, it.longitude) }
            .sortedWith(compareByDescending<OfflinePlace> { it.rank }.thenBy { it.name })
            .take(limit.coerceIn(1, 30))
    }

    /** Bounded corridor graph load. Not a full-country navigation engine or guidance system. */
    suspend fun route(startLat: Double, startLon: Double, endLat: Double, endLon: Double,
                      allowNearestDestination: Boolean = false, excludedArc: Pair<Long, Long>? = null): OfflineRoute =
        withContext(Dispatchers.IO) {
            require(startLat in -90.0..90.0 && endLat in -90.0..90.0 &&
                    startLon in -180.0..180.0 && endLon in -180.0..180.0) { "Некорректные координаты" }
            if (OfflineGraph.distanceMeters(startLat, startLon, endLat, endLon) > 200_000) {
                throw IOException("Офлайн-маршруты пока ограничены 200 км. Для дальних поездок используйте онлайн-навигацию.")
            }
            val context = coroutineContext
            val files = installedFiles()
            if (files.isEmpty()) throw IOException("Нет установленных офлайн-карт")
            var recognized = false
            var oversized = false
            var nearRoad = false
            var readError: IOException? = null
            var nearestManual: OfflineRoute? = null
            // Start with a small corridor; expand for detours without raising memory limits.
            for ((region, file) in files) {
                context.ensureActive()
                val result = try {
                    withRegion(file, region, strict = true) { db ->
                        val tables = db.rawQuery("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('vexa_nodes','vexa_edges','vexa_node_rtree','vexa_turn_restrictions')", null).use { rows ->
                            buildSet { while (rows.moveToNext()) add(rows.getString(0)) }
                        }
                        if (!tables.containsAll(setOf("vexa_nodes", "vexa_edges"))) return@withRegion null
                        recognized = true
                        val hasRtree = "vexa_node_rtree" in tables && try {
                            db.rawQuery("SELECT node_id FROM vexa_node_rtree LIMIT 1", null).use { it.moveToFirst() }
                            true
                        } catch (error: android.database.sqlite.SQLiteException) {
                            if (error.message.orEmpty().contains("no such module: rtree", ignoreCase = true)) false
                            else throw error
                        }
                        val cosLat = kotlin.math.cos(Math.toRadians((startLat + endLat) / 2)).coerceAtLeast(0.05)
                        // First try the original search, then a bounded diagonal strip if it overflows.
                        var useStrip = false
                        for ((pad, strip) in listOf(500.0, 1200.0, 2500.0, 5000.0).flatMap { listOf(it to false, it to true) }) {
                            if (strip != useStrip) continue
                            context.ensureActive()
                            val latPad = max(pad / 111195.0, kotlin.math.abs(endLat - startLat) * 0.15)
                            val lonPad = max(pad / (111195.0 * cosLat), kotlin.math.abs(endLon - startLon) * 0.15)
                            val south = min(startLat, endLat) - latPad
                            val north = max(startLat, endLat) + latPad
                            val west = min(startLon, endLon) - lonPad
                            val east = max(startLon, endLon) + lonPad
                            val dx = (endLon - startLon) * cosLat
                            val dy = endLat - startLat
                            val length = kotlin.math.hypot(dx, dy)
                            // Numeric literals are validated coordinates; indexed rectangle remains the first filter.
                            val stripSql = if (strip && length > 1e-8)
                                " AND abs(($dx)*(n.latitude-($startLat))-($dy)*(n.longitude-($startLon))*($cosLat)) <= ${pad / 111195.0 * length} " else ""
                            val nodeSql = if (hasRtree)
                                "SELECT n.node_id,n.latitude,n.longitude FROM vexa_node_rtree r CROSS JOIN vexa_nodes n ON n.node_id=r.node_id " +
                                    "WHERE r.min_lat<=? AND r.max_lat>=? AND r.min_lon<=? AND r.max_lon>=?$stripSql LIMIT 60001"
                            else "SELECT node_id,latitude,longitude FROM vexa_nodes n WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?$stripSql LIMIT 60001"
                            val nodeArgs = if (hasRtree) arrayOf(north.toString(), south.toString(), east.toString(), west.toString())
                                else arrayOf(south.toString(), north.toString(), west.toString(), east.toString())
                            val nodes = ArrayList<OfflineNode>()
                            db.rawQuery(nodeSql, nodeArgs).use { rows ->
                                while (rows.moveToNext()) {
                                    context.ensureActive()
                                    nodes.add(OfflineNode(rows.getLong(0), rows.getDouble(1), rows.getDouble(2)))
                                }
                            }
                            if (nodes.size > 60_000) { oversized = true; if (!strip) { useStrip = true; continue } else break }
                            if (nodes.size < 2) continue
                            if (nodes.none { OfflineGraph.distanceMeters(startLat, startLon, it.latitude, it.longitude) <= 350.0 } ||
                                (!allowNearestDestination && nodes.none { OfflineGraph.distanceMeters(endLat, endLon, it.latitude, it.longitude) <= 350.0 })) continue
                            nearRoad = true
                            val edges = ArrayList<OfflineEdge>()
                            val edgeSql = if (hasRtree)
                                "SELECT e.source_id,e.target_id,e.distance_m,e.duration_s FROM vexa_node_rtree r CROSS JOIN vexa_nodes n ON n.node_id=r.node_id CROSS JOIN vexa_edges e ON e.source_id=r.node_id " +
                                    "WHERE r.min_lat<=? AND r.max_lat>=? AND r.min_lon<=? AND r.max_lon>=?$stripSql LIMIT 240001"
                            else "SELECT e.source_id,e.target_id,e.distance_m,e.duration_s FROM vexa_nodes n JOIN vexa_edges e ON e.source_id=n.node_id " +
                                "WHERE n.latitude BETWEEN ? AND ? AND n.longitude BETWEEN ? AND ?$stripSql LIMIT 240001"
                            db.rawQuery(edgeSql, nodeArgs).use { rows ->
                                while (rows.moveToNext()) {
                                    context.ensureActive()
                                    edges.add(OfflineEdge(rows.getLong(0), rows.getLong(1), rows.getDouble(2), rows.getDouble(3)))
                                }
                            }
                            if (edges.size > 240_000) { oversized = true; if (!strip) { useStrip = true; continue } else break }
                            if (excludedArc != null) edges.removeAll { it.from == excludedArc.first && it.to == excludedArc.second }
                            val forbiddenTurns = HashSet<OfflineTurnRestriction>()
                            if ("vexa_turn_restrictions" in tables) {
                                val nodeIds = nodes.mapTo(HashSet()) { it.id }
                                // Restrict the query to the loaded corridor, including its via nodes.
                                val turnsSql = if (hasRtree)
                                    "SELECT t.from_id,t.via_id,t.to_id FROM vexa_node_rtree r CROSS JOIN vexa_nodes n ON n.node_id=r.node_id CROSS JOIN vexa_turn_restrictions t ON t.via_id=n.node_id " +
                                        "WHERE r.min_lat<=? AND r.max_lat>=? AND r.min_lon<=? AND r.max_lon>=?$stripSql"
                                else "SELECT t.from_id,t.via_id,t.to_id FROM vexa_nodes n JOIN vexa_turn_restrictions t ON t.via_id=n.node_id " +
                                    "WHERE n.latitude BETWEEN ? AND ? AND n.longitude BETWEEN ? AND ?$stripSql"
                                db.rawQuery(turnsSql, nodeArgs).use { rows ->
                                    while (rows.moveToNext()) {
                                        context.ensureActive()
                                        val from = rows.getLong(0); val via = rows.getLong(1); val to = rows.getLong(2)
                                        if (from in nodeIds && via in nodeIds && to in nodeIds) forbiddenTurns.add(OfflineTurnRestriction(from, via, to))
                                    }
                                }
                            }
                            if (allowNearestDestination) {
                                val route = OfflineGraph.findRouteToNearestRoad(nodes, edges, startLat, startLon, endLat, endLon,
                                    region, checkCancelled = { context.ensureActive() }, forbiddenTurns = forbiddenTurns)
                                if (route != null && route.points.isNotEmpty()) {
                                    val best = nearestManual
                                    if (best == null || route.endSnapMeters < best.endSnapMeters - 0.001 ||
                                        (kotlin.math.abs(route.endSnapMeters - best.endSnapMeters) <= 0.001 && route.seconds < best.seconds)) {
                                        nearestManual = route
                                    }
                                    // Keep a valid result even if the next larger corridor exceeds memory limits.
                                    // A close match needs no larger corridor; gaps above 15 m get a wider search.
                                    if (route.endSnapMeters <= 15.0) break
                                }
                            } else {
                                val route = OfflineGraph.findRoute(nodes, edges, startLat, startLon, endLat, endLon, region, forbiddenTurns = forbiddenTurns)
                                if (route != null && route.points.size > 1) return@withRegion route
                            }
                        }
                        null
                    }
                } catch (error: IOException) { readError = error; null }
                if (result != null) return@withContext result
            }
            nearestManual?.let { return@withContext it }
            throw IOException(when {
                oversized -> "Участок слишком плотный для текущего маршрутизатора. Выберите более близкую точку."
                readError != null -> readError.message ?: "Ошибка чтения графа"
                !recognized -> "Нет распознанного графа VEXA v1. Проверьте установленный пакет."
                !nearRoad && allowNearestDestination -> "Нет дорожных узлов в пределах 350 м от начала."
                !nearRoad -> "Нет дорожных узлов в пределах 350 м от начала или назначения."
                allowNearestDestination -> "Нет достижимой дороги рядом с меткой (поиск до 5 км)."
                else -> "Нет связного маршрута между выбранными точками."
            })
        }
}
