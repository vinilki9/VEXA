package ru.vexa.driver

import ru.vexa.offline.VexaSettingsSlider

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.location.Location
import android.location.LocationManager
import androidx.compose.foundation.Image
import androidx.compose.ui.graphics.asImageBitmap
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.SystemClock
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.maplibre.android.maps.Style
import org.maplibre.android.style.layers.SymbolLayer
import org.maplibre.android.style.layers.PropertyFactory.*
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.sources.GeoJsonSource
import ru.vexa.offline.NavPoint
import ru.vexa.offline.RouteMatcher
import ru.vexa.offline.distanceMeters
import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.math.*

private val kinds = linkedMapOf("traffic_signal" to "Светофоры", "speed_camera" to "Камеры скорости", "camera" to "Камеры контроля", "railway" to "Ж/д переезды", "crossing" to "Пешеходные переходы", "bump" to "Искусственные неровности", "stop" to "STOP", "give_way" to "Уступите дорогу", "danger" to "Опасные участки", "roadworks" to "Дорожные работы", "sign" to "Другие знаки")
private fun prefs(c: Context) = c.getSharedPreferences("vexa_road_hd", Context.MODE_PRIVATE)
internal data class HdObject(val id:String, val kind:String, val point:NavPoint, val label:String, val bearing:Double?)
internal data class HdRoad(val id:String, val a:NavPoint, val b:NavPoint, val limit:Int?, val lanes:Int?, val turns:String?)
internal data class HdData(val objects:List<HdObject> = emptyList(), val roads:List<HdRoad> = emptyList(), val available:Boolean = false, val truncated:Boolean = false)
internal data class HdAlert(val obj:HdObject,val metres:Int)
private fun JSONObject.nullInt(k:String) = if(isNull(k)) null else optInt(k).takeIf { it>0 }
private fun JSONObject.nullDouble(k:String) = if(isNull(k)) null else optDouble(k).takeIf { it.isFinite() }
private fun JSONObject.nullText(k:String) = if(isNull(k)) null else optString(k).takeIf { it.isNotBlank() }
private fun parse(j:JSONObject):HdData {
    val objects= mutableListOf<HdObject>(); val roads=mutableListOf<HdRoad>()
    j.optJSONArray("objects")?.let { a -> for(i in 0 until minOf(a.length(),600)) { val o=a.optJSONObject(i)?:continue; val k=o.optString("kind"); val lat=o.optDouble("lat");val lon=o.optDouble("lon");if(k in kinds && lat in -90.0..90.0 && lon in -180.0..180.0) objects.add(HdObject(o.optString("id"),k,NavPoint(lat,lon),o.optString("label").take(100),o.nullDouble("bearing"))) } }
    j.optJSONArray("roads")?.let { a -> for(i in 0 until minOf(a.length(),600)) { val o=a.optJSONObject(i)?:continue; val al=o.optDouble("alat");val an=o.optDouble("alon");val bl=o.optDouble("blat");val bn=o.optDouble("blon");if(al in -90.0..90.0 && bl in -90.0..90.0 && an in -180.0..180.0 && bn in -180.0..180.0) roads.add(HdRoad(o.optString("id"),NavPoint(al,an),NavPoint(bl,bn),o.nullInt("limit_kmh")?.takeIf { it in 5..150 },o.nullInt("lanes")?.takeIf { it in 1..12 },o.nullText("turn_lanes"))) } }
    return HdData(objects,roads,j.optBoolean("available"),j.optBoolean("truncated"))
}
private val http=OkHttpClient.Builder().connectTimeout(3,TimeUnit.SECONDS).readTimeout(4,TimeUnit.SECONDS).callTimeout(6,TimeUnit.SECONDS).build()
private fun bounds(lat:Double,lon:Double,r:Double):Array<String> {val dy=r/111195;val dx=dy/cos(Math.toRadians(lat)).coerceAtLeast(.087);return arrayOf((lat-dy).toString(),(lat+dy).toString(),(lon-dx).toString(),(lon+dx).toString())}
private fun offline(c:Context,lat:Double,lon:Double):HdData {
    val root=File(c.filesDir,"vexa-map/offline");val objects=mutableListOf<HdObject>();val roads=mutableListOf<HdRoad>();var available=false;var truncated=false
    for(f in root.listFiles().orEmpty().filter { it.name.endsWith(".mbtiles") }) {
        try {
            val region=f.nameWithoutExtension;val marker=JSONObject(File(root,"$region.installed.json").readText())
            if(marker.optString("region_id")!=region || !marker.optString("sha256").matches(Regex("[a-fA-F0-9]{64}")) || marker.optLong("size_bytes")!=f.length()) continue
            SQLiteDatabase.openDatabase(f.absolutePath,null,SQLiteDatabase.OPEN_READONLY or SQLiteDatabase.NO_LOCALIZED_COLLATORS).use { db ->
                if(!db.rawQuery("SELECT 1 FROM metadata WHERE name='vexa_road_hd_schema' AND value='v1'",null).use { it.moveToFirst() })return@use
                available=true
                db.rawQuery("SELECT id,kind,lat,lon,label,bearing FROM vexa_hd_objects WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? LIMIT 601",bounds(lat,lon,650.0)).use { q -> while(q.moveToNext()) { if(objects.size>=600){truncated=true;break};val k=q.getString(1);if(k in kinds)objects.add(HdObject(q.getString(0),k,NavPoint(q.getDouble(2),q.getDouble(3)),q.getString(4),if(q.isNull(5))null else q.getDouble(5))) } }
                db.rawQuery("SELECT r.id,r.alat,r.alon,r.blat,r.blon,r.limit_kmh,r.lanes,r.turn_lanes FROM vexa_hd_roads r JOIN vexa_hd_road_rtree i ON i.id=r.rowid WHERE i.maxlat>=? AND i.minlat<=? AND i.maxlon>=? AND i.minlon<=? LIMIT 601",bounds(lat,lon,180.0)).use { q -> while(q.moveToNext()){if(roads.size>=600){truncated=true;break};roads.add(HdRoad(q.getString(0),NavPoint(q.getDouble(1),q.getDouble(2)),NavPoint(q.getDouble(3),q.getDouble(4)),if(q.isNull(5))null else q.getInt(5).takeIf { it in 5..150 },if(q.isNull(6))null else q.getInt(6).takeIf { it in 1..12 },if(q.isNull(7))null else q.getString(7))) } }
            }
        } catch (_:Exception) { truncated=true }
    }
    return HdData(objects.distinctBy { it.id },roads.distinctBy { it.id },available,truncated)
}
@Composable internal fun rememberRoadHd(fix:Location?, offlineSelected:Boolean, gpsFresh:Boolean):HdData {
    val context=LocalContext.current;var data by remember { mutableStateOf(HdData()) }; val current by rememberUpdatedState(fix);val fresh by rememberUpdatedState(gpsFresh)
    LaunchedEffect(offlineSelected) {
        data=HdData(); var anchor:NavPoint?=null;var updated=0L
        while(true){ val f=current; if(f==null || !fresh){data=HdData();anchor=null}else{
            val p=NavPoint(f.latitude,f.longitude);val now=SystemClock.elapsedRealtime();if(anchor?.let{distanceMeters(it,p)>60}!=false || now-updated>10_000){
                val result=withContext(Dispatchers.IO){ if(offlineSelected) offline(context,p.latitude,p.longitude) else try { http.newCall(Request.Builder().url("${BuildConfig.VEXA_MAP_BASE_URL.trimEnd('/')}/v1/road-hd?lat=${p.latitude}&lon=${p.longitude}").build()).execute().use{r->if(r.isSuccessful)parse(JSONObject(r.body?.string().orEmpty())) else HdData()} }catch(_:Exception){HdData()} }
                data=result; anchor=p;updated=now
            }
        };delay(1500) }
    };return data
}
private fun angle(a:Double,b:Double)=abs(((a-b+540)%360)-180)
private fun bearing(a:NavPoint,b:NavPoint):Double=(Math.toDegrees(atan2((b.longitude-a.longitude)*cos(Math.toRadians(a.latitude)),b.latitude-a.latitude))+360)%360
internal fun actualSpeed(f:Location?,fresh:Boolean):Int? = f?.takeIf{fresh && it.provider == LocationManager.GPS_PROVIDER && SystemClock.elapsedRealtimeNanos()-it.elapsedRealtimeNanos in 0L..5_000_000_000L && it.hasSpeed() && it.speed.isFinite() && it.speed>=0 && it.hasAccuracy() && it.accuracy<=35f && (!it.hasSpeedAccuracy() || it.speedAccuracyMetersPerSecond<=3f)}?.let{(it.speed*3.6).roundToInt()}
internal fun matchedHdRoad(data:HdData,fix:Location?,fresh:Boolean):HdRoad? {
    val f=fix?:return null;if(actualSpeed(f,fresh)==null || data.truncated || !data.available || !f.hasAccuracy() || f.accuracy>15 || !f.hasBearing() || !f.hasSpeed() || f.speed<2.5f)return null
    val p=NavPoint(f.latitude,f.longitude)
    val ranked=data.roads.mapNotNull{r->val pr=RouteMatcher.project(p,listOf(r.a,r.b))?:return@mapNotNull null;val hd=angle(f.bearing.toDouble(),bearing(r.a,r.b));if(pr.deviationMeters>minOf(18.0,maxOf(7.0,f.accuracy*1.2))||hd>40)return@mapNotNull null;Triple(r,pr.deviationMeters+hd/10,pr.point)}.sortedBy{it.second}
    val best=ranked.firstOrNull()?:return null
    // Nearby alternatives with conflicting attributes or physically different projections are unsafe.
    if(ranked.drop(1).any{it.second-best.second<6 && (it.first.limit!=best.first.limit || it.first.turns!=best.first.turns || distanceMeters(it.third,best.third)>5)})return null
    return best.first
}
private fun along(route:List<NavPoint>,p:ru.vexa.offline.RouteProjection):Double {var d=0.0;for(i in 0 until p.segmentIndex)d+=distanceMeters(route[i],route[i+1]);return d+distanceMeters(route[p.segmentIndex],route[p.segmentIndex+1])*p.fraction}
internal fun nextHdAlert(c:Context,data:HdData,fix:Location?,fresh:Boolean,route:List<NavPoint>):HdAlert? {
    val f=fix?:return null;val settings=prefs(c);if(actualSpeed(f,fresh)==null || route.size<2 || !settings.getBoolean("enabled",true) || data.truncated || !f.hasAccuracy() || f.accuracy>20 || !f.hasBearing() || !f.hasSpeed() || f.speed<1)return null
    val p=NavPoint(f.latitude,f.longitude);val pos=RouteMatcher.project(p,route)?:return null;if(pos.deviationMeters>15)return null
    val routeBearing=bearing(route[pos.segmentIndex],route[pos.segmentIndex+1]);if(angle(f.bearing.toDouble(),routeBearing)>55)return null
    val at=along(route,pos)
    return data.objects.asSequence().filter{settings.getBoolean(it.kind,true)}.mapNotNull{o->val pr=RouteMatcher.project(o.point,route)?:return@mapNotNull null;if(pr.deviationMeters>8)return@mapNotNull null
        val d=along(route,pr)-at;val max=when(o.kind){"speed_camera","camera","roadworks"->500;"railway"->400;"crossing"->150;"bump"->100;else->250}
        val threshold=max.toDouble().coerceAtLeast((f.speed*8).toDouble()).coerceAtMost(650.0)
        // An explicit direction is checked against the route at the object, not GPS orientation.
        val direction=o.bearing;if(direction!=null && angle(direction,bearing(route[pr.segmentIndex],route[pr.segmentIndex+1]))>45)return@mapNotNull null
        if(d in 12.0..threshold)HdAlert(o,d.roundToInt())else null}.minByOrNull{it.metres}
}
private fun iconBitmap(kind:String):Bitmap {
    val b=Bitmap.createBitmap(64,64,Bitmap.Config.ARGB_8888);val c=Canvas(b);val p=Paint(Paint.ANTI_ALIAS_FLAG)
    val colors=when(kind){"speed_camera","camera"->0xFF426C91.toInt();"railway"->0xFF9B6641.toInt();"crossing"->0xFF346CA7.toInt();"traffic_signal"->0xFF33473D.toInt();else->0xFFB64E44.toInt()}
    p.color=colors;c.drawRoundRect(5f,5f,59f,59f,12f,12f,p);p.color=android.graphics.Color.WHITE;p.style=Paint.Style.STROKE;p.strokeWidth=2f;c.drawRoundRect(5f,5f,59f,59f,12f,12f,p);p.style=Paint.Style.FILL
    if(kind=="traffic_signal"){listOf(0xFFEF6660.toInt(),0xFFF2CE61.toInt(),0xFF70C080.toInt()).forEachIndexed{i,v->p.color=v;c.drawCircle(32f,17f+i*15f,6f,p)}}else if(kind=="speed_camera"||kind=="camera"){p.color=-1;c.drawRoundRect(16f,21f,48f,44f,4f,4f,p);p.color=colors;c.drawCircle(32f,32f,8f,p);p.color=-1;c.drawRect(23f,16f,35f,23f,p)}else if(kind=="crossing"){p.color=-1;for(i in 0..4)c.drawRect(13f+i*8f,21f,18f+i*8f,43f,p)}else if(kind=="bump"){p.color=-1;p.strokeWidth=5f;p.style=Paint.Style.STROKE;val path=android.graphics.Path();path.moveTo(13f,42f);path.lineTo(21f,42f);path.quadTo(32f,13f,43f,42f);path.lineTo(51f,42f);c.drawPath(path,p)}else if(kind=="railway"){p.color=-1;p.strokeWidth=4f; c.drawLine(21f,13f,21f,51f,p);c.drawLine(43f,13f,43f,51f,p);for(i in 0..4)c.drawLine(15f,16f+i*8f,49f,16f+i*8f,p)}else{p.color=-1;p.textAlign=Paint.Align.CENTER;p.typeface=Typeface.create(Typeface.DEFAULT,Typeface.BOLD);p.textSize=if(kind=="stop")16f else 34f;c.drawText(if(kind=="stop")"STOP" else if(kind=="give_way")"▽" else "!",32f,if(kind=="stop")38f else 44f,p)}
    return b
}
internal fun updateRoadHdLayer(style:Style,data:HdData,scale:Float=2.5f,show:Boolean=true) {
    val source=style.getSourceAs<GeoJsonSource>("vexa-hd-objects")?:GeoJsonSource("vexa-hd-objects").also{style.addSource(it)}
    if(style.getLayer("vexa-hd-symbols")==null){kinds.keys.forEach{style.addImage("hd-$it",iconBitmap(it))};val layer=SymbolLayer("vexa-hd-symbols","vexa-hd-objects").withProperties(iconImage(Expression.get("icon")),iconSize(.62f*scale),iconAllowOverlap(false),iconIgnorePlacement(false),iconPitchAlignment("viewport"));if(style.getLayer("vexa-driver-cursor-v12")!=null)style.addLayerBelow(layer,"vexa-driver-cursor-v12")else style.addLayer(layer)}
    (style.getLayer("vexa-hd-symbols") as? SymbolLayer)?.setProperties(iconSize(.62f*scale),visibility(if(show) "visible" else "none"))
    val features=JSONArray();data.objects.forEach{o->features.put(JSONObject().put("type","Feature").put("properties",JSONObject().put("icon","hd-${o.kind}").put("kind",o.kind).put("label",o.label)).put("geometry",JSONObject().put("type","Point").put("coordinates",JSONArray().put(o.point.longitude).put(o.point.latitude))))}
    source.setGeoJson(JSONObject().put("type","FeatureCollection").put("features",features).toString())
}
@Composable internal fun DriverRoadHdSettings(){
    val c=LocalContext.current;val p=prefs(c);var enabled by remember{mutableStateOf(p.getBoolean("enabled",true))};var sound by remember{mutableStateOf(p.getBoolean("sound",false))};var volume by remember{mutableStateOf(p.getInt("volume",70))};var lanes by remember{mutableStateOf(p.getBoolean("lanes",true))}
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text("Всплывающие дорожные предупреждения",Modifier.weight(1f));Switch(enabled,{enabled=it;p.edit().putBoolean("enabled",it).apply()})}
    if(enabled){Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text(if(sound)"Визуальные + звук" else "Только визуальные",Modifier.weight(1f));Switch(sound,{sound=it;p.edit().putBoolean("sound",it).apply()})};if(sound){Text("Громкость: $volume%");VexaSettingsSlider(volume.toFloat(),{volume=it.roundToInt();p.edit().putInt("volume",volume).apply()},valueRange=0f..100f)};kinds.forEach{(k,title)->var checked by remember{mutableStateOf(p.getBoolean(k,true))};Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text(title,Modifier.weight(1f));Switch(checked,{checked=it;p.edit().putBoolean(k,it).apply()})}}}
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text("Подсказки по полосам",Modifier.weight(1f));Switch(lanes,{lanes=it;p.edit().putBoolean("lanes",it).apply()})}
    Text("Порог превышения и звук скорости настраиваются в разделе «Спидометр».",style=MaterialTheme.typography.bodySmall)
}
private fun laneArrow(value:String):String=value.split(';').mapNotNull{when(it){"left","slight_left","sharp_left","merge_to_left"->"←";"right","slight_right","sharp_right","merge_to_right"->"→";"through"->"↑";"reverse"->"↶";else->null}}.distinct().joinToString("").ifBlank{"?"}
@Composable internal fun DriverRoadHdOverlay(data:HdData,fix:Location?,fresh:Boolean,route:List<NavPoint>,modifier:Modifier=Modifier, speedConfig:SpeedometerConfig=SpeedometerConfig()){
    val c=LocalContext.current;val p=prefs(c);var rev by remember{mutableIntStateOf(0)}
    DisposableEffect(p){val listener=android.content.SharedPreferences.OnSharedPreferenceChangeListener{_,_->rev++};p.registerOnSharedPreferenceChangeListener(listener);onDispose{p.unregisterOnSharedPreferenceChangeListener(listener)}}
    val speed=actualSpeed(fix,fresh);val road=matchedHdRoad(data,fix,fresh);val limit=road?.limit;val over=speed!=null && limit!=null && (fix?.speed ?: 0f)*3.6 >= limit+speedConfig.threshold
    val alert=remember(data,fix,fresh,route,rev){nextHdAlert(c,data,fix,fresh,route)}
    val recent=remember{mutableMapOf<String,Long>()};val sound=p.getBoolean("sound",false);val volume=p.getInt("volume",70)
    LaunchedEffect(alert?.obj?.id,sound,volume){val a=alert?:return@LaunchedEffect;val now=SystemClock.elapsedRealtime();if(sound && volume>0 && now-(recent[a.obj.id]?:-120_000)>90_000 && !DriverOfferAlerts.isPlaying()){recent[a.obj.id]=now;val t=runCatching{ToneGenerator(AudioManager.STREAM_MUSIC,volume.coerceIn(0,100))}.getOrNull();if(t!=null)try{t.startTone(ToneGenerator.TONE_PROP_BEEP2,300);delay(400)}finally{t.release()}};recent.entries.removeAll{now-it.value>300_000}}
    Column(modifier,horizontalAlignment=Alignment.End,verticalArrangement=Arrangement.spacedBy(5.dp)){

        if(over) Surface(shape=RoundedCornerShape(10.dp),color=Color(0xEEA32F2B)){Text("Превышение +${(speed?:0)-(limit?:0)} км/ч",Modifier.padding(8.dp),color=Color.White,fontSize=13.sp)}
        if(alert!=null)Surface(shape=RoundedCornerShape(10.dp),color=Color(0xF02A3C3D)){Row(Modifier.padding(7.dp),verticalAlignment=Alignment.CenterVertically){ val icon=remember(alert.obj.kind){iconBitmap(alert.obj.kind).asImageBitmap()};Image(icon,contentDescription=null,modifier=Modifier.size(29.dp));Spacer(Modifier.width(5.dp));Text("${alert.obj.label} · ${alert.metres} м",color=Color.White,fontSize=12.sp)}}
        if(route.size>=2 && p.getBoolean("lanes",true) && road?.turns!=null){val arrows=road.turns.orEmpty().split('|').map(::laneArrow);if(arrows.size in 1..12)Surface(shape=RoundedCornerShape(10.dp),color=Color(0xF02A3C3D)){Column(Modifier.padding(6.dp),horizontalAlignment=Alignment.CenterHorizontally){Text("Разрешённые направления",color=Color.White,fontSize=10.sp);Text(arrows.joinToString("  "),color=Color.White,fontSize=16.sp)}}}
    }
}
