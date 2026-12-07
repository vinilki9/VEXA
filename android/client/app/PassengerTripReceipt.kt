package ru.vexa.client

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.json.JSONObject

@Composable
internal fun PassengerTripReceipt(order: JSONObject) {
    Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.primaryContainer,
        border = androidx.compose.foundation.BorderStroke(1.dp,
            MaterialTheme.colorScheme.primary.copy(alpha = 0.30f))) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Стоимость поездки", style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onPrimaryContainer)
            Text(order.passengerFare()?.let { "$it ₽" } ?: "Стоимость уточняется",
                style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onPrimaryContainer)
            val payment = when (order.optString("payment_method")) {
                "cash" -> "Наличные"
                "driver_transfer" -> "Перевод водителю"
                "card" -> "Банковская карта"
                "sbp" -> "СБП"
                else -> null
            }
            if (payment != null) Text("$payment", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onPrimaryContainer)
            FareComponents(order)
        }
    }
}
