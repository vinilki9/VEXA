package ru.vexa.client

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.BorderStroke

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun PassengerPaymentSheet(selected: String, onSelect: (String) -> Unit, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Оплата", style = MaterialTheme.typography.headlineSmall)
            VexaClientPreferences.paymentMethods.forEach { method ->
                Surface(shape = RoundedCornerShape(18.dp),
                    color = if (selected == method) MaterialTheme.colorScheme.primaryContainer
                        else MaterialTheme.colorScheme.surfaceVariant,
                    border = BorderStroke(if (selected == method) 2.dp else 1.dp,
                        if (selected == method) MaterialTheme.colorScheme.primary
                        else MaterialTheme.colorScheme.outlineVariant)) {
                    Row(Modifier.fillMaxWidth().selectable(selected == method, role = Role.RadioButton,
                        onClick = { onSelect(method) }).padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        RadioButton(selected == method, onClick = null)
                        Column(Modifier.weight(1f)) {
                            Text(method, style = MaterialTheme.typography.titleSmall)
                            val description = when (method) {
                                "Наличные" -> "Водителю после поездки"
                                "Перевод водителю" -> "По реквизитам водителя"
                                else -> "При подключённом платёжном сервисе"
                            }
                            Text(description, style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            TextButton(onClick = onDismiss, modifier = Modifier.fillMaxWidth()) { Text("Готово") }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun PassengerWishesSheet(tariff: PassengerTariff, child: Boolean, animal: Boolean,
    onApply: (Boolean, Boolean) -> Unit, onDismiss: () -> Unit) {
    var seat by remember(tariff.id) { mutableStateOf(child) }
    var pet by remember(tariff.id) { mutableStateOf(animal) }
    ModalBottomSheet(onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Пожелания", style = MaterialTheme.typography.headlineSmall)
            WishOption("Детское кресло", tariff.seatFee, seat) { seat = it }
            WishOption("Перевозка животного", tariff.petFee, pet) { pet = it }
            Text("Доплаты учитываются при расчёте стоимости", style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Button(onClick = { onApply(seat, pet) }, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
                Text("Применить")
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun WishOption(title: String, fee: Long?, checked: Boolean, onChange: (Boolean) -> Unit) {
    Surface(shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.surfaceVariant,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Row(Modifier.fillMaxWidth().toggleable(checked, role = Role.Checkbox, onValueChange = onChange)
            .padding(12.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Checkbox(checked, onCheckedChange = null)
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(fee?.let { if (it == 0L) "Без доплаты" else "+${fareAmount(it)} ₽" }
                    ?: "По расчёту тарифа", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}
