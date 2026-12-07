package ru.vexa.offline

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.CancellationException
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.maps.Style
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.sources.GeoJsonSource
import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.math.cos

/** Real indexed objects only. No invented speed limit, position or live signal. */
data class RoadObject97(val id:String,val kind:String,val lat:Double,val lon:Double,val label:String)
private val groups97=linkedMapOf(15 to listOf("traffic_signal","speed_camera","camera"),16 to listOf("stop","give_way","sign","danger","roadworks"),17 to listOf("railway","crossing","bump"))
private val allowed97=groups97.values.flatten().toSet()
private val http97=OkHttpClient.Builder().connectTimeout(3,TimeUnit.SECONDS).readTimeout(4,TimeUnit.SECONDS).callTimeout(6,TimeUnit.SECONDS).build()
private fun RoadObject97.valid97()=id.isNotBlank() && kind in allowed97 && lat in -90.0..90.0 && lon in -180.0..180.0
suspend fun loadRoadObjects97(context:Context, lat:Double,lon:Double,offline:Boolean,baseUrl:String):List<RoadObject97> = withContext(Dispatchers.IO) {
    if (lat !in -85.0..85.0 || lon !in -180.0..180.0) return@withContext emptyList()
    val items=mutableListOf<RoadObject97>()
    if(offline) {
        val root=File(context.filesDir,"vexa-map/offline")
        val dy=650.0/111195;val dx=dy/cos(Math.toRadians(lat)).coerceAtLeast(.087)
        val bounds=arrayOf((lat-dy).toString(),(lat+dy).toString(),(lon-dx).toString(),(lon+dx).toString())
        for (f in root.listFiles().orEmpty().filter { it.name.endsWith(".mbtiles") }) {
            if(items.size>=600) break
            try {
                val region=f.nameWithoutExtension;val marker=JSONObject(File(root,"$region.installed.json").readText())
                if(marker.optString("region_id")!=region || !marker.optString("sha256").matches(Regex("[a-fA-F0-9]{64}")) || marker.optLong("size_bytes")!=f.length()) continue
                SQLiteDatabase.openDatabase(f.absolutePath,null,SQLiteDatabase.OPEN_READONLY or SQLiteDatabase.NO_LOCALIZED_COLLATORS).use { db ->
                    if(!db.rawQuery("SELECT 1 FROM metadata WHERE name='vexa_road_hd_schema' AND value='v1'",null).use { it.moveToFirst() }) return@use
                    db.rawQuery("SELECT id,kind,lat,lon,label FROM vexa_hd_objects WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? LIMIT 600",bounds).use { q ->
                        while(q.moveToNext() && items.size<600) { val obj=RoadObject97(q.getString(0),q.getString(1),q.getDouble(2),q.getDouble(3),q.getString(4).orEmpty().take(100)); if(obj.valid97()) items.add(obj) }
                    }
                }
            } catch(cancel:CancellationException) { throw cancel } catch(_:Exception) { /* old/missing index: no guessed signs */ }
        }
    } else try {
        val url=(baseUrl.trimEnd('/')+"/v1/road-hd").toHttpUrl().newBuilder().addQueryParameter("lat",lat.toString()).addQueryParameter("lon",lon.toString()).build()
        http97.newCall(Request.Builder().url(url).build()).execute().use { response ->
            if(response.isSuccessful) {
                val data=JSONObject(response.body?.string().orEmpty()).optJSONArray("objects") ?: JSONArray()
                for(i in 0 until minOf(data.length(),600)) { val o=data.optJSONObject(i)?:continue;val obj=RoadObject97(o.optString("id"),o.optString("kind"),o.optDouble("lat"),o.optDouble("lon"),o.optString("label").take(100));if(obj.valid97())items.add(obj) }
            }
        }
    } catch(cancel:CancellationException){throw cancel}catch(_:Exception) { /* no data */ }
    items.distinctBy { it.id }
}

