package ru.vexa.offline

import android.graphics.Paint
import android.graphics.Typeface
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.roundToInt

/** Separate full-screen editor: controls edit one zoom knot; save commits all knots atomically. */
@Composable
fun RoadStyleEditor68(settings: MapVisualSettings, onClose: () -> Unit, onSave: (String) -> Unit) {
    var zoom by remember { mutableStateOf(settings.standardZoom) }
    var profile by remember { mutableStateOf(settings.roadProfile) }
    var night by remember { mutableStateOf(false) }
    var perspective by remember { mutableStateOf(false) }
    var copy by remember { mutableStateOf<List<Float>?>(null) }
    val row = remember(zoom,profile,settings.streetLabelScale) { RoadLabelFit65.values(zoom,settings.streetLabelScale,profile) }
    fun key() = zoom.toString()
    fun write(values: List<Float>) {
        val j = JSONObject(profile)
        j.put(key(), JSONArray(values.map { it.toDouble() }))
        profile = j.toString()
    }
    fun reset() { val j = JSONObject(profile); j.remove(key()); profile=j.toString() }
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
            // Dialog has its own window. Consume its actual system bars, including three-button navigation.
            BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 8.dp, vertical = 2.dp)) {
                val fontScale = LocalDensity.current.fontScale
                val scrollFallback = maxHeight < 610.dp || fontScale > 1.15f || maxWidth < 320.dp
                Column(Modifier.fillMaxSize()) {
                    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                        VexaSectionBadge(vexaSectionIcon("Редактор дорог"), size = 30.dp)
                        Spacer(Modifier.width(6.dp))
                        Text("Редактор дорог", fontSize = 20.sp, modifier = Modifier.weight(1f), maxLines = 2)
                        TextButton(onClick = onClose, contentPadding = PaddingValues(horizontal = 6.dp)) { Text("Закрыть", fontSize = 13.sp) }
                    }
                    // Header and save controls are outside the scrolling region.
                    Column(Modifier.weight(1f).fillMaxWidth().then(if (scrollFallback) Modifier.verticalScroll(rememberScrollState()) else Modifier), verticalArrangement = Arrangement.spacedBy(0.dp)) {
                        RoadPreview68(row, night, perspective, Modifier.fillMaxWidth().then(if (scrollFallback) Modifier.height(100.dp) else Modifier.weight(1f)))
                        Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                            TextButton(onClick = { zoom = (zoom - .5).coerceAtLeast(0.0) }, modifier = Modifier.width(48.dp), contentPadding = PaddingValues(0.dp)) { Text("−", fontSize = 16.sp) }
                            Text("Zoom $zoom", fontSize = 13.sp, modifier = Modifier.weight(1f), maxLines = 1)
                            TextButton(onClick = { zoom = (zoom + .5).coerceAtMost(22.0) }, modifier = Modifier.width(48.dp), contentPadding = PaddingValues(0.dp)) { Text("+", fontSize = 16.sp) }
                            TextButton(onClick = { perspective = !perspective }, contentPadding = PaddingValues(horizontal = 6.dp)) { Text(if (perspective) "3D" else "2D", fontSize = 12.sp) }
                            TextButton(onClick = { night = !night }, contentPadding = PaddingValues(horizontal = 6.dp)) { Text(if (night) "Ночь" else "День", fontSize = 12.sp) }
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("Дорога · px", fontSize = 11.sp, lineHeight = 14.sp, modifier = Modifier.weight(1f))
                            Text("Название · px", fontSize = 11.sp, lineHeight = 14.sp, modifier = Modifier.weight(1f))
                        }
                        for (i in 0..4) {
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(listOf("Магистрали", "Крупные улицы", "Средние улицы", "Мелкие улицы", "Проезды")[i] + "  " + fmt68(row[i]), fontSize = 11.sp, lineHeight = 14.sp, modifier = Modifier.weight(1f), maxLines = 2)
                                Text(fmt68(row[i+5]) + if (row[i+5] > row[i]*1.25f) " → " + fmt68(row[i]*1.25f) else "", fontSize = 11.sp, lineHeight = 14.sp, modifier = Modifier.weight(1f), maxLines = 2)
                            }
                            Row(Modifier.fillMaxWidth().height(48.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Slider(value = row[i].coerceIn(.05f,65f), onValueChange = { n -> write(row.toMutableList().apply { set(i,n) }) }, valueRange = .05f..65f, modifier = Modifier.weight(1f).fillMaxHeight())
                                Slider(value = row[i+5].coerceIn(0f,40f), onValueChange = { n -> write(row.toMutableList().apply { set(i+5,n) }) }, valueRange = 0f..40f, modifier = Modifier.weight(1f).fillMaxHeight())
                            }
                        }
                        Text("→ Фактический размер с учётом ширины дороги", fontSize = 10.sp, lineHeight = 13.sp)
                    }
                    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalAlignment = Alignment.CenterVertically) {
                        TextButton(onClick = { copy = row }, modifier = Modifier.weight(1f), contentPadding = PaddingValues(0.dp)) { Text("Копия", fontSize = 11.sp, maxLines = 2) }
                        TextButton(onClick = { copy?.let { write(it) } }, enabled = copy != null, modifier = Modifier.weight(1f), contentPadding = PaddingValues(0.dp)) { Text("Вставить", fontSize = 11.sp, maxLines = 2) }
                        TextButton(onClick = { reset() }, modifier = Modifier.weight(1f), contentPadding = PaddingValues(0.dp)) { Text("Сброс Zoom", fontSize = 11.sp, maxLines = 2) }
                        TextButton(onClick = { profile = "{}" }, modifier = Modifier.weight(1f), contentPadding = PaddingValues(0.dp)) { Text("Сброс всё", fontSize = 11.sp, maxLines = 2) }
                    }
                    Button(onClick = { onSave(profile) }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp), contentPadding = PaddingValues(4.dp)) { Text("Применить", fontSize = 13.sp) }
                }
            }
        }
    }
}
private fun fmt68(x:Float):String = ((x*10).roundToInt()/10f).toString()

