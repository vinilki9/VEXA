package ru.vexa.client

import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import kotlinx.coroutines.CancellationException
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONObject

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TripFeedbackForm(orderId: String, completed: Boolean, supportState: String = "", refreshKey: Int = 0) {
    var open by rememberSaveable(orderId) { mutableStateOf(false) }
    var state by remember(orderId, supportState) { mutableStateOf(supportState) }
    TextButton(onClick = { open = true }) {
        Text(when (state) {
            "new_reply" -> "Новый ответ поддержки"
            "answered" -> "Посмотреть ответ поддержки"
            "waiting" -> "Обращение отправлено"
            else -> if (completed) "Оценка и поддержка" else "Связаться с поддержкой"
        })
    }
    if (!open) return
    val scope = rememberCoroutineScope()
    var stars by rememberSaveable(orderId) { mutableIntStateOf(0) }
    var message by rememberSaveable(orderId) { mutableStateOf("") }
    var ratingEdited by rememberSaveable(orderId) { mutableStateOf(false) }
    var reply by remember { mutableStateOf("") }
    var status by remember { mutableStateOf("") }
    var messageAt by remember { mutableStateOf("") }
    var replyAt by remember { mutableStateOf("") }
    var current by remember { mutableStateOf("") }
    var turn by remember { mutableIntStateOf(0) }
    var draftTurn by rememberSaveable(orderId) { mutableStateOf<Int?>(null) }
    var history by remember { mutableStateOf(emptyList<SupportExchangeView>()) }
    var ready by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var refreshError by remember { mutableStateOf(false) }
    var conflict by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    var gestureRefreshing by remember { mutableStateOf(false) }
    fun applyResult(result: JSONObject) {
        if (!ready && !ratingEdited) stars = result.optInt("stars", 0)
        status = result.optString("order_status")
        current = if (result.isNull("message")) "" else result.optString("message")
        reply = if (result.isNull("reply")) "" else result.optString("reply")
        state = if (reply.isNotBlank()) { if (result.optBoolean("reply_seen")) "answered" else "new_reply" } else if (current.isNotBlank()) "waiting" else ""
        messageAt = supportTime(result.optString("message_at"))
        replyAt = supportTime(result.optString("reply_at"))
        turn = result.optInt("turn")
        val rows = result.optJSONArray("history")
        history = buildList {
            if (rows != null) for (index in 0 until rows.length()) {
                val pair = rows.getJSONObject(index)
                add(SupportExchangeView(pair.getString("message"), pair.getString("reply"),
                    supportTime(pair.optString("message_at")), supportTime(pair.optString("reply_at"))))
            }
        }
        ready = true
    }
    val foreground = rememberPassengerForeground()
    LaunchedEffect(orderId, attempt, busy, foreground, refreshKey) {
        if (!foreground || busy) { gestureRefreshing = false; return@LaunchedEffect }
        while (true) {
            try {
                val snapshot = ApiClient.tripFeedback(orderId)
                applyResult(snapshot)
                refreshError = false
                if (!snapshot.isNull("reply") && snapshot.optString("reply").isNotBlank() &&
                    !snapshot.optBoolean("reply_seen")) {
                    withFrameNanos { }
                    try {
                        ApiClient.markSupportReplyRead(orderId, snapshot.optInt("turn"))
                        state = "answered"
                    } catch (e: CancellationException) { throw e }
                    catch (_: Exception) { /* A later refresh retries acknowledgement. */ }
                }
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { refreshError = true }
            gestureRefreshing = false
            kotlinx.coroutines.delay(10000L)
        }
    }
    AlertDialog(onDismissRequest = { if (!busy) open = false },
        shape = RoundedCornerShape(24.dp),
        title = { Text(if (completed) "Как прошла поездка?" else "Поддержка VEXA",
            fontWeight = FontWeight.SemiBold) },
        text = {
            PullToRefreshBox(isRefreshing = gestureRefreshing, onRefresh = {
                if (!busy && !gestureRefreshing) { gestureRefreshing = true; attempt++ }
            }) {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                if (ready) {
                    if (status.isNotBlank()) Text(status, style = MaterialTheme.typography.titleMedium)
                    if (completed) {
                        Text("Ваша оценка", style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(4.dp)) {
                            for (value in 1..5) {
                                FilterChip(selected = stars >= value, onClick = { stars = value; ratingEdited = true },
                                    modifier = Modifier.weight(1f).semantics { contentDescription = "Оценка $value из 5" }, enabled = !busy,
                                    label = { Text("★", color = if (stars >= value) MaterialTheme.colorScheme.primary
                                        else MaterialTheme.colorScheme.onSurfaceVariant) })
                            }
                        }
                    }
                    history.forEach { exchange ->
                        SupportBubble("Вы", exchange.message, exchange.messageAt, true)
                        SupportBubble("Поддержка", exchange.reply, exchange.replyAt, false)
                    }
                    if (current.isNotBlank()) {
                        SupportBubble("Вы", current, messageAt, true)
                        if (reply.isBlank()) Text("Ожидает ответа поддержки", style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        else SupportBubble("Поддержка", reply, replyAt, false)
                    }
                    if (current.isBlank() || reply.isNotBlank() || message.isNotBlank()) {
                        OutlinedTextField(message, {
                            if (it.length <= 1500) {
                                if (message.isBlank()) draftTurn = if (reply.isBlank()) turn else turn + 1
                                message = it
                                if (it.isBlank()) draftTurn = null
                            }
                        }, modifier = Modifier.fillMaxWidth(), enabled = !busy,
                            label = { Text("Сообщение в поддержку") }, maxLines = 4)
                    }
                } else if (!refreshError) Text("Загружаем…")
                if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
                if (conflict) TextButton(enabled = !busy && !refreshError, onClick = {
                    conflict = false
                    error = ""
                    draftTurn = if (reply.isBlank()) turn else turn + 1
                }) { Text("Продолжить с последними сообщениями") }
                if (refreshError) TextButton(onClick = { attempt++ }) { Text("Обновить переписку") }
            }
            }
        },
        confirmButton = {
            TextButton(enabled = ready && !busy && !conflict &&
                ((completed && ratingEdited && stars > 0) || message.isNotBlank()), onClick = {
                busy = true
                error = ""
                scope.launch {
                    try {
                        val data = JSONObject()
                        if (completed && ratingEdited && stars > 0) data.put("stars", stars)
                        if (message.isNotBlank()) {
                            data.put("message", message.trim())
                            data.put("turn", draftTurn ?: turn)
                        }
                        val result = ApiClient.tripFeedback(orderId, data)
                        applyResult(result)
                        ratingEdited = false
                        message = ""
                        draftTurn = null
                        if (current.isBlank()) open = false
                    } catch (e: CancellationException) { throw e }
                    catch (e: Exception) {
                        if (e is ApiHttpException && e.statusCode == 409) {
                            conflict = true
                            error = "Переписка изменилась. Проверьте последние сообщения выше."
                            try { applyResult(ApiClient.tripFeedback(orderId)) }
                            catch (cancel: CancellationException) { throw cancel }
                            catch (_: Exception) { refreshError = true }
                        } else error = "Не удалось сохранить. Текст сохранён в этом окне, попробуйте ещё раз."
                    }
                    finally { busy = false }
                }
            }) { Text(if (busy) "Сохраняем…" else if (message.isNotBlank()) "Отправить" else "Сохранить оценку") }
        },
        dismissButton = { TextButton(enabled = !busy, onClick = { open = false }) { Text("Закрыть") } })
}


private fun supportTime(value: String): String = runCatching {
    java.time.format.DateTimeFormatter.ofPattern("d MMM, HH:mm", java.util.Locale("ru"))
        .format(java.time.Instant.parse(value).atZone(java.time.ZoneId.systemDefault()))
}.getOrDefault("")

private data class SupportExchangeView(val message: String, val reply: String, val messageAt: String, val replyAt: String)

@Composable
private fun SupportBubble(author: String, text: String, time: String, own: Boolean) {
    Surface(shape = androidx.compose.foundation.shape.RoundedCornerShape(16.dp),
        color = if (own) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
        modifier = Modifier.fillMaxWidth().padding(start = if (own) 16.dp else 0.dp,
            end = if (own) 0.dp else 16.dp, top = 6.dp, bottom = 6.dp)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(author, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
            Text(text, style = MaterialTheme.typography.bodyMedium)
            if (time.isNotBlank()) Text(time, style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
