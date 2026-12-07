package ru.vexa.client

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp

@Composable
internal fun TripDetails(number: String, pickup: String, destination: String, fare: String?, paymentMethod: String? = null, pickupComment: String? = null, extras: List<String> = emptyList(), cargoDescription: String? = null) {
    val context = LocalContext.current
    var expanded by rememberSaveable(number) { mutableStateOf(false) }
    var feedback by remember(number) { mutableStateOf("") }
    PassengerRouteSummary(pickup, destination)
    if (extras.isNotEmpty()) Text(extras.joinToString(" · "), style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.primary)
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        TextButton(onClick = { expanded = !expanded; feedback = "" }, modifier = Modifier.weight(1f)) {
            Text(if (expanded) "Скрыть детали" else "Детали поездки")
        }
        fare?.let { Text("$it ₽", style = MaterialTheme.typography.titleMedium) }
    }
    if (expanded) {
        HorizontalDivider()
        pickupComment?.takeIf { it.isNotBlank() }?.let {
            Text("Комментарий к подаче", style = MaterialTheme.typography.labelSmall)
            Text(it, style = MaterialTheme.typography.bodyMedium)
        }
        cargoDescription?.takeIf { it.isNotBlank() }?.let {
            Text("Описание груза", style = MaterialTheme.typography.labelSmall)
            Text(it, style = MaterialTheme.typography.bodyMedium)
        }
        val payment = when (paymentMethod) {
            "cash" -> "Наличные"
            "driver_transfer" -> "Перевод водителю"
            "card" -> "Банковская карта"
            "sbp" -> "СБП"
            else -> null
        }
        payment?.let { Text("Способ оплаты · $it", style = MaterialTheme.typography.bodyMedium) }
        Text("Заказ № $number", style = MaterialTheme.typography.bodySmall)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            TextButton(modifier = Modifier.weight(1f), onClick = {
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("Номер заказа VEXA", number))
                feedback = "Номер скопирован"
            }) { Text("Скопировать №") }
            TextButton(modifier = Modifier.weight(1f), onClick = {
                runCatching { VexaRideShare.share(context, number, pickup, destination) }
                    .onFailure { feedback = "Не удалось открыть меню отправки" }
            }) { Text("Поделиться") }
        }
        if (feedback.isNotBlank()) Text(feedback, style = MaterialTheme.typography.bodySmall)
    }
}

@androidx.compose.ui.tooling.preview.Preview(name = "Поездка · компактно", widthDp = 320)
@Composable
private fun TripDetailsPreview() {
    MaterialTheme(colorScheme = VexaDesign.darkScheme()) {
        Surface { Column(Modifier.padding(12.dp)) {
            Text("Водитель на месте", style = MaterialTheme.typography.titleLarge)
            TripDetails("DEMO-12", "Лесная улица, 8", "Вокзал", "325,50")
        } }
    }
}
