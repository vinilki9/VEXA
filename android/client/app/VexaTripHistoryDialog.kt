package ru.vexa.client

import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import org.json.JSONArray
import org.json.JSONObject

private fun statusLabel(status: String): String = when (status) {
    "new" -> "Создан"
    "accepted" -> "Поиск водителя"
    "assigned" -> "Водитель назначен"
    "arrived" -> "Водитель прибыл"
    "in_progress" -> "В пути"
    "completed" -> "Завершён"
    "cancelled" -> "Отменён"
    "no_driver_found" -> "Машина не найдена"
    else -> "Статус уточняется"
}

private fun orderDate(value: String): String = runCatching {
    val instant = java.time.Instant.parse(value)
    java.time.format.DateTimeFormatter.ofPattern("d MMM yyyy", java.util.Locale("ru"))
        .format(instant.atZone(java.time.ZoneId.systemDefault()))
}.getOrElse { value.take(10) }

/** Never fabricate a location when a historical order has no valid coordinates. */
internal fun historicalPoint(order: JSONObject, prefix: String): AddressResult? {
    val name = order.optString("${prefix}_address").trim()
    val lat = order.optDouble("${prefix}_latitude", Double.NaN)
    val lon = order.optDouble("${prefix}_longitude", Double.NaN)
    return if (name.isNotEmpty() && lat.isFinite() && lon.isFinite() &&
        lat in -90.0..90.0 && lon in -180.0..180.0
    ) AddressResult(name, lat, lon) else null
}

