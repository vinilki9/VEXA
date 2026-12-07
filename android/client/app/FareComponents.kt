package ru.vexa.client

import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import org.json.JSONObject
import java.math.BigDecimal

internal fun fareAmount(kopecks: Long): String =
    BigDecimal.valueOf(kopecks, 2).setScale(if (kopecks % 100L == 0L) 0 else 2).toPlainString().replace('.', ',')

internal fun tariffOptionLabel(label: String, amount: Long?): String = when (amount) {
    null -> label
    0L -> "$label · без доплаты"
    else -> "$label · +${fareAmount(amount)} ₽"
}

private val fareFields = listOf(
    "fare_base_price_kopecks" to "Базовая стоимость",
    "fare_distance_price_kopecks" to "Расстояние",
    "fare_time_price_kopecks" to "Время в пути",
    "fare_limit_adjustment_kopecks" to "Корректировка по лимитам тарифа",
    "fare_dynamic_adjustment_kopecks" to "Динамическая корректировка",
    "child_seat_surcharge_kopecks" to "Детское кресло",
    "animal_transport_surcharge_kopecks" to "Перевозка животного",
    "cargo_vehicle_surcharge_kopecks" to "Грузовой автомобиль",
    "cargo_loaders_surcharge_kopecks" to "Грузчики"
)

@Composable
internal fun FareComponents(order: JSONObject) {
    val rows = remember(order) {
        val serverLines = order.optJSONObject("price_breakdown")?.optJSONArray("lines")
        if (serverLines != null) {
            (0 until serverLines.length()).mapNotNull { index ->
                val line = serverLines.optJSONObject(index) ?: return@mapNotNull null
                val label = line.optString("label").takeIf { it.isNotBlank() } ?: return@mapNotNull null
                line.optString("amount_kopecks").toLongOrNull()?.let { label to it }
            }
        } else fareFields.mapNotNull { (key, label) ->
            order.optString(key).toLongOrNull()?.takeIf { it != 0L }?.let { label to it }
        }
    }
    if (rows.isEmpty()) return
    var open by remember(order) { mutableStateOf(false) }
    TextButton(onClick = { open = !open }) { Text(if (open) "Скрыть расчёт" else "Из чего сложилась цена") }
    if (open) Column {
        rows.forEach { (label, amount) ->
            Text("$label · ${fareAmount(amount)} ₽", style = MaterialTheme.typography.bodySmall)
        }
    }
}
