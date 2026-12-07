package ru.vexa.offline

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.Closeable
import java.io.File
import java.io.IOException
import java.io.InputStreamReader
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * Read-only localhost renderer adapter for verified, installed MBTiles (raster or vector PBF).
 * PBF requires valid `metadata.json.vector_layers` in the MBTiles file; street labels require
 * locally embedded `vexa_glyphs` ranges or Android-generated local glyphs. NEVER downloads fonts or tiles from the internet.
 * This local HTTP service is only a map tile/glyph provider, not a geocoder or router.
 */
class OfflineMbtilesServer(context: Context) : Closeable {
    private val root = File(context.applicationContext.filesDir, "vexa-map/offline")
    private val visualPrefs = context.applicationContext.getSharedPreferences("vexa_map_visual_fix63", Context.MODE_PRIVATE)
    private data class Pack(
        val id: String, val file: File, val format: String, val attribution: String,
        val minZoom: Int, val maxZoom: Int, val center: Triple<Double, Double, Double>?,
        val layers: Set<String> = emptySet(), val labelsAvailable: Boolean = false, val detailsAvailable: Boolean = false,
        val transportationOneway: Boolean = false
    )
    @Volatile private var packages: List<Pack> = emptyList()
    @Volatile private var listener: ServerSocket? = null
    private var workers: ExecutorService? = null
    private var acceptThread: Thread? = null
    private val guard = Any()

    fun refresh(): Int {
        val list = mutableListOf<Pack>()
        for (id in OfflineMapRules.districts.keys) {
            val file = File(root, "$id.mbtiles")
            val info = File(root, "$id.installed.json")
            if (!file.isFile || !info.isFile) continue
            val valid = runCatching {
                val meta = JSONObject(info.readText())
                meta.optString("region_id") == id &&
                    OfflineMapRules.validDigest(meta.getString("sha256")) &&
                    meta.optLong("size_bytes", -1) == file.length() && file.length() > 0
            }.getOrDefault(false)
            if (!valid) continue
            val pack = runCatching {
                openReadOnly(file).use { db ->
                    val metadata = mutableMapOf<String, String>()
                    db.rawQuery("SELECT name, value FROM metadata", null).use { cursor ->
                        while (cursor.moveToNext()) metadata[cursor.getString(0)] = cursor.getString(1)
                    }
                    val fmt = metadata["format"]?.lowercase()?.let { if (it == "jpeg") "jpg" else it }.orEmpty()
                    if (fmt !in setOf("png", "jpg", "webp", "pbf")) return@use null
                    val min = metadata["minzoom"]?.toIntOrNull()?.coerceIn(0, 22) ?: 0
                    val max = metadata["maxzoom"]?.toIntOrNull()?.coerceIn(0, 22) ?: 18
                    if (min > max) return@use null
                    val center = parseCenter(metadata)
                    if (fmt != "pbf") return@use Pack(id, file, fmt, metadata["attribution"].orEmpty(), min, max, center)
                    // TileJSON layer IDs are authoritative; never assume all vector schemas match.
                    val layerArray = JSONObject(metadata["json"] ?: "{}").optJSONArray("vector_layers")
                        ?: return@use null
                    val layers = mutableSetOf<String>()
                    var transportationOneway = false
                    for (i in 0 until layerArray.length()) {
                        val name = layerArray.optJSONObject(i)?.optString("id").orEmpty()
                        if (name == "transportation") transportationOneway = layerArray.optJSONObject(i)?.optJSONObject("fields")?.has("oneway") == true
                        if (name.matches(Regex("[A-Za-z0-9_-]{1,80}"))) layers.add(name)
                    }
                    if (layers.none { it == "road" || it == "transportation" }) return@use null
                    val fonts = runCatching {
                        db.rawQuery("SELECT range_start FROM vexa_glyphs WHERE fontstack=? AND range_start IN (0,256,1024) " +
                            "AND length(pbf) BETWEEN 1 AND 2097152",
                            arrayOf(FONT_STACK)).use { cursor ->
                            val found = mutableSetOf<Int>()
                            while (cursor.moveToNext()) found.add(cursor.getInt(0))
                            found.containsAll(setOf(0, 256, 1024))
                        }
                    }.getOrDefault(false)
                    Pack(id, file, fmt, metadata["attribution"].orEmpty(), min, max, center, layers, fonts, metadata["vexa_detail_schema"] == "v1" && runCatching {
                        db.rawQuery("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('vexa_detail_features','vexa_detail_cells')", null).use { it.count == 2 }
                    }.getOrDefault(false), transportationOneway)
                }
            }.getOrNull()
            if (pack != null) list.add(pack)
        }
        packages = list
        return list.size
    }