/** Server-backed history, scoped by the Backend to the authenticated passenger. */
@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun VexaTripHistoryDialog(
    onDismiss: () -> Unit,
    repeatEnabled: Boolean,
    onRepeatTrip: (AddressResult, AddressResult) -> Unit
) {
    var refreshKey by remember { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    var gestureRefreshing by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var orders by remember { mutableStateOf<List<JSONObject>>(emptyList()) }

    var supportOnly by remember { mutableStateOf(false) }
    var page by remember { mutableIntStateOf(0) }
    var hasMore by remember { mutableStateOf(false) }
    var search by remember { mutableStateOf("") }
    val filteredOrders = remember(orders, search) {
        val query = search.trim()
        orders.filter { row ->
            listOf("pickup_address", "destination_address", "public_number").any {
                row.optString(it).contains(query, ignoreCase = true)
            } || statusLabel(row.optString("status")).contains(query, ignoreCase = true)
        }
    }
    var loadedPage by remember { mutableStateOf<Pair<Boolean, Int>?>(null) }
    val foreground = rememberPassengerForeground()
    LaunchedEffect(refreshKey, supportOnly, page, foreground) {
        if (!foreground) { gestureRefreshing = false; return@LaunchedEffect }
        if (loadedPage != (supportOnly to page)) {
            orders = emptyList()
            hasMore = false
            loadedPage = supportOnly to page
        }
        loading = orders.isEmpty()
        errorMessage = null
        while (true) {
            val requestToken = ApiClient.getAccessToken()
            try {
                if (ApiClient.getAccessToken().isNullOrBlank()) {
                    orders = emptyList()
                    hasMore = false
                    errorMessage = "Войдите в профиль, чтобы посмотреть поездки."
                    loading = false
                    gestureRefreshing = false
                    return@LaunchedEffect
                }
                val list = JSONArray(ApiClient.getPassengerOrders(51, page * 50, supportOnly))
                if (requestToken != ApiClient.getAccessToken()) {
                    orders = emptyList(); hasMore = false; loading = false; gestureRefreshing = false
                    errorMessage = "Сессия изменилась. Откройте историю повторно."
                    return@LaunchedEffect
                }
                hasMore = list.length() > 50
                orders = buildList {
                    for (index in 0 until minOf(list.length(), 50)) {
                        list.optJSONObject(index)?.let { add(it) }
                    }
                }
                errorMessage = null
            } catch (error: kotlinx.coroutines.CancellationException) { throw error }
            catch (error: Exception) {
                if (requestToken != ApiClient.getAccessToken()) {
                    orders = emptyList(); hasMore = false; loading = false; gestureRefreshing = false
                    errorMessage = "Сессия изменилась. Откройте историю повторно."
                    return@LaunchedEffect
                }
                if (error is ApiHttpException && error.statusCode in setOf(401, 403)) {
                    orders = emptyList()
                    hasMore = false
                    loading = false
                    gestureRefreshing = false
                    errorMessage = "Сессия завершилась. Войдите в профиль повторно."
                    return@LaunchedEffect
                }
                errorMessage = "Не удалось обновить поездки. Повторяем запрос…"
            }
            loading = false
            gestureRefreshing = false
            kotlinx.coroutines.delay(20000)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false)
    ) {
        Surface(
            modifier = Modifier.fillMaxWidth(0.95f).fillMaxHeight(0.85f),
            shape = MaterialTheme.shapes.large,
            color = MaterialTheme.colorScheme.surface
        ) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        "Мои поездки",
                        modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.titleLarge
                    )
                    TextButton(onClick = { gestureRefreshing = true; refreshKey++ }, enabled = !loading && !gestureRefreshing) {
                        Text("↻", modifier = Modifier.semantics { contentDescription = "Обновить поездки" })
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(false to "Все поездки", true to "С обращениями").forEach { (filter, title) ->
                        androidx.compose.material3.FilterChip(selected = supportOnly == filter,
                            onClick = { supportOnly = filter; page = 0; search = "" }, label = { Text(title) })
                    }
                }
                if (orders.isNotEmpty()) {
                    androidx.compose.material3.OutlinedTextField(value = search, onValueChange = { search = it },
                        modifier = Modifier.fillMaxWidth(), singleLine = true, label = { Text("Поиск на странице") })
                    if (filteredOrders.isEmpty()) Text("Совпадений нет")
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                if (loading) {
                    CircularProgressIndicator()
                    Text("Загружаем заказы…")
                }
                errorMessage?.let {
                    Text(it, color = MaterialTheme.colorScheme.error)
                    if (orders.isNotEmpty()) Text("Показаны ранее загруженные поездки",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (!loading && errorMessage == null && orders.isEmpty()) {
                    Text(if (supportOnly) "На этой странице нет обращений" else "На этой странице нет поездок")
                }
                PullToRefreshBox(isRefreshing = gestureRefreshing, onRefresh = {
                    if (!loading && !gestureRefreshing) { gestureRefreshing = true; refreshKey++ }
                }, modifier = Modifier.weight(1f).fillMaxWidth()) {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().fillMaxHeight(),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(filteredOrders, key = { it.optString("id") }) { order ->
                        val pickup = historicalPoint(order, "pickup")
                        val destination = historicalPoint(order, "destination")
                        val number = order.optString("public_number").ifBlank { "—" }
                        val price = order.passengerFare()
                        val date = orderDate(order.optString("created_at"))
                        Card(modifier = Modifier.fillMaxWidth(),
                            shape = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
                            colors = androidx.compose.material3.CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
                            Column(
                                modifier = Modifier.padding(14.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                Row(Modifier.fillMaxWidth()) {
                                    Text(statusLabel(order.optString("status")),
                                        style = MaterialTheme.typography.titleSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.weight(1f))
                                    if (date.isNotBlank()) Text(date, style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                Text(order.optString("pickup_address"), style = MaterialTheme.typography.bodyMedium,
                                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text("→ ${order.optString("destination_address")}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Row(Modifier.fillMaxWidth()) {
                                    Text("№ $number", style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.weight(1f))
                                    price?.let { Text("$it ₽", style = MaterialTheme.typography.titleMedium) }
                                }
                                val extras = passengerOrderExtras(order)
                                if (extras.isNotEmpty()) Text(extras.joinToString(" · "),
                                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                                var fareExpanded by rememberSaveable(order.optString("id")) { mutableStateOf(false) }
                                if (price != null) TextButton(onClick = { fareExpanded = !fareExpanded }) {
                                    Text(if (fareExpanded) "Скрыть расчёт" else "Состав стоимости")
                                }
                                if (fareExpanded) FareComponents(order)
                                TripFeedbackForm(order.getString("id"), order.optString("status") == "completed", order.optString("support_state"), refreshKey)
                                OutlinedButton(
                                    onClick = { if (pickup != null && destination != null) onRepeatTrip(pickup, destination) },
                                    enabled = repeatEnabled && pickup != null && destination != null
                                ) { Text(when {
                                    !repeatEnabled -> "После завершения поездки"
                                    pickup == null || destination == null -> "Адреса недоступны"
                                    else -> "Повторить маршрут"
                                }) }
                            }
                        }
                    }
                }
                }
                if (page > 0 || hasMore) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(enabled = page > 0 && !loading, onClick = { page--; search = "" }) { Text("Назад") }
                    Text("Стр. ${page + 1}")
                    TextButton(enabled = hasMore && !loading, onClick = { page++; search = "" }) { Text("Далее") }
                }
                Text("Повтор маршрута только заполнит адреса. Стоимость будет рассчитана заново.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall)
                Button(onClick = onDismiss, modifier = Modifier.fillMaxWidth()) {
                    Text("К карте")
                }
            }
        }
    }
}
