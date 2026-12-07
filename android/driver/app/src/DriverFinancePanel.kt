
package ru.vexa.driver

import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import kotlinx.coroutines.launch
import java.math.BigDecimal
import java.math.RoundingMode
import java.util.UUID

private val FinanceTeal = VexaDesign.mutedTeal
private fun moneyGreen(dark: Boolean) = if (dark) VexaDesign.calmGreen else VexaDesign.lightGreen

@Composable
internal fun DriverMoneyAmount(value: String, dark: Boolean, size: Int = 36) {
    Text(value, color = moneyGreen(dark), fontSize = size.sp,
        lineHeight = (size + 6).sp, fontWeight = FontWeight.Bold,
        fontFamily = FontFamily.SansSerif)
}

private val FinanceMuted = VexaDesign.lightScheme().onSurfaceVariant

private fun formatFinanceMoney(kopecks: Long): String {
    val rubles = kopecks / 100
    val remainder = kotlin.math.abs(kopecks % 100)

    return "%,d.%02d ₽".format(
        java.util.Locale("ru", "RU"),
        rubles,
        remainder
    )
}

private fun paymentMethodLabel(method: String): String {
    return when (method) {
        "cash" -> "Наличные"
        "driver_transfer" -> "Перевод водителю"
        "card" -> "Банковская карта"
        "sbp" -> "СБП"
        else -> method
    }
}

private fun walletTransactionLabel(type: String): String {
    return when (type) {
        "commission_debit" -> "Комиссия VEXA"
        "electronic_earning_credit" -> "Зачисление за поездку"
        "payout_reserve" -> "Резервирование выплаты"
        "payout_release" -> "Возврат резерва выплаты"
        "payout_completed" -> "Выплата"
        "manual_adjustment" -> "Корректировка баланса"
        else -> "Операция по кошельку"
    }
}

private fun formatWalletDate(value: String): String {
    if (value.isBlank()) return "Дата не указана"
    return value.replace("T", " ")
        .removeSuffix("Z")
        .take(16)
}