    /** Compatible format-specific query for legacy clients. */
    fun rasterRegionIds(): Set<String> = packages.filter { it.format != "pbf" }.mapTo(mutableSetOf()) { it.id }
    /** Regions with a usable raster or self-contained vector style. */
    fun renderableRegionIds(): Set<String> = packages.mapTo(mutableSetOf()) { it.id }

    fun regionCenter(regionId: String?): Triple<Double, Double, Double>? =
        (packages.firstOrNull { it.id == regionId } ?: packages.firstOrNull())?.center

    fun mapDescription(regionId: String?): String {
        val p = selectPack(regionId) ?: return "Совместимая офлайн-карта не установлена"
        if (p.format != "pbf") return "Растровая карта: ${p.id}. 3D-здания и подписи PBF недоступны."
        val labels = if (p.labelsAvailable) "Подписи из локальных глифов." else "Подписи из системного шрифта."
        val detail = if (p.detailsAvailable) "Дополнительный слой дворовых объектов есть." else "Дополнительный слой дворовых объектов не найден."
        return "Векторная PBF: ${p.id}. Стиль FIX42 (палитра FIX37). Тайлы z${p.minZoom}–${p.maxZoom}. $labels $detail Схематическая разметка: ${if (p.transportationOneway) "transportation/oneway" else "только явное двустороннее движение"}."
    }

    private fun selectPack(regionId: String?): Pack? =
        packages.firstOrNull { it.id == regionId } ?: packages.firstOrNull()

    private fun parseCenter(meta: Map<String, String>): Triple<Double, Double, Double>? {
        val parts = meta["center"]?.split(',')?.mapNotNull(String::toDoubleOrNull)
        if (parts != null && parts.size >= 2 && parts[0] in -180.0..180.0 && parts[1] in -85.0..85.0) {
            return Triple(parts[1], parts[0], parts.getOrNull(2)?.coerceIn(0.0, 18.0) ?: 8.0)
        }
        val bounds = meta["bounds"]?.split(',')?.mapNotNull(String::toDoubleOrNull)
        if (bounds != null && bounds.size == 4 && bounds[0] in -180.0..180.0 &&
            bounds[2] in -180.0..180.0 && bounds[1] in -85.0..85.0 && bounds[3] in -85.0..85.0) {
            val east = if (bounds[2] < bounds[0]) bounds[2] + 360.0 else bounds[2]
            return Triple((bounds[1] + bounds[3]) / 2.0, ((bounds[0] + east) / 2 + 540) % 360 - 180, 6.0)
        }
        return null
    }

    fun start(): String = synchronized(guard) {
        if (listener == null) {
            if (packages.isEmpty()) throw IOException("Нет совместимых MBTiles округа")
            val server = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
            listener = server
            workers = Executors.newFixedThreadPool(3) { task ->
                Thread(task, "vexa-map-offline-tile").apply { isDaemon = true }
            }
            acceptThread = Thread({
                while (!server.isClosed) {
                    try {
                        val socket = server.accept()
                        workers?.execute { socket.use { reply(it) } } ?: socket.close()
                    } catch (_: SocketException) { break }
                    catch (_: IOException) { if (server.isClosed) break }
                }
            }, "vexa-map-offline-listener").apply { isDaemon = true; start() }
        }
        "http://127.0.0.1:${listener!!.localPort}"
    }

    /** Self-contained style: all tile and font requests remain on 127.0.0.1. */
    fun styleJson(origin: String, regionId: String?, buildings3d: Boolean, night: Boolean = false, economy: Boolean = false): String {
        val pack = selectPack(regionId) ?: throw IOException("Выберите установленный округ")
        return if (pack.format == "pbf") vectorStyleJson(origin, pack, buildings3d, night, economy)
               else rasterStyleJson(origin)
    }

    /** The existing multi-district raster source is preserved for backwards compatibility. */
    fun rasterStyleJson(origin: String): String {
        val list = packages.filter { it.format != "pbf" }
        require(list.isNotEmpty()) { "Нет растровых пакетов" }
        val credit = list.map { it.attribution }.filter { it.isNotBlank() }.distinct()
            .joinToString(" · ").ifBlank { "Данные VEXA MAP" }
        return JSONObject().put("version", 8).put("name", "VEXA MAP — растровая офлайн")
            .put("sources", JSONObject().put("regions", JSONObject()
                .put("type", "raster").put("tiles", JSONArray().put("$origin/tiles/{z}/{x}/{y}"))
                .put("tileSize", 256).put("minzoom", list.minOf { it.minZoom })
                .put("maxzoom", list.maxOf { it.maxZoom }).put("attribution", credit)))
            .put("layers", JSONArray().put(background()).put(JSONObject()
                .put("id", "raster-regions").put("type", "raster").put("source", "regions"))).toString()
    }

    private fun background(): JSONObject = JSONObject().put("id", "vexa-background")
        .put("type", "background").put("paint", JSONObject().put("background-color", "#151D21"))

