package ru.vexa.offline

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import java.util.Calendar

enum class MapAppearance(val label: String) {
    DAY("День"), NIGHT("Ночь"), AUTO("Авто");
    fun next() = entries[(ordinal + 1) % entries.size]
    fun isNight(hour: Int) = this == NIGHT || (this == AUTO && (hour < 7 || hour >= 19))
    companion object {
        fun load(context: Context): MapAppearance {
            val value = context.getSharedPreferences("vexa_map_display", Context.MODE_PRIVATE).getString("appearance", "DAY")
            return entries.firstOrNull { it.name == value } ?: DAY
        }
        fun save(context: Context, value: MapAppearance) {
            context.getSharedPreferences("vexa_map_display", Context.MODE_PRIVATE).edit().putString("appearance", value.name).apply()
            OfflineMapMode.changeCounter.intValue++
        }
    }
}
@Composable
fun rememberMapNight(appearance: MapAppearance): Boolean {
    var hour by remember { mutableIntStateOf(Calendar.getInstance().get(Calendar.HOUR_OF_DAY)) }
    LaunchedEffect(appearance) {
        while (true) {
            hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
            delay(60_000L)
        }
    }
    return appearance.isNight(hour)
}
@Composable
fun MapAppearanceSelector() {
    val context = LocalContext.current
    var appearance by remember { mutableStateOf(MapAppearance.load(context)) }
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text("Оформление карты", style = MaterialTheme.typography.labelLarge)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            MapAppearance.entries.forEach { item ->
                FilterChip(selected = appearance == item, onClick = { appearance = item; MapAppearance.save(context, item) }, label = { Text(item.label) })
            }
        }
    }
}
