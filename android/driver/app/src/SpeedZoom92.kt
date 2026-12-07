package ru.vexa.driver

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.roundToInt

internal data class SpeedZoom92(val enabled: Boolean = true, val start: Int = 60, val step: Int = 15, val percent: Int = 10) {
    companion object {
        val revision = mutableIntStateOf(0)
        private const val PREFS = "vexa_speed_zoom92"
        fun load(c: Context): SpeedZoom92 = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE).let {
            SpeedZoom92(it.getBoolean("enabled",true),it.getInt("start",60).coerceIn(30,90),it.getInt("step",15).coerceIn(5,30),it.getInt("percent",10).coerceIn(5,25))
        }
        fun save(c: Context, v: SpeedZoom92) {
            c.getSharedPreferences(PREFS,Context.MODE_PRIVATE).edit().putBoolean("enabled",v.enabled)
                .putInt("start",v.start).putInt("step",v.step).putInt("percent",v.percent).apply()
            revision.intValue++
        }
    }
}
@Composable internal fun SpeedZoomSettings92(context: Context) {
    var v by remember(context) { mutableStateOf(SpeedZoom92.load(context)) }
    fun save(next: SpeedZoom92) { v=next; SpeedZoom92.save(context,next) }
    Row(Modifier.fillMaxWidth(), verticalAlignment=Alignment.CenterVertically) {
        Text("Автоматический масштаб", Modifier.weight(1f),fontSize=13.sp)
        Switch(checked=v.enabled,onCheckedChange={save(v.copy(enabled=it))})
    }
    if(v.enabled) {
        SpeedZoomSlider92("Начальная скорость",v.start,30..90,"км/ч"){save(v.copy(start=it))}
        SpeedZoomSlider92("Шаг скорости",v.step,5..30,"км/ч"){save(v.copy(step=it))}
        SpeedZoomSlider92("Отдаление за шаг",v.percent,5..25,"%"){save(v.copy(percent=it))}
    }
    Text("Ручной масштаб действует до возврата в автоматический режим через компас.",fontSize=11.sp)
    TextButton(onClick={save(SpeedZoom92())}) { Text("Стандартные параметры") }
}
@Composable private fun SpeedZoomSlider92(label:String,value:Int,range:IntRange,unit:String,save:(Int)->Unit) {
    var draft by remember(value) { mutableStateOf(value.toFloat()) }
    Text("$label: ${(draft/5).roundToInt()*5} $unit",fontSize=12.sp)
    Slider(value=draft,onValueChange={draft=it},onValueChangeFinished={save((draft/5).roundToInt()*5)},
        valueRange=range.first.toFloat()..range.last.toFloat(),steps=(range.last-range.first)/5-1)
}