@Composable
fun DriverFinancePanel(
    dark: Boolean,
    foregroundColor: Color,
    secondaryText: Color,
    externalRefresh: Int = 0,
    onRefreshState: (Boolean, Boolean) -> Unit = { _, _ -> }
) {
    var summary by remember {
        mutableStateOf<JSONObject?>(null)
    }

    var transactions by remember {
        mutableStateOf(listOf<JSONObject>())
    }

    var settlementProfile by remember { mutableStateOf<JSONObject?>(null) }
    var payoutMethods by remember { mutableStateOf(listOf<JSONObject>()) }
    var payouts by remember { mutableStateOf(listOf<JSONObject>()) }
    var showWithdrawDialog by remember { mutableStateOf(false) }
    var withdrawAmount by rememberSaveable { mutableStateOf("") }
    var pendingPayoutKey by rememberSaveable { mutableStateOf<String?>(null) }
    var withdrawError by remember { mutableStateOf("") }
    var withdrawBusy by remember { mutableStateOf(false) }
    var selectedSettlementType by remember { mutableStateOf("self_employed") }
    var selectedFleetId by remember { mutableStateOf("") }

    var selectedOrder by remember {
        mutableStateOf<JSONObject?>(null)
    }

    var orderLoading by remember {
        mutableStateOf(false)
    }

    var orderError by remember {
        mutableStateOf("")
    }

    val coroutineScope = rememberCoroutineScope()

    var loading by remember {
        mutableStateOf(false)
    }

    var errorMessage by remember {
        mutableStateOf("")
    }

    var refreshKey by remember {
        mutableStateOf(0)
    }

    LaunchedEffect(loading, withdrawBusy) { onRefreshState(loading, withdrawBusy) }
    LaunchedEffect(refreshKey, externalRefresh) {
        loading = true
        errorMessage = ""

        val result = withContext(Dispatchers.IO) {
            try {
                val loadedSummary =
                    DriverApiClient.getFinanceSummary()

                val history =
                    DriverApiClient.getWalletTransactions(
                        limit = 50,
                        offset = 0
                    )

                val array = history.optJSONArray("items")
                val loadedTransactions =
                    mutableListOf<JSONObject>()

                if (array != null) {
                    for (index in 0 until array.length()) {
                        loadedTransactions.add(
                            array.getJSONObject(index)
                        )
                    }
                }

                val profile = DriverApiClient.getSettlementProfile()
                val methods = DriverApiClient.getPayoutMethods().optJSONArray("items")
                val requests = DriverApiClient.getPayoutRequests().optJSONArray("items")
                val methodItems = mutableListOf<JSONObject>()
                val payoutItems = mutableListOf<JSONObject>()
                if (methods != null) for (i in 0 until methods.length()) methodItems.add(methods.getJSONObject(i))
                if (requests != null) for (i in 0 until requests.length()) payoutItems.add(requests.getJSONObject(i))
                settlementProfile = profile
                selectedSettlementType = profile.optString("payment_type", "self_employed")
                    .takeIf { it in setOf("self_employed", "sole_proprietor", "fleet_driver") }
                    ?: "self_employed"
                selectedFleetId = profile.optString("fleet_organization_id", "")
                    .takeUnless { it == "null" } ?: ""
                payoutMethods = methodItems
                payouts = payoutItems
                Triple(loadedSummary, loadedTransactions, null as String?)
            } catch (exception: kotlinx.coroutines.CancellationException) { throw exception }
            catch (exception: Exception) {
                Triple(
                    null,
                    emptyList<JSONObject>(),
                    exception.message
                        ?: "Не удалось загрузить финансы"
                )
            }
        }

        summary = result.first
        transactions = result.second
        errorMessage = result.third.orEmpty()
        loading = false
    }

    val cardColor = if (dark) {
        VexaDesign.surfaceDark
    } else {
        Color.White
    }

    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(22.dp),
        colors = CardDefaults.cardColors(
            containerColor = cardColor
        ),
        elevation = CardDefaults.cardElevation(
            defaultElevation = if (dark) 0.dp else 2.dp
        )
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(
                    modifier = Modifier.weight(1f)
                ) {
                    Text(
                        text = "Мои финансы",
                        color = foregroundColor,
                        fontSize = 19.sp,
                        fontWeight = FontWeight.Bold
                    )

                    Text(
                        text = "Заработок и комиссия сервиса",
                        color = secondaryText,
                        fontSize = 11.sp
                    )
                }

                Button(
                    onClick = {
                        if (!loading && !withdrawBusy) {
                            refreshKey++
                        }
                    },
                    enabled = !loading && !withdrawBusy,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = FinanceTeal,
                        contentColor = VexaDesign.graphite
                    ),
                    shape = RoundedCornerShape(12.dp)
                ) {
                    Text(
                        text = if (errorMessage.isNotBlank()) "Повторить" else "↻",
                        modifier = Modifier.semantics { contentDescription = "Обновить финансы" },
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }

            if (loading && summary == null) {
                CircularProgressIndicator(
                    modifier = Modifier.align(Alignment.CenterHorizontally),
                    color = FinanceTeal
                )
            }

            if (errorMessage.isNotBlank()) {
                Text(
                    text = errorMessage,
                    color = MaterialTheme.colorScheme.error,
                    fontSize = 12.sp
                )
            }

            val data = summary

            if (data != null) {
                val wallet = data.optJSONObject("wallet")
                val withdrawal = wallet?.optJSONObject("payouts")
                val balance = wallet?.optLong("available_kopecks") ?: 0L
                val providerEnabled = withdrawal?.optBoolean("enabled", false) == true
                val providerMode = withdrawal?.optString("provider_mode") ?: "disabled"
                Text("Доступно к выводу", color = secondaryText, fontSize = 13.sp)
                DriverMoneyAmount(formatFinanceMoney(balance), dark)
                val financialStatus = settlementProfile?.optString("verification_status", "not_submitted")
                    ?: "not_submitted"
                Text("Финансовый профиль: $financialStatus", color = secondaryText, fontSize = 12.sp)
                if (financialStatus == "not_submitted" || financialStatus == "pending") {
                    Text("Укажите способ работы. Вывод потребует проверки документов.",
                        color = secondaryText, fontSize = 12.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("self_employed" to "Самозанятый", "sole_proprietor" to "ИП",
                            "fleet_driver" to "Таксопарк").forEach { (code, label) ->
                            TextButton(onClick = { selectedSettlementType = code }) {
                                Text(if (selectedSettlementType == code) "✓ $label" else label, fontSize = 11.sp)
                            }
                        }
                    }
                    if (selectedSettlementType == "fleet_driver") {
                        OutlinedTextField(value = selectedFleetId, onValueChange = { selectedFleetId = it },
                            label = { Text("UUID организации таксопарка") }, singleLine = true)
                    }
                    Button(onClick = {
                        coroutineScope.launch {
                            withdrawBusy = true
                            try {
                                withContext(Dispatchers.IO) {
                                    DriverApiClient.updateSettlementProfile(
                                        selectedSettlementType,
                                        if (selectedSettlementType == "fleet_driver") selectedFleetId.trim() else null)
                                }
                                withdrawError = ""
                                refreshKey++
                            } catch (e: Exception) {
                                withdrawError = e.message ?: "Не удалось сохранить профиль"
                            } finally { withdrawBusy = false }
                        }
                    }, enabled = !withdrawBusy, colors = ButtonDefaults.buttonColors(
                        containerColor = FinanceTeal, contentColor = VexaDesign.graphite)) {
                        Text("Сохранить тип работы")
                    }
                }

                if (providerEnabled && financialStatus == "verified") {
                    if (payoutMethods.isNotEmpty()) {
                        Button(onClick = { showWithdrawDialog = true },
                            enabled = balance >= 1000 && !withdrawBusy,
                            colors = ButtonDefaults.buttonColors(containerColor = FinanceTeal,
                                contentColor = VexaDesign.graphite)) {
                            Text("Вывести")
                        }
                    } else if (providerMode == "mock") {
                        TextButton(onClick = {
                            coroutineScope.launch {
                                withdrawBusy = true
                                try {
                                    withContext(Dispatchers.IO) { DriverApiClient.createMockPayoutMethod() }
                                    refreshKey++
                                } catch (e: Exception) { withdrawError = e.message ?: "Ошибка" }
                                finally { withdrawBusy = false }
                            }
                        }) { Text("Создать тестовые реквизиты") }
                    }
                } else {
                    Text(if (providerMode == "mock") "Для тестового вывода требуется проверка финансового профиля оператором."
                         else "Вывод недоступен до проверки реквизитов и подключения банка.",
                         color = secondaryText, fontSize = 12.sp)
                }
                if (withdrawError.isNotBlank()) {
                    Text(withdrawError, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
                }
                payouts.take(5).forEach { item ->
                    Text("Заявка: ${formatFinanceMoney(item.optLong("amount_kopecks"))} · ${item.optString("status")}",
                         color = secondaryText, fontSize = 12.sp)
                }
                if (showWithdrawDialog && payoutMethods.isNotEmpty()) {
                    AlertDialog(
                        onDismissRequest = { if (!withdrawBusy) showWithdrawDialog = false },
                        title = { Text("Запросить вывод") },
                        text = {
                            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("Реквизиты: ${payoutMethods[0].optString("masked_details")}")
                                Text("Введите сумму в рублях (тестовый режим)")
                                OutlinedTextField(value = withdrawAmount,
                                    onValueChange = { withdrawAmount = it; pendingPayoutKey = null },
                                    singleLine = true, label = { Text("Сумма ₽") })
                                Text("Операция создаёт только заявку. Реального перевода нет.", fontSize = 11.sp)
                            }
                        },
                        confirmButton = {
                            TextButton(enabled = !withdrawBusy, onClick = {
                                val amount = try {
                                    BigDecimal(withdrawAmount.replace(',', '.'))
                                        .multiply(BigDecimal(100)).setScale(0, RoundingMode.UNNECESSARY).longValueExact()
                                } catch (_: Exception) { -1L }
                                if (amount < 1000 || amount > balance) {
                                    withdrawError = "Сумма должна быть от 10 ₽ до доступного остатка"
                                    showWithdrawDialog = false
                                } else {
                                    val requestKey = pendingPayoutKey ?: UUID.randomUUID().toString().also {
                                        pendingPayoutKey = it
                                    }
                                    withdrawBusy = true
                                    coroutineScope.launch {
                                        try {
                                            withContext(Dispatchers.IO) {
                                                DriverApiClient.createPayoutRequest(amount,
                                                    payoutMethods[0].getString("id"), requestKey)
                                            }
                                            showWithdrawDialog = false
                                            pendingPayoutKey = null
                                            withdrawAmount = ""
                                            refreshKey++
                                        } catch (e: Exception) {
                                            withdrawError = e.message ?: "Ошибка выплаты"
                                            showWithdrawDialog = false
                                        } finally { withdrawBusy = false }
                                    }
                                }
                            }) { Text("Запросить") }
                        },
                        dismissButton = { TextButton(onClick = { showWithdrawDialog = false }) { Text("Отмена") } }
                    )
                }
                HorizontalDivider(color = secondaryText.copy(alpha = 0.2f))

                val fare = data.optLong("fare_total_kopecks")
                val commission =
                    data.optLong("commission_total_kopecks")
                val earnings =
                    data.optLong("earnings_total_kopecks")

                val trips = data.optInt("completed_trips")
                val rating = data.optString("current_rating", "—")
                val commissionRate =
                    data.optString(
                        "current_commission_rate_percent",
                        "—"
                    )

                HorizontalDivider(
                    color = secondaryText.copy(alpha = 0.2f)
                )

                Text("Ваш заработок", color = secondaryText, fontSize = 13.sp)
                DriverMoneyAmount(formatFinanceMoney(earnings), dark, size = 30)

                FinanceMetric(
                    title = "Ожидает подтверждения банка",
                    value = formatFinanceMoney(data.optLong("awaiting_electronic_payment_kopecks")),
                    foregroundColor = foregroundColor,
                    secondaryText = secondaryText
                )

                FinanceMetric(
                    title = "Общая стоимость поездок",
                    value = formatFinanceMoney(fare),
                    foregroundColor = foregroundColor,
                    secondaryText = secondaryText
                )

                FinanceMetric(
                    title = "Комиссия сервиса",
                    value = formatFinanceMoney(commission),
                    foregroundColor = foregroundColor,
                    secondaryText = secondaryText
                )

                HorizontalDivider(
                    color = secondaryText.copy(alpha = 0.2f)
                )

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    FinanceInfo(
                        title = "Рейтинг",
                        value = rating,
                        foregroundColor = foregroundColor,
                        secondaryText = secondaryText
                    )

                    FinanceInfo(
                        title = "Комиссия сейчас",
                        value = "$commissionRate%",
                        foregroundColor = foregroundColor,
                        secondaryText = secondaryText
                    )

                    FinanceInfo(
                        title = "Поездки",
                        value = trips.toString(),
                        foregroundColor = foregroundColor,
                        secondaryText = secondaryText
                    )
                }
            }

            HorizontalDivider(
                color = secondaryText.copy(alpha = 0.2f)
            )

            Text(
                text = "История кошелька",
                color = foregroundColor,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold
            )

            if (transactions.isEmpty() && !loading) {
                Text(
                    text = "Операций по кошельку пока нет",
                    color = secondaryText,
                    fontSize = 12.sp
                )
            }

            transactions.forEach { transaction ->
                val transactionType = transaction.optString("transaction_type", "")
                val orderId = transaction.optString("order_id", "")
                val orderNumber = transaction.optString("order_public_number", "")
                val change = transaction.optLong("balance_change_kopecks")
                val balanceAfter = transaction.optLong("balance_after_kopecks")
                val paymentMethod = transaction.optString("payment_method", "")
                val date = formatWalletDate(transaction.optString("created_at", ""))

                Column(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Text(
                        text = walletTransactionLabel(transactionType),
                        color = foregroundColor,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold
                    )

                    Text(
                        text = buildString {
                            append(date)
                            if (paymentMethod.isNotBlank()) {
                                append(" · ")
                                append(paymentMethodLabel(paymentMethod))
                            }
                        },
                        color = secondaryText,
                        fontSize = 10.sp
                    )

                    if (orderNumber.isNotBlank() && orderId.isNotBlank()) {
                        Text(
                            text = "Заказ №$orderNumber",
                            modifier = Modifier.clickable {
                                if (!orderLoading) {
                                    orderLoading = true
                                    orderError = ""
                                    selectedOrder = null
                                    coroutineScope.launch {
                                        try {
                                            selectedOrder = withContext(Dispatchers.IO) {
                                                DriverApiClient.getOrder(orderId)
                                            }
                                        } catch (exception: Exception) {
                                            orderError = exception.message
                                                ?: "Не удалось загрузить заказ"
                                        } finally {
                                            orderLoading = false
                                        }
                                    }
                                }
                            },
                            color = FinanceTeal,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold
                        )
                    }

                    FinanceMetric(
                        title = if (change >= 0) "Зачислено" else "Списано",
                        value = formatFinanceMoney(kotlin.math.abs(change)),
                        valueColor = if (change >= 0) moneyGreen(dark) else if (dark) VexaDesign.warmOrange else VexaDesign.lightOrange,
                        foregroundColor = foregroundColor,
                        secondaryText = secondaryText,
                        large = true
                    )

                    FinanceMetric(
                        title = "Баланс после операции",
                        value = formatFinanceMoney(balanceAfter),
                        foregroundColor = foregroundColor,
                        secondaryText = secondaryText
                    )
                }

                HorizontalDivider(
                    color = secondaryText.copy(alpha = 0.15f)
                )
            }

            Text(
                text = "Показаны последние 50 операций. Полная история доступна через API.",
                color = secondaryText,
                fontSize = 10.sp
            )

            if (orderLoading || orderError.isNotBlank() || selectedOrder != null) {
                AlertDialog(
                    onDismissRequest = {
                        if (!orderLoading) {
                            selectedOrder = null
                            orderError = ""
                        }
                    },
                    title = {
                        Text("Карточка поездки", fontWeight = FontWeight.Bold)
                    },
                    text = {
                        when {
                            orderLoading -> CircularProgressIndicator(color = FinanceTeal)
                            orderError.isNotBlank() -> Text(
                                text = orderError,
                                color = MaterialTheme.colorScheme.error
                            )
                            selectedOrder != null -> {
                                val order = selectedOrder!!
                                val pickup = order.optJSONObject("pickup")
                                    ?.optString("address").orEmpty()
                                val destination = order.optJSONObject("destination")
                                    ?.optString("address").orEmpty()
                                val vehicle = order.optJSONObject("vehicle")
                                val vehicleText = if (vehicle != null) {
                                    listOf(
                                        vehicle.optString("make"),
                                        vehicle.optString("model"),
                                        vehicle.optString("color")
                                    ).filter { it.isNotBlank() }.joinToString(" ")
                                } else ""

                                Column(
                                    verticalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Text(
                                        text = "Заказ №${order.optString("public_number", "—")}",
                                        color = foregroundColor,
                                        fontWeight = FontWeight.Bold,
                                        fontSize = 14.sp
                                    )
                                    Text(
                                        text = "Статус: ${order.optString("status", "—")}",
                                        color = foregroundColor,
                                        fontSize = 12.sp
                                    )
                                    if (pickup.isNotBlank()) {
                                        Text("Откуда: $pickup", color = foregroundColor, fontSize = 12.sp)
                                    }
                                    if (destination.isNotBlank()) {
                                        Text("Куда: $destination", color = foregroundColor, fontSize = 12.sp)
                                    }
                                    Text(
                                        text = "Стоимость: ${formatFinanceMoney(order.optLong("price_kopecks"))}",
                                        color = foregroundColor,
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.SemiBold
                                    )
                                    if (vehicleText.isNotBlank()) {
                                        Text("Автомобиль: $vehicleText", color = foregroundColor, fontSize = 12.sp)
                                    }
                                    vehicle?.optString("license_plate")
                                        ?.takeIf { it.isNotBlank() }
                                        ?.let { plate ->
                                            Text(
                                                text = "Госномер: $plate",
                                                color = foregroundColor,
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.Bold
                                            )
                                        }
                                }
                            }
                        }
                    },
                    confirmButton = {
                        TextButton(
                            onClick = {
                                selectedOrder = null
                                orderError = ""
                            },
                            enabled = !orderLoading
                        ) {
                            Text("Закрыть")
                        }
                    }
                )
            }
        }
    }
}

@Composable
private fun FinanceMetric(
    title: String,
    value: String,
    foregroundColor: Color,
    secondaryText: Color,
    valueColor: Color = foregroundColor,
    large: Boolean = false
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = title,
            modifier = Modifier.weight(1f),
            color = secondaryText,
            fontSize = if (large) 12.sp else 11.sp
        )

        Text(
            text = value,
            color = valueColor,
            fontSize = if (large) 20.sp else 12.sp,
            fontWeight = FontWeight.Bold
        )
    }
}

@Composable
private fun FinanceInfo(
    title: String,
    value: String,
    foregroundColor: Color,
    secondaryText: Color
) {
    Column(
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(3.dp)
    ) {
        Text(
            text = title,
            color = secondaryText,
            fontSize = 10.sp
        )

        Text(
            text = value,
            color = foregroundColor,
            fontSize = 14.sp,
            fontWeight = FontWeight.Bold
        )
    }
}
