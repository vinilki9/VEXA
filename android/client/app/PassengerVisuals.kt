package ru.vexa.client

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.DirectionsCar
import androidx.compose.material.icons.filled.LocalShipping
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription

@Composable
internal fun PassengerTariffCards(items: List<PassengerTariff>, selected: String,
    enabled: Boolean, onSelect: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        items.forEach { item ->
            val active = item.id == selected
            Surface(onClick = { onSelect(item.id) }, enabled = enabled,
                shape = RoundedCornerShape(12.dp),
                color = if (active) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
                border = BorderStroke(if (active) 2.dp else 1.dp,
                    if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.width(118.dp).heightIn(min = 84.dp)) {
                Column(Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Icon(if (item.cargo) Icons.Default.LocalShipping else Icons.Default.DirectionsCar,
                            contentDescription = null, modifier = Modifier.size(22.dp),
                            tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.weight(1f))
                        if (active) Icon(Icons.Default.Check, "Выбран", Modifier.size(18.dp),
                            tint = MaterialTheme.colorScheme.primary)
                    }
                    Text(item.name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(item.minimum?.let { "от ${fareAmount(it)} ₽" } ?: "По расчёту",
                        style = MaterialTheme.typography.bodySmall,
                        color = if (active) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
internal fun PassengerChoiceRow(title: String, value: String, enabled: Boolean = true, onClick: () -> Unit) {
    Surface(onClick = onClick, enabled = enabled, shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
        Row(Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            if (title == "Откуда" || title == "Куда") {
                Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(10.dp)) {
                    Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
                        Text(if (title == "Откуда") "А" else "Б", color = MaterialTheme.colorScheme.onPrimaryContainer,
                            fontWeight = FontWeight.Bold)
                    }
                }
            }
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(value, style = MaterialTheme.typography.bodyMedium, maxLines = 1,
                    overflow = TextOverflow.Ellipsis)
            }
            Text("›", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.primary)
        }
    }
}

@Composable
internal fun PassengerRouteSummary(pickup: String, destination: String) {
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(16.dp)) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf("А" to pickup, "Б" to destination).forEach { (label, address) ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Surface(color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(8.dp)) {
                        Box(Modifier.size(28.dp), contentAlignment = Alignment.Center) {
                            Text(label, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
                        }
                    }
                    Text(address, style = MaterialTheme.typography.bodyMedium, maxLines = 2,
                        overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                }
            }
        }
    }
}

@Composable
internal fun PassengerTripProgress(status: String) {
    val index = when (status) {
        "new", "accepted" -> 0
        "assigned" -> 1
        "arrived" -> 2
        "in_progress" -> 3
        "completed" -> 4
        else -> return
    }
    Row(Modifier.fillMaxWidth().semantics {
        contentDescription = "Этап поездки: " + when (status) {
            "new", "accepted" -> "поиск машины"
            "assigned" -> "машина едет"
            "arrived" -> "машина на месте"
            "in_progress" -> "поездка"
            else -> "завершена"
        }
    }, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
        repeat(5) { segment ->
            Surface(color = if (segment <= index) MaterialTheme.colorScheme.primary
                else MaterialTheme.colorScheme.outline,
                shape = RoundedCornerShape(3.dp), modifier = Modifier.weight(1f).height(4.dp)) {}
        }
    }
}

@androidx.compose.ui.tooling.preview.Preview(name = "VEXA · тарифы · ночь", widthDp = 360,
    uiMode = android.content.res.Configuration.UI_MODE_NIGHT_YES)
@androidx.compose.ui.tooling.preview.Preview(name = "VEXA · тарифы · день", widthDp = 320,
    uiMode = android.content.res.Configuration.UI_MODE_NIGHT_NO)
@Composable
private fun TariffsNightPreview() {
    MaterialTheme(colorScheme = if (androidx.compose.foundation.isSystemInDarkTheme()) VexaDesign.darkScheme() else VexaDesign.lightScheme()) {
        Surface {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Куда едем?", style = MaterialTheme.typography.headlineSmall)
                PassengerTariffCards(listOf(
                    PassengerTariff("a", "Стандарт", false, 15000, 3, null, null),
                    PassengerTariff("b", "Комфорт", false, 22000, 3, null, null)),
                    "a", true, {})
                PassengerChoiceRow("Оплата", "Наличные", onClick = {})
                PassengerChoiceRow("Пожелания", "Детское кресло", onClick = {})
                PassengerRouteSummary("Лесная улица, 8", "Железнодорожный вокзал")
                PassengerTripProgress("assigned")
            }
        }
    }
}