    private fun paintLayer(id: String, type: String, src: String, paint: String, minZoom: Number = 0,
                           layout: String? = null): JSONObject = JSONObject()
        .put("id", id).put("type", type).put("source", "district")
        .put("source-layer", src).put("minzoom", minZoom)
        .put("paint", JSONObject(paint)).apply { if (layout != null) put("layout", JSONObject(layout)) }

    private fun vectorStyleJson(origin: String, pack: Pack, buildings3d: Boolean, night: Boolean, economy: Boolean): String {
        val tileUrl = "$origin/vector/${pack.id}/{z}/{x}/{y}.pbf"
        val source = JSONObject().put("district", JSONObject().put("type", "vector")
            .put("tiles", JSONArray().put(tileUrl)).put("minzoom", pack.minZoom)
            .put("maxzoom", pack.maxZoom).put("attribution", pack.attribution))
        val layers = JSONArray().put(background())
        if ("landcover" in pack.layers) layers.put(paintLayer("landcover", "fill", "landcover", """{"fill-color":"#26372F","fill-opacity":0.92}"""))
        if ("landuse" in pack.layers) layers.put(paintLayer("landuse", "fill", "landuse", """{"fill-color":"#23332E","fill-opacity":0.92}"""))
        if ("water" in pack.layers) layers.put(paintLayer("water", "fill", "water", """{"fill-color":"#183E48"}"""))
        if ("waterway" in pack.layers) layers.put(paintLayer("waterways", "line", "waterway", """{"line-color":"#183E48","line-width":["interpolate",["linear"],["zoom"],9,0.6,16,3]}""", 9))
        if ("park" in pack.layers) layers.put(paintLayer("park-fill", "fill", "park", """{"fill-color":"#30473A","fill-opacity":0.9}"""))
        if ("building" in pack.layers) {
            layers.put(paintLayer("buildings-flat", "fill", "building",
                """{"fill-color":"#35494B","fill-outline-color":"#526366","fill-opacity":0.96,"fill-antialias":true}""", 13))
            if (buildings3d) layers.put(paintLayer("buildings-3d", "fill-extrusion", "building",
                """{"fill-extrusion-color":"#476467","fill-extrusion-opacity":0.96,"fill-extrusion-vertical-gradient":true,"fill-extrusion-height":["max",0,["to-number",["coalesce",["get","render_height"],["get","height"],9],9]],"fill-extrusion-base":["min",["max",0,["to-number",["coalesce",["get","render_height"],["get","height"],9],9]],["max",0,["to-number",["coalesce",["get","render_min_height"],["get","min_height"],0],0]]]}""", 14))
        }
        val road = listOf("transportation", "road").firstOrNull { it in pack.layers }
        if (road != null) {
            // Class-dependent width; zoom values are screen pixels, not surveyed widths.
            val roadWidth = RoadLabelFit65.casing()
            val roadLayout = """{"line-cap":"round","line-join":"round"}"""
            layers.put(paintLayer("road-casing", "line", road,
                """{"line-color":"#0D171A","line-width":$roadWidth,"line-gap-width":0}""", 5, roadLayout))
            val fillWidth = RoadLabelFit65.fill()
            layers.put(paintLayer("roads", "line", road,
                """{"line-color":["match",["coalesce",["get","class"],["get","highway"],""],["motorway","trunk"],"#C59A58",["primary","secondary"],"#A08B65","#5D797B"],"line-width":$fillWidth}""", 5, roadLayout))
            // FIX63: only grade-separate ways whose tiles actually carry bridge/tunnel attributes.
            val casing = layers.getJSONObject(layers.length()-2)
            val fill = layers.getJSONObject(layers.length()-1)
            layers.remove(layers.length()-1); layers.remove(layers.length()-1)
            val tunnel = JSONArray("""["any",["==",["get","brunnel"],"tunnel"],["in",["to-string",["get","tunnel"]],["literal",["yes","true","1","culvert","building_passage"]]]]""")
            val bridge = JSONArray("""["all",["!",$tunnel],["any",["==",["get","brunnel"],"bridge"],["in",["to-string",["get","bridge"]],["literal",["yes","true","1","viaduct","movable"]]]]]""")
            val surface = JSONArray("""["all",["!",$tunnel],["!",$bridge]]""")
            for ((suffix, condition) in listOf("-tunnel" to tunnel, "" to surface, "-bridge" to bridge)) {
                for (base in listOf(casing,fill)) {
                    val layer = JSONObject(base.toString()).put("id",base.getString("id")+suffix).put("filter",condition)
                    if (suffix == "-tunnel") {
                        val paint = layer.getJSONObject("paint").put("line-opacity",0.62)
                        if (base.getString("id") == "roads") paint.put("line-dasharray",JSONArray().put(3).put(2))
                    }
                    layers.put(layer)
                }
            }
            // FIX42: schematic center dashes for ordinary two-way streets, not yard/service roads.
            // OMT groups residential/unclassified/living_street under minor; use original tags when retained.
            val roadClass = """["coalesce",["get","class"],["get","highway"],""]"""
            val ordinaryClasses = """["literal",["motorway","motorway_link","trunk","trunk_link","primary","primary_link","secondary","secondary_link","tertiary","tertiary_link","minor","residential","unclassified","road","street","street_limited"]]"""
            val yardClasses = """["literal",["service","living_street","driveway","parking_aisle","alley","yard","courtyard","emergency_access","drive-through"]]"""
            val ordinary = """["in",$roadClass,$ordinaryClasses]"""
            val yard = """["any",["in",$roadClass,$yardClasses],["in",["get","highway"],$yardClasses],["in",["get","subclass"],$yardClasses],["in",["get","service"],$yardClasses]]"""
            val direction = """["to-string",["get","oneway"]]"""
            val forward = """["in",$direction,["literal",["1","yes","true"]]]"""
            val backward = """["in",$direction,["literal",["-1","reverse"]]]"""
            val explicitTwoWay = """["in",$direction,["literal",["0","no","false"]]]"""
            // In OMT a missing oneway value normally means bidirectional. Do not infer this
            // for unknown schemas, ramps, roundabouts or motorway classes with implicit oneway.
            val implicitTwoWay = if (road == "transportation" && pack.transportationOneway)
                """,["all",["!",["has","oneway"]],["!",["in",$roadClass,["literal",["motorway","motorway_link"]]]],["!",["in",["to-string",["get","ramp"]],["literal",["1","yes","true"]]]]]""" else ""
            val twoWay = JSONArray("""["all",["==",["geometry-type"],"LineString"],$ordinary,["!",$yard],["!=",["get","junction"],"roundabout"],["!=",["to-string",["get","lanes"]],"1"],["any",$explicitTwoWay$implicitTwoWay]]""")
            layers.put(paintLayer("road-center-marking", "line", road,
                """{"line-color":"#A8B5B5","line-width":["interpolate",["linear"],["zoom"],15,0.8,17,1.3,19,2.2],"line-dasharray":[3,3],"line-opacity":0.95}""", 16).put("filter", JSONArray().put("all").put(surface).put(twoWay)))
            // The detail layer includes original OSM service/living_street geometry.
            // Paint it in the road's fill color over the dashes, not as a gray center line.
            // This also masks a center marking on living_street generalized as class=minor.
            if (pack.detailsAvailable) {
                layers.put(paintLayer("vexa-yard-roads", "line", road,
                    """{"line-color":"#5D797B","line-width":["interpolate",["linear"],["zoom"],16,2.6,17,3,19,4],"line-opacity":1}""", 16, roadLayout)
                    .put("source", "vexa-detail").apply { remove("source-layer") }
                    .put("filter", JSONArray("""["all",["==",["geometry-type"],"LineString"],["==",["get","kind"],"yard"]]""")))
            }
            // Direction arrows use ASCII glyphs available in the existing offline font.
            // No upright flipping: a reverse oneway must point against the line geometry.
            val arrowFont = if (pack.labelsAvailable) FONT_STACK else LocalMapGlyphs.FONT_STACK
            fun directionArrows(id: String, glyph: String, directionFilter: String) {
                val filter = JSONArray("""["all",["==",["geometry-type"],"LineString"],["any",$ordinary,$yard],$directionFilter]""")
                val layout = JSONObject().put("symbol-placement", "line")
                    .put("symbol-spacing", if (economy) 200 else 140)
                    .put("text-field", glyph).put("text-font", JSONArray().put(arrowFont))
                    .put("text-size", JSONArray("""["interpolate",["linear"],["zoom"],16,12,19,17]"""))
                    .put("text-anchor", "center").put("text-rotation-alignment", "map")
                    .put("text-pitch-alignment", "map").put("text-keep-upright", false)
                    .put("text-allow-overlap", false).put("text-ignore-placement", true)
                    .put("text-padding", 1).put("text-max-angle", 35)
                layers.put(paintLayer(id, "symbol", road,
                    """{"text-color":"#A8B5B5","text-halo-color":"#5D797B","text-halo-width":0.6,"text-halo-blur":0.2}""",
                    16, layout.toString()).put("filter", filter))
            }
            directionArrows("road-oneway-forward", ">", forward)
            directionArrows("road-oneway-reverse", "<", backward)
        }
        // Prefer embedded glyphs where available; otherwise generate local SDF ranges.
        val font = if (pack.labelsAvailable) FONT_STACK else LocalMapGlyphs.FONT_STACK
        val spacing = visualPrefs.getInt("streetSpacingHD",340).coerceIn(180,500)
        val halo = visualPrefs.getInt("textHaloHD",110).coerceIn(50,180) / 100.0
        val textPaint = """{"text-color":"#D7E7E6","text-halo-color":"#151D21","text-halo-width":$halo,"text-halo-blur":0.25}"""
        fun label(id: String, layer: String, field: JSONArray, min: Number, size: Int, alongLine: Boolean = false) {
            if (layer !in pack.layers) return
            val layout = JSONObject().put("text-field", field).put("text-font", JSONArray().put(font))
                .put("text-size", size).put("text-max-width", 10)
                .put("text-allow-overlap", false).put("text-ignore-placement", false).put("text-padding", 2)
            if (alongLine) layout.put("symbol-placement", "line").put("symbol-spacing", if (economy) maxOf(420,spacing) else spacing)
                .put("text-anchor", "center").put("text-offset", JSONArray().put(0).put(0))
                .put("text-rotation-alignment", "map").put("text-pitch-alignment", "viewport")
                .put("text-keep-upright", true).put("text-max-angle", 12)
                .put("text-size", JSONArray(RoadLabelFit65.text()))
                .put("symbol-sort-key", JSONArray("""["match",["coalesce",["get","class"],["get","highway"],""],["motorway","trunk"],0,"primary",1,["secondary","tertiary"],2,["minor","residential","unclassified"],3,4]"""))
                .put("text-pitch-alignment", "viewport").put("text-allow-overlap", false).put("text-ignore-placement", false).put("text-padding",4)
            if (id == "place-labels") layout
                .put("text-size", JSONArray("""["match",["coalesce",["get","class"],["get","place"],""],"city",19,"town",17,["village","hamlet"],15,13]"""))
                .put("symbol-sort-key", JSONArray("""["match",["coalesce",["get","class"],["get","place"],""],"city",0,"town",1,["village","hamlet"],2,["suburb","quarter","neighbourhood"],3,4]"""))
                .put("text-allow-overlap", false).put("text-ignore-placement", false)
            val paint = if (alongLine) if (night)
                """{"text-color":["match",["coalesce",["get","class"],["get","highway"],""],["motorway","trunk","primary","secondary","motorway_link","trunk_link","primary_link","secondary_link"],"#172A27","#F4FAF8"],"text-halo-color":"#243C3D","text-halo-width":0,"text-halo-blur":0}"""
                else """{"text-color":"#24352D","text-halo-color":"#FFFDF8","text-halo-width":0,"text-halo-blur":0}"""
                else textPaint
            val entry = paintLayer(id, "symbol", layer, paint, min, layout.toString())
            if (alongLine) {
                val majorFilter = JSONArray("""["match",["coalesce",["get","class"],["get","highway"],""],["motorway","trunk","primary","secondary","motorway_link","trunk_link","primary_link","secondary_link"],true,false]""")
                entry.put("filter", JSONArray().put("all").put(JSONArray("""["==",["geometry-type"],"LineString"]""")).put(if (id == "street-labels") majorFilter else JSONArray().put("!").put(majorFilter)))
            }
            layers.put(entry)
        }
        fun names() = JSONArray("""["coalesce",["get","name:ru"],["get","name"],["get","name:latin"],""]""")
        label("place-labels", "place", names(), 5, 15)
        val street = if ("transportation_name" in pack.layers) "transportation_name" else road
        if (street != null) {
            label("street-labels", street, names(), 11.5, 18, true)
            label("street-labels-local", street, names(), 14.5, 18, true)
        }
        label("water-labels", "water_name", names(), 10, 12)
        if ("poi" in pack.layers) {
            layers.put(paintLayer("poi-points", "circle", "poi",
                """{"circle-radius":["interpolate",["linear"],["zoom"],15,2,19,3],"circle-color":["match",["get","class"],["hospital","pharmacy","clinic"],"#B64B62",["shop","supermarket"],"#AD7637",["restaurant","cafe"],"#A96B47",["fuel","parking"],"#426FA6","#648DC7"],"circle-stroke-color":"#FFFFFF","circle-stroke-width":0.8}""", if (economy) 17 else 15))
            label("poi-labels", "poi", JSONArray("""["coalesce",["get","name:ru"],["get","name"],["get","name:latin"],["match",["get","class"],"shop","Магазин","pharmacy","Аптека","hospital","Больница","fuel","АЗС","restaurant","Ресторан","cafe","Кафе","parking","Парковка",""]]"""), 14.5, 12)
        }
        if ("poi" in pack.layers) {
            val poiLayout = layers.getJSONObject(layers.length()-1).getJSONObject("layout")
            poiLayout.put("icon-image", JSONArray("""["match",["get","class"],["hospital","pharmacy","clinic"],"vexa-poi-health",["shop","supermarket"],"vexa-poi-shop",["restaurant","cafe","fast_food"],"vexa-poi-food","fuel","vexa-poi-fuel","parking","vexa-poi-parking","vexa-poi-general"]"""))
                .put("icon-size", 0.72).put("icon-optional", true).put("text-optional", true)
                .put("icon-padding", 3).put("text-anchor", "top").put("text-offset", JSONArray().put(0).put(1.0))
        }
        val house = JSONArray("""["to-string",["coalesce",["get","housenumber"],["get","addr:housenumber"],""]]""")
        val houseLayer = listOf("housenumber", "address", "building").firstOrNull { it in pack.layers }
        if (houseLayer != null) label("house-numbers", houseLayer, house, 15.5, if (economy) 11 else 13)
        // Only real entrance features; never infer entrance numbers from house numbers.
        for (entrance in listOf("entrance", "entrances")) {
            if (entrance !in pack.layers) continue
            layers.put(paintLayer("$entrance-points", "symbol", entrance, "{}", 18,
                """{"icon-image":"vexa-entrance-door","icon-size":0.4,"icon-allow-overlap":true,"icon-ignore-placement":true}"""))
            val number = JSONArray("""["to-string",["coalesce",["get","entrance_number"],["get","ref"],""]]""")
            label("$entrance-labels", entrance,
                JSONArray("""["concat","Подъезд ",["to-string",["coalesce",["get","entrance_number"],["get","ref"],""]]]"""), 18, 10)
            layers.getJSONObject(layers.length() - 1).put("filter",
                JSONArray().put("all")
                    .put(JSONArray().put("!=").put(number).put(""))
                    .put(JSONArray().put("!=").put(number).put("yes")))
        }
        if ("park" in pack.layers) label("park-labels", "park", names(), 14.5, 12)
        if (pack.detailsAvailable) {
        source.put("vexa-detail", JSONObject().put("type", "geojson").put("data",
            JSONObject().put("type", "FeatureCollection").put("features", JSONArray())))
        fun detailLayer(id: String, type: String, min: Number, filter: String, paint: String, layout: JSONObject? = null) {
            val layer = JSONObject().put("id", id).put("type", type).put("source", "vexa-detail")
                .put("minzoom", min).put("filter", JSONArray(filter)).put("paint", JSONObject(paint))
            if (layout != null) layer.put("layout", layout)
            layers.put(layer)
        }
        detailLayer("vexa-parking-outline", "line", 17, """["==",["get","kind"],"parking_area"]""",
            """{"line-color":"#648DC7","line-width":1.5,"line-opacity":0.8}""")
        detailLayer("vexa-detail-points", "circle", 16, """["all",["==",["geometry-type"],"Point"],["!=",["get","kind"],"entrance"]]""",
            """{"circle-radius":["interpolate",["linear"],["zoom"],16,2,19,3],"circle-color":["match",["get","kind"],"barrier","#E09B43","shop","#B87937","health","#CA6474","#648DC7"],"circle-stroke-color":"#FFFFFF","circle-stroke-width":1}""")
        detailLayer("vexa-entrance-door", "symbol", 17, """["==",["get","kind"],"entrance"]""", "{}",
            JSONObject().put("icon-image", "vexa-entrance-door").put("icon-size", 0.4)
                .put("icon-allow-overlap", true).put("icon-ignore-placement", true))
        detailLayer("vexa-detail-labels", "symbol", 14.5, """["all",["==",["geometry-type"],"Point"],["!=",["get","kind"],"entrance"]]""", textPaint,
            JSONObject().put("text-field", JSONArray("""["get","label"]""")).put("text-font", JSONArray().put(font))
                .put("text-size", 12).put("text-offset", JSONArray().put(0).put(1.1)).put("text-anchor", "top").put("text-allow-overlap", false)
                .put("icon-image", JSONArray("""["match",["get","kind"],"health","vexa-poi-health","shop","vexa-poi-shop","parking","vexa-poi-parking","barrier","vexa-poi-barrier","pickup","vexa-poi-pickup","vexa-poi-general"]"""))
                .put("icon-size", 0.72).put("icon-padding", 3).put("icon-optional", true).put("text-optional", true))
        detailLayer("vexa-entrance-labels", "symbol", 17, """["==",["get","kind"],"entrance"]""", textPaint,
            JSONObject().put("text-field", JSONArray("""["get","label"]""")).put("text-font", JSONArray().put(font))
                .put("text-size", 12).put("text-offset", JSONArray().put(0).put(1.1)).put("text-allow-overlap", false))
        }
        val style = JSONObject().put("version", 8).put("name", "VEXA MAP — HD RENDERING 1")
            .put("sources", source).put("layers", layers)
            .put("light", JSONObject().put("anchor", "map").put("position", JSONArray().put(1.5).put(210).put(45)).put("intensity", 0.48))
            .put("glyphs", "$origin/glyphs/${pack.id}/{fontstack}/{range}.pbf")
        if (!night) for (i in 0 until layers.length()) {
            val layer = layers.getJSONObject(i)
            if (layer.optString("id") == "landuse") layer.getJSONObject("paint").put("fill-color", JSONArray("""["match",["coalesce",["get","class"],["get","landuse"],""],["forest","grass","meadow","park","recreation_ground","village_green","orchard","allotments","greenfield"],"#BBD9AC","#F5F0D9"]"""))
        }
        val raw = style.toString()
        if (night) return raw
        return mapOf("#C59A58" to "#EBC78D", "#526366" to "#B6B4A4", "#151D21" to "#F5F0D9", "#26372F" to "#BBD9AC", "#23332E" to "#F5F0D9", "#183E48" to "#A9D4DF", "#0D171A" to "#A4B19D", "#5D797B" to "#FFFDF8", "#A08B65" to "#F5E2B7", "#35494B" to "#D5CFC0", "#476467" to "#C9C4B5", "#D7E7E6" to "#293F36", "#30473A" to "#A9CD98", "#A8B5B5" to "#697B6D").entries.fold(raw) { text, (from, to) -> text.replace("\"$from\"", "\"$to\"") }
    }