/** Schematic sample. Width and font use the same style-pixel units and cap as real map. */
@Composable private fun RoadPreview68(row:List<Float>,night:Boolean,perspective:Boolean,modifier:Modifier) {
    Canvas(modifier) {
        drawRect(if(night) Color(0xFF151D21) else Color(0xFFF5F0D9))
        val w=size.width; val h=size.height; val d=density
        if(w<=0f || h<=0f) return@Canvas
        drawIntoCanvas { c ->
            val cv=c.nativeCanvas
            cv.save(); cv.clipRect(0f,0f,w,h)
            if(perspective) {cv.translate(w*.08f,h*.05f);cv.skew(-.12f,0f);cv.scale(.98f,.90f)}
            val p=Paint(Paint.ANTI_ALIAS_FLAG)
            p.color=(if(night) Color(0xFF35494B) else Color(0xFFD5CFC0)).toArgb()
            for(x in listOf(.05f,.37f,.72f)) for(y in listOf(.05f,.81f)) cv.drawRect(w*x,h*y,w*(x+.13f),h*(y+.11f),p)
            p.color=(if(night) Color(0xFF30473A) else Color(0xFFBBD9AC)).toArgb();cv.drawRect(w*.76f,h*.32f,w*.96f,h*.5f,p)
            val names=listOf("Ленинградское ш.","улица Мира","Весенняя ул.","Лесная ул.","Проезд")
            val ys=listOf(.25f,.40f,.55f,.70f,.85f)
            p.strokeCap=Paint.Cap.ROUND
            for(i in 0..4) {
                val y=h*ys[i]; val rw=row[i]*d
                p.color=(if(night) Color(0xFF0D171A) else Color(0xFFA4B19D)).toArgb();p.strokeWidth=rw/.88f;cv.drawLine(w*.03f,y,w*.97f,y,p)
                p.color=(if(night) Color(0xFF5D797B) else if(i==0) Color(0xFFF5E2B7) else Color(0xFFFFFDF8)).toArgb();p.strokeWidth=rw;cv.drawLine(w*.03f,y,w*.97f,y,p)
                val fs=minOf(row[i+5],row[i]*1.25f)*d
                if(fs>=1f) {p.color=(if(night) Color(0xFFE6EDE7) else Color(0xFF34483E)).toArgb();p.typeface=Typeface.create("sans-serif",Typeface.NORMAL);p.textSize=fs;p.textAlign=Paint.Align.CENTER;val fm=p.fontMetrics;cv.drawText(names[i],w*.5f,y-(fm.ascent+fm.descent)/2,p)}
            }
            p.color=(if(night) Color.White else Color(0xFF435249)).toArgb();p.textSize=10*d;p.textAlign=Paint.Align.LEFT;cv.drawText("Схематический предпросмотр",6*d,12*d,p)
            cv.restore()
        }
    }
}