fun roadIcon97(kind:String):Bitmap {
    val b=Bitmap.createBitmap(64,64,Bitmap.Config.ARGB_8888);val c=Canvas(b);val p=Paint(Paint.ANTI_ALIAS_FLAG)
    if(kind=="stop" || kind=="give_way") {
        val path=android.graphics.Path()
        val pts=if(kind=="stop") listOf(20f to 4f,44f to 4f,60f to 20f,60f to 44f,44f to 60f,20f to 60f,4f to 44f,4f to 20f) else listOf(5f to 8f,59f to 8f,32f to 59f)
        pts.forEachIndexed { i,(x,y) -> if(i==0) path.moveTo(x,y) else path.lineTo(x,y) }; path.close()
        p.color=if(kind=="stop") 0xFFCE3038.toInt() else -1; c.drawPath(path,p)
        p.style=Paint.Style.STROKE; p.strokeJoin=Paint.Join.ROUND; p.strokeWidth=if(kind=="stop") 3f else 6f; p.color=if(kind=="stop") -1 else 0xFFCE3038.toInt();c.drawPath(path,p)
        if(kind=="stop") { p.style=Paint.Style.FILL; p.color=-1; p.textAlign=Paint.Align.CENTER; p.typeface=Typeface.DEFAULT_BOLD; p.textSize=16f;c.drawText("STOP",32f,38f,p) }
        return b
    }
    val colors=when(kind){"speed_camera","camera"->0xFF426C91.toInt();"railway"->0xFF9B6641.toInt();"crossing"->0xFF346CA7.toInt();"traffic_signal"->0xFF33473D.toInt();else->0xFFB64E44.toInt()}
    p.color=colors;c.drawRoundRect(5f,5f,59f,59f,12f,12f,p);p.color=android.graphics.Color.WHITE;p.style=Paint.Style.STROKE;p.strokeWidth=2f;c.drawRoundRect(5f,5f,59f,59f,12f,12f,p);p.style=Paint.Style.FILL
    if(kind=="traffic_signal"){listOf(0xFFEF6660.toInt(),0xFFF2CE61.toInt(),0xFF70C080.toInt()).forEachIndexed{i,v->p.color=v;c.drawCircle(32f,17f+i*15f,6f,p)}}else if(kind=="speed_camera"||kind=="camera"){p.color=-1;c.drawRoundRect(16f,21f,48f,44f,4f,4f,p);p.color=colors;c.drawCircle(32f,32f,8f,p);p.color=-1;c.drawRect(23f,16f,35f,23f,p)}else if(kind=="crossing"){p.color=-1;for(i in 0..4)c.drawRect(13f+i*8f,21f,18f+i*8f,43f,p)}else if(kind=="bump"){p.color=-1;p.strokeWidth=5f;p.style=Paint.Style.STROKE;val path=android.graphics.Path();path.moveTo(13f,42f);path.lineTo(21f,42f);path.quadTo(32f,13f,43f,42f);path.lineTo(51f,42f);c.drawPath(path,p)}else if(kind=="railway"){p.color=-1;p.strokeWidth=4f; c.drawLine(21f,13f,21f,51f,p);c.drawLine(43f,13f,43f,51f,p);for(i in 0..4)c.drawLine(15f,16f+i*8f,49f,16f+i*8f,p)}else{p.color=-1;p.textAlign=Paint.Align.CENTER;p.typeface=Typeface.create(Typeface.DEFAULT,Typeface.BOLD);p.textSize=if(kind=="stop")16f else 34f;c.drawText(if(kind=="stop")"STOP" else if(kind=="give_way")"▽" else "!",32f,if(kind=="stop")38f else 44f,p)}
    return b
}

fun updateRoadObjects97(style:Style,objects:List<RoadObject97>,show:Boolean=true,scale:Float=1f) {
    val source=style.getSourceAs<GeoJsonSource>("vexa-hd-objects")?:GeoJsonSource("vexa-hd-objects").also{style.addSource(it)}
    for ((zoom,kinds) in groups97) {
        val id=if(zoom==15) "vexa-hd-symbols" else "vexa-hd-symbols-$zoom"
        if(style.getLayer(id)==null) {
            kinds.forEach { style.addImage("hd-$it",roadIcon97(it)) }
            val filter=JSONArray().put("match").put(JSONArray().put("get").put("kind")).put(JSONArray(kinds)).put(true).put(false)
            val layer=SymbolLayer(id,"vexa-hd-objects").withProperties(iconImage(Expression.get("icon")),iconSize(.42f*scale),iconAllowOverlap(false),iconIgnorePlacement(false),iconPitchAlignment("viewport"))
            layer.setMinZoom(zoom.toFloat());layer.setFilter(Expression.raw(filter.toString()))
            val anchor=listOf("vexa-driver-cursor-v12","vexa-client-pickup94","vexa-client-finish96").firstOrNull{style.getLayer(it)!=null}
            if(anchor!=null) style.addLayerBelow(layer,anchor) else style.addLayer(layer)
        }
        (style.getLayer(id) as? SymbolLayer)?.setProperties(iconSize(.42f*scale),visibility(if(show) "visible" else "none"))
    }
    val features=JSONArray()
    objects.filter { it.valid97() }.take(600).forEach { o -> features.put(JSONObject().put("type","Feature").put("properties",JSONObject().put("icon","hd-${o.kind}").put("kind",o.kind).put("label",o.label)).put("geometry",JSONObject().put("type","Point").put("coordinates",JSONArray().put(o.lon).put(o.lat)))) }
    source.setGeoJson(JSONObject().put("type","FeatureCollection").put("features",features).toString())
}