    // FIX31: bounded local viewport query; no RTree dependency.
    fun detailGeoJson(regionId: String?, south: Double, west: Double, north: Double, east: Double): String {
        val features = JSONArray()
        val empty = { JSONObject().put("type", "FeatureCollection").put("features", features).toString() }
        val pack = selectPack(regionId) ?: return empty()
        if (!pack.detailsAvailable || pack.format != "pbf" || !listOf(south, west, north, east).all { it.isFinite() } ||
            south > north || west > east) return empty()
        val y0 = kotlin.math.floor(south * 100).toInt(); val y1 = kotlin.math.floor(north * 100).toInt()
        val x0 = kotlin.math.floor(west * 100).toInt(); val x1 = kotlin.math.floor(east * 100).toInt()
        if ((y1-y0+1).toLong() * (x1-x0+1) > 96L) return empty()
        runCatching {
            openReadOnly(pack.file).use { db ->
                val seen = HashSet<Long>()
                // Prioritise entrances, then other point features, then line features.
                // No dependency on Android SQLite JSON1 or RTree extensions.
                val entrance = """%"kind":"entrance"%"""
                val point = """%"type":"Point"%"""
                val groups = listOf(
                    Triple("f.geojson LIKE ?", arrayOf(entrance), 600),
                    Triple("f.geojson LIKE ? AND f.geojson NOT LIKE ?", arrayOf(point, entrance), 1000),
                    Triple("f.geojson NOT LIKE ?", arrayOf(point), 1600)
                )
                for ((filter, args, limit) in groups) {
                    for (y in y0..y1) {
                        if (features.length() >= limit) break
                        db.rawQuery("SELECT f.id,f.geojson FROM vexa_detail_cells c JOIN vexa_detail_features f ON f.id=c.feature_id WHERE c.cy=? AND c.cx BETWEEN ? AND ? AND $filter LIMIT 2400",
                            arrayOf(y.toString(), x0.toString(), x1.toString()) + args).use { cursor ->
                            while (features.length() < limit && cursor.moveToNext()) {
                                if (seen.add(cursor.getLong(0))) {
                                    val feature = JSONObject(cursor.getString(1))
                                    feature.optJSONObject("properties")?.let { properties ->
                                        if (properties.optString("kind") == "entrance") {
                                            val label = properties.optString("label")
                                            if (label.startsWith("Вход ", ignoreCase = true))
                                                properties.put("label", "Подъезд " + label.substring(5))
                                        }
                                    }
                                    features.put(feature)
                                }
                            }
                        }
                    }
                }
            }
        }.onFailure { android.util.Log.w("VexaMapDetails", "Не удалось прочитать слой дворовых объектов", it) }
        return empty()
    }

