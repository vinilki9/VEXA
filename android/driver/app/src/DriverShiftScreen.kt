package ru.vexa.driver

import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import android.os.SystemClock
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.NumberFormat
import java.util.Locale
import java.time.Instant

private fun shiftMoney(value: Long?): String = value?.let {
    NumberFormat.getNumberInstance(Locale("ru", "RU")).apply {
        minimumFractionDigits = 2; maximumFractionDigits = 2
    }.format(it / 100.0) + " ₽"
} ?: "—"

private data class ShiftFinance(val total: JSONObject, val shiftEarnings: Long?, val shiftTrips: Int?)

/** The existing finance API records completed trips, not necessarily settled bank payments. */
private fun loadShiftFinance(start: Long?): ShiftFinance {
    val total = DriverApiClient.getFinanceSummary()
    if (start == null) return ShiftFinance(total, null, null)
    var earnings = 0L
    var trips = 0
    val ids = mutableSetOf<String>()
    for (page in 0 until 20) {
        val rows = DriverApiClient.getFinanceTransactions(100, page * 100).optJSONArray("items")
            ?: return ShiftFinance(total, null, null)
        for (i in 0 until rows.length()) {
            val row = rows.getJSONObject(i)
            val time = runCatching { Instant.parse(row.getString("created_at")).toEpochMilli() }.getOrNull()
                ?: return ShiftFinance(total, null, null)
            if (time < start) return ShiftFinance(total, earnings, trips)
            if (row.optString("transaction_type") == "completed_trip") {
                val id = row.optString("id")
                if (id.isBlank() || !ids.add(id)) return ShiftFinance(total, null, null)
                earnings = Math.addExact(earnings, row.getLong("driver_earning_kopecks"))
                trips++
            }
        }
        if (rows.length() < 100) return ShiftFinance(total, earnings, trips)
    }
    return ShiftFinance(total, null, null) // do not show a partial sum as complete
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DriverShiftScreen(
    preview: Boolean, online: Boolean, onBreak: Boolean, loading: Boolean, canBreak: Boolean,
    clock: DriverShiftClock, city: String, rating: String, activeCount: Int, offerSeconds: Int,
    balance: Long?, statusMessage: String, onToggle: () -> Unit, onBreakToggle: () -> Unit,
    onOrders: () -> Unit, onNavigate: () -> Unit
) {
    var tab by rememberSaveable { mutableStateOf(0) }
    var now by remember { mutableStateOf(SystemClock.elapsedRealtime()) }
    var refresh by remember { mutableStateOf(0) }
    var finance by remember { mutableStateOf<ShiftFinance?>(null) }
    var busy by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf("") }
    LaunchedEffect(clock.runningSince) {
        now = SystemClock.elapsedRealtime()
        while (clock.runningSince != null) { delay(1000L); now = SystemClock.elapsedRealtime() }
    }
    LaunchedEffect(preview, clock.startWallMillis, clock.active, tab, refresh, activeCount) {
        finance = null
        failure = ""
        if (preview || tab == 2) { busy = false; return@LaunchedEffect }
        busy = true
        try {
            finance = withContext(Dispatchers.IO) { loadShiftFinance(clock.startWallMillis) }
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { failure = "Не удалось получить финансовые данные. Попробуйте обновить." }
        finally { busy = false }
    }
    PullToRefreshBox(isRefreshing = busy, onRefresh = { if (!preview && tab != 2 && !busy) refresh++ }, modifier = Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Моя смена", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        TabRow(selectedTabIndex = tab) {
            listOf("Смена", "Статистика", "Спрос").forEachIndexed { index, label ->
                Tab(selected = tab == index, onClick = { tab = index }, text = { Text(label, maxLines = 1, fontSize = 12.sp) },
                    selectedContentColor = if (index == 2) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary)
            }
        }
        if (preview) Text("Тестовый режим · без реальных заказов и финансов", color = MaterialTheme.colorScheme.secondary, fontSize = 11.sp)
        if (offerSeconds > 0) Button(onClick = onOrders, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.secondary, contentColor = MaterialTheme.colorScheme.onSecondary)) { Text("НОВЫЙ ЗАКАЗ · $offerSeconds сек.") }
        if (activeCount > 0) OutlinedButton(onClick = onOrders, modifier = Modifier.fillMaxWidth()) { Text("Активные заказы · $activeCount") }
        when (tab) {
            0 -> {
                Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(if (onBreak) "● ПЕРЕРЫВ" else if (online) "● НА ЛИНИИ" else "● НЕ НА ЛИНИИ", color = if (online) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.Bold)
                            Spacer(Modifier.weight(1f))
                            val sec = clock.elapsed(now) / 1000L
                            Text(String.format(Locale.ROOT, "%02d:%02d:%02d", sec / 3600, sec / 60 % 60, sec % 60), fontWeight = FontWeight.Bold)
                        }
                        Text("Время на линии с запуска приложения", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        HorizontalDivider()
                        Text("Начислено за наблюдаемую смену", fontSize = 13.sp)
                        Text(shiftMoney(finance?.shiftEarnings), fontSize = 30.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.tertiary)
                        Text("Не равно доступному к выводу балансу", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    DriverMetric("Баланс", shiftMoney(if (preview) null else balance), Modifier.weight(1f), MaterialTheme.colorScheme.tertiary)
                    DriverMetric("Поездки за смену", finance?.shiftTrips?.toString() ?: "—", Modifier.weight(1f), MaterialTheme.colorScheme.secondary)
                }
                Button(onClick = onToggle, enabled = !loading && (!online || canBreak) && !onBreak, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp), colors = ButtonDefaults.buttonColors(containerColor = if (online) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary, contentColor = if (online) MaterialTheme.colorScheme.onError else MaterialTheme.colorScheme.onPrimary)) {
                    Text(if (online) "ЗАВЕРШИТЬ СМЕНУ" else "ВЫЙТИ НА ЛИНИЮ", fontWeight = FontWeight.Bold)
                }
                if ((online || onBreak) && !preview) OutlinedButton(onClick = onBreakToggle, enabled = !loading && (onBreak || canBreak), modifier = Modifier.fillMaxWidth()) { Text(if (onBreak) "Вернуться на линию" else "Перерыв") }
                if (online && !canBreak) Text("Сначала завершите активную поездку или ответьте на предложение.", fontSize = 12.sp, color = MaterialTheme.colorScheme.secondary)
                OutlinedButton(onClick = onNavigate, modifier = Modifier.fillMaxWidth()) { Text("Открыть навигатор") }
            }
            1 -> {
                Text("Статистика за весь период · $city", fontWeight = FontWeight.SemiBold)
                val data = finance?.total
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    DriverMetric("Начислено", shiftMoney(data?.takeIf { it.has("earnings_total_kopecks") }?.optLong("earnings_total_kopecks")), Modifier.weight(1f), MaterialTheme.colorScheme.tertiary)
                    DriverMetric("Поездки", data?.optString("completed_trips", "—") ?: "—", Modifier.weight(1f), MaterialTheme.colorScheme.secondary)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    DriverMetric("Комиссия", shiftMoney(data?.takeIf { it.has("commission_total_kopecks") }?.optLong("commission_total_kopecks")), Modifier.weight(1f), MaterialTheme.colorScheme.secondary)
                    DriverMetric("Рейтинг", data?.optString("current_rating", "—") ?: rating.ifBlank { "—" }, Modifier.weight(1f))
                }
                Text("Пробег и статистика по дням пока не подключены.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp)
            }
            2 -> {
                Surface(shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Спрос · $city", fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.secondary)
                        Text("Данные о спросе пока недоступны")
                        Text("Карта районов с повышенным спросом появится после подключения серверной аналитики заказов. Без данных не показываем фиктивные зоны.", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                    }
                }
            }
        }
        if (tab != 2 && !preview) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (failure.isNotBlank()) Text(failure, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
            if (failure.isNotBlank()) OutlinedButton(onClick = { refresh++ }, enabled = !busy, modifier = Modifier.fillMaxWidth()) { Text("Повторить запрос") }
        }
        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (statusMessage.isNotBlank()) Text(statusMessage, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    }
}

@Composable
internal fun DriverSupportDialog(onDismiss: () -> Unit) {
    var message by rememberSaveable { mutableStateOf("") }
    var copied by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    AlertDialog(onDismissRequest = onDismiss, title = { Text("Служба поддержки") }, text = {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Канал отправки пока не подключён. Можно подготовить обращение и скопировать его для передачи диспетчеру.")
            OutlinedTextField(value = message, onValueChange = { message = it.take(2000); copied = false }, label = { Text("Ваш вопрос") }, modifier = Modifier.fillMaxWidth(), minLines = 3, maxLines = 5)
            if (copied) Text("Обращение скопировано. Оно не отправлено.", color = MaterialTheme.colorScheme.tertiary, fontSize = 12.sp)
        }
    }, confirmButton = { TextButton(enabled = message.isNotBlank(), onClick = { clipboard.setText(AnnotatedString(message.trim())); copied = true }) { Text("Скопировать") } }, dismissButton = { TextButton(onClick = onDismiss) { Text("Закрыть") } })
}