    private fun openReadOnly(file: File) = SQLiteDatabase.openDatabase(file.absolutePath, null,
        SQLiteDatabase.OPEN_READONLY or SQLiteDatabase.NO_LOCALIZED_COLLATORS)

    private data class Reply(val data: ByteArray, val mime: String, val gzip: Boolean = false)
    private fun readTile(z: Int, x: Long, y: Long, region: String? = null): Reply? {
        val row = OfflineTileMath.tmsRow(z, x, y) ?: return null
        for (pack in packages) {
            if (pack.id != region && region != null) continue
            if ((region == null && pack.format == "pbf") ||
                (region != null && pack.format != "pbf") || z !in pack.minZoom..pack.maxZoom || !pack.file.isFile) continue
            try {
                val bytes = openReadOnly(pack.file).use { db ->
                    db.rawQuery("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=? LIMIT 1",
                        arrayOf(z.toString(), x.toString(), row.toString())).use { c ->
                        if (c.moveToFirst()) c.getBlob(0) else null
                    }
                }
                if (bytes != null && bytes.isNotEmpty() && bytes.size <= 4 * 1024 * 1024) {
                    val mime = when (pack.format) {
                        "png" -> "image/png"
                        "webp" -> "image/webp"
                        "jpg" -> "image/jpeg"
                        else -> "application/x-protobuf"
                    }
                    return Reply(bytes, mime, pack.format == "pbf" && isGzip(bytes))
                }
            } catch (_: Exception) { /* Broken district must not break other installed regions. */ }
        }
        return null
    }

    private fun readGlyph(regionId: String, font: String, start: Int): Reply? {
        if (font == LocalMapGlyphs.FONT_STACK && packages.any { it.id == regionId && it.format == "pbf" }) {
            return runCatching { Reply(LocalMapGlyphs.range(start), "application/x-protobuf") }.getOrNull()
        }
        val pack = packages.firstOrNull { it.id == regionId && it.format == "pbf" && it.labelsAvailable } ?: return null
        return runCatching {
            openReadOnly(pack.file).use { db ->
                db.rawQuery("SELECT pbf FROM vexa_glyphs WHERE fontstack=? AND range_start=? LIMIT 1",
                    arrayOf(FONT_STACK, start.toString())).use { c ->
                    val b = if (c.moveToFirst()) c.getBlob(0) else null
                    if (b != null && b.isNotEmpty() && b.size <= 2 * 1024 * 1024)
                        Reply(b, "application/x-protobuf", isGzip(b)) else null
                }
            }
        }.getOrNull()
    }

    private fun isGzip(value: ByteArray): Boolean = value.size > 2 &&
        value[0] == 0x1f.toByte() && value[1] == 0x8b.toByte()

    private fun resource(path: String): Reply? {
        OfflineTileMath.safeTilePath(path)?.let { (z, x, y) -> return readTile(z, x, y) }
        val tileParts = Regex("^/vector/([a-z-]+)/([0-9]{1,2})/([0-9]{1,10})/([0-9]{1,10})\\.pbf$")
            .matchEntire(path)?.groupValues
        if (tileParts != null && OfflineMapRules.validRegion(tileParts[1])) {
            val z = tileParts[2].toIntOrNull() ?: return null
            val x = tileParts[3].toLongOrNull() ?: return null
            val y = tileParts[4].toLongOrNull() ?: return null
            return readTile(z, x, y, tileParts[1])
        }
        val glyphParts = Regex("^/glyphs/([a-z-]+)/([^/]{1,100})/([0-9]{1,5})-([0-9]{1,5})\\.pbf$")
            .matchEntire(path)?.groupValues ?: return null
        if (!OfflineMapRules.validRegion(glyphParts[1])) return null
        val fontstack = runCatching { URLDecoder.decode(glyphParts[2], "UTF-8") }.getOrNull() ?: return null
        if (fontstack != FONT_STACK && fontstack != LocalMapGlyphs.FONT_STACK) return null
        val from = glyphParts[3].toIntOrNull() ?: return null
        val to = glyphParts[4].toIntOrNull() ?: return null
        if (from !in 0..65280 || from % 256 != 0 || to != from + 255) return null
        return readGlyph(glyphParts[1], fontstack, from)
    }

    private fun reply(socket: Socket) {
        socket.soTimeout = 5_000
        val output = socket.getOutputStream()
        try {
            val input = BufferedReader(InputStreamReader(socket.getInputStream(), StandardCharsets.US_ASCII))
            val first = input.readLine()?.take(512).orEmpty().split(' ')
            var headerBytes = 0
            while (headerBytes < 16_384) {
                val line = input.readLine() ?: break
                headerBytes += line.length + 2
                if (line.isEmpty()) break
            }
            if (first.size < 3 || first[0] != "GET" || headerBytes >= 16_384) {
                respond(output, 400, null); return
            }
            val requested = resource(first[1])
            respond(output, if (requested != null) 200 else 404, requested)
        } catch (_: Exception) { runCatching { respond(output, 500, null) } }
    }

    private fun respond(out: java.io.OutputStream, code: Int, reply: Reply?) {
        val status = when (code) { 200 -> "OK"; 400 -> "Bad Request"; 404 -> "Not Found"; else -> "Error" }
        val body = reply?.data ?: ByteArray(0)
        val header = "HTTP/1.1 $code $status\r\nContent-Type: ${reply?.mime ?: "text/plain"}\r\n" +
            (if (reply?.gzip == true) "Content-Encoding: gzip\r\n" else "") +
            "Content-Length: ${body.size}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
        out.write(header.toByteArray(StandardCharsets.US_ASCII))
        out.write(body)
        out.flush()
    }

    override fun close() = synchronized(guard) {
        listener?.close()
        listener = null
        workers?.shutdownNow()
        workers = null
        acceptThread = null
    }

    companion object { private const val FONT_STACK = "Noto Sans Regular" }
}
