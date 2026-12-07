
package ru.vexa.client

import android.Manifest
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.layout.Row
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject


@Composable
fun PassengerOrderStatusPanel(
    orderIdentifier: String,
    modifier: Modifier = Modifier,
    onDriverPoint: (MapPoint?) -> Unit = {},
    onPickupEta: (Int?) -> Unit = {},
    onTerminal: () -> Unit = {},
    onNewTrip: () -> Unit = {},
    onSearchingChange: (Boolean) -> Unit = {},
    onVerified: () -> Unit = {},
    onUnavailable: () -> Unit = {}
) {
    var order by remember(orderIdentifier) {
        mutableStateOf<JSONObject?>(null)
    }

    var loading by remember(orderIdentifier) {
        mutableStateOf(true)
    }

    var connectionError by remember(orderIdentifier) {
        mutableStateOf(false)
    }
    var authenticationError by remember(orderIdentifier) {
        mutableStateOf(false)
    }
    var unavailable by remember(orderIdentifier) { mutableStateOf(false) }
    var detailsExpanded by remember(orderIdentifier) { mutableStateOf(false) }
    var confirmCancellation by remember(orderIdentifier) { mutableStateOf(false) }
    var cancelling by remember(orderIdentifier) { mutableStateOf(false) }
    var cancellationError by remember(orderIdentifier) { mutableStateOf<String?>(null) }
    var orderRevision by remember(orderIdentifier) { mutableStateOf(0) }
    val coroutineScope = rememberCoroutineScope()

    var refresh by remember(orderIdentifier) { mutableStateOf(0) }
    val foreground = rememberPassengerForeground()
    val verifiedCallback = androidx.compose.runtime.rememberUpdatedState(onVerified)
    val unavailableCallback = androidx.compose.runtime.rememberUpdatedState(onUnavailable)
    LaunchedEffect(orderIdentifier, foreground, refresh) {
        if (!foreground) {
            connectionError = true
            confirmCancellation = false
            return@LaunchedEffect
        }
        while (true) {
            val requestRevision = orderRevision
            try {
                val response = ApiClient.getPassengerOrder(orderIdentifier)
                if (requestRevision != orderRevision || cancelling) {
                    delay(5000)
                    continue
                }
                val current = JSONObject(response)
                unavailable = false
                if (current.optString("status") !in setOf("new", "accepted")) {
                    confirmCancellation = false
                    cancellationError = null
                }
                order = current
                connectionError = false
                authenticationError = false
                loading = false
                if (PassengerRouteRules93.active(current.optString("status")) || PassengerRouteRules93.terminal(current.optString("status"))) verifiedCallback.value()

                if (current.optString("status") in setOf("completed", "cancelled", "no_driver_found")) {
                    break
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: ApiHttpException) {
                if (requestRevision != orderRevision || cancelling) {
                    delay(5000)
                    continue
                }
                connectionError = true
                confirmCancellation = false
                loading = false
                if (error.statusCode == 404) {
                    order = null
                    confirmCancellation = false
                    unavailable = true
                    unavailableCallback.value()
                    break
                }
                if (error.statusCode == 401 || error.statusCode == 403) {
                    order = null
                    authenticationError = true
                    confirmCancellation = false
                    if (error.statusCode == 403) unavailableCallback.value()
                    break // Повторный запрос без новой авторизации бесполезен.
                }
            } catch (_: Exception) {
                if (requestRevision != orderRevision || cancelling) {
                    delay(5000)
                    continue
                }
                connectionError = true
                confirmCancellation = false
                loading = false
            }

            delay(5000)
        }
    }

    if (confirmCancellation && (!connectionError || cancelling)) {
        AlertDialog(
            onDismissRequest = { if (!cancelling) confirmCancellation = false },
            title = { Text("Отменить заказ?") },
            text = { Text("Заказ ещё не назначен водителю. Отмену нельзя будет отменить.") },
            confirmButton = {
                TextButton(
                    enabled = !cancelling,
                    onClick = {
                        cancelling = true
                        orderRevision++
                        cancellationError = null
                        coroutineScope.launch {
                            try {
                                val orderId = order?.optString("id")
                                    ?.takeIf { runCatching { java.util.UUID.fromString(it) }.isSuccess }
                                    ?: throw IllegalStateException("Не удалось определить заказ. Обновите данные.")
                                val response = ApiClient.cancelPassengerOrder(orderId)
                                order = JSONObject(response)
                                connectionError = false
                                confirmCancellation = false
                            } catch (error: CancellationException) {
                                throw error
                            } catch (error: ApiHttpException) {
                                cancellationError = when (error.statusCode) {
                                    409 -> "Статус заказа изменился. Проверьте текущее состояние поездки."
                                    401, 403 -> "Войдите в профиль заново, чтобы отменить заказ."
                                    else -> "Не удалось отменить заказ. Проверьте соединение."
                                }
                                if (error.statusCode == 401 || error.statusCode == 403) {
                                    order = null
                                    authenticationError = true
                                }
                                connectionError = true
                                confirmCancellation = false
                            } catch (error: Exception) {
                                connectionError = true
                                cancellationError = if (error is IllegalStateException) error.message
                                    else "Не удалось отменить заказ. Повторите попытку."
                                confirmCancellation = false
                            } finally {
                                orderRevision++
                                cancelling = false
                                refresh++
                            }
                        }
                    }
                ) { Text(if (cancelling) "Отменяем..." else "Отменить заказ") }
            },
            dismissButton = {
                TextButton(onClick = { confirmCancellation = false }, enabled = !cancelling) {
                    Text("Назад")
                }
            }
        )
    }

    val currentOrder = order
    val status = currentOrder?.optString("status").orEmpty()
    val context = LocalContext.current
    val activeDriverId = currentOrder?.optString("driver_user_id")?.takeIf {
        !it.isNullOrBlank() && runCatching { java.util.UUID.fromString(it) }.isSuccess
    }
    val activeOrderId = currentOrder?.optString("id")?.takeIf {
        !it.isNullOrBlank() && runCatching { java.util.UUID.fromString(it) }.isSuccess
    }
    val canShareLocation = status in setOf("assigned", "arrived", "in_progress") &&
        activeDriverId != null && activeOrderId != null
    val canStartSharing = canShareLocation && !connectionError && !authenticationError && !unavailable && !loading
    val shareTarget = if (canStartSharing && activeOrderId != null && activeDriverId != null)
        activeOrderId to activeDriverId else null
    val latestShareTarget = androidx.compose.runtime.rememberUpdatedState(shareTarget)
    var pendingShareConsent by remember(orderIdentifier) { mutableStateOf<Pair<String, String>?>(null) }
    var locationSharingEnabled by remember(orderIdentifier) { mutableStateOf(false) }
    var locationShareError by remember(orderIdentifier) { mutableStateOf<String?>(null) }
    val locationPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { permissions ->
        val consent = pendingShareConsent
        pendingShareConsent = null
        if (permissions.values.any { it }) {
            // Permission may arrive after reassignment. Never apply old consent to a new driver.
            if (consent != null && consent == latestShareTarget.value) {
                runCatching { PassengerLocationSharingService.start(context, consent.first, consent.second) }
                    .onSuccess { locationSharingEnabled = true; locationShareError = null }
                    .onFailure { locationShareError = "Не удалось включить передачу местоположения" }
            } else locationShareError = "Заказ или водитель изменились. Включите передачу повторно."
        } else {
            locationShareError = "Разрешите доступ к геопозиции, чтобы водитель мог вас найти"
        }
    }
    LaunchedEffect(activeOrderId, activeDriverId, canShareLocation) {
        val id = activeOrderId
        val previouslySharedOrder = PassengerLocationSharingService.activeOrderId(context)
        val previouslySharedDriver = PassengerLocationSharingService.activeDriverId(context)
        if (previouslySharedOrder != null && (previouslySharedOrder != id || previouslySharedDriver != activeDriverId)) {
            PassengerLocationSharingService.stop(context)
        }
        locationSharingEnabled = id != null && activeDriverId != null &&
            PassengerLocationSharingService.isSharing(context, id, activeDriverId)
        if (!canShareLocation && previouslySharedOrder == id && previouslySharedOrder != null) {
            PassengerLocationSharingService.stop(context)
            locationSharingEnabled = false
        }
    }
    LaunchedEffect(activeOrderId, activeDriverId, canShareLocation) {
        if (!canShareLocation) {
            locationSharingEnabled = false
            return@LaunchedEffect
        }
        while (true) {
            val id = activeOrderId
            val driverId = activeDriverId
            val enabled = canShareLocation && id != null && driverId != null &&
                PassengerLocationSharingService.isSharing(context, id, driverId)
            if (locationSharingEnabled != enabled) locationSharingEnabled = enabled
            delay(2000L)
        }
    }
    LaunchedEffect(orderIdentifier, status) {
        if (status in setOf("completed", "cancelled", "no_driver_found")) {
            PassengerLocationSharingService.stop(context)
            locationSharingEnabled = false
        }
    }

    val searchCallback = androidx.compose.runtime.rememberUpdatedState(onSearchingChange)
    LaunchedEffect(status, authenticationError, unavailable, connectionError) {
        searchCallback.value(status in setOf("new", "accepted") && !authenticationError && !unavailable && !connectionError)
    }
    androidx.compose.runtime.DisposableEffect(orderIdentifier) {
        onDispose { searchCallback.value(false) }
    }
    LaunchedEffect(status) {
        if (status == "completed" || status == "cancelled" || status == "no_driver_found") onTerminal()
    }

    val statusLabel = when (status) {
        "new" -> "Заказ отправлен"
        "accepted" -> if (currentOrder?.optString("search_phase") == "awaiting_driver")
            "Ожидаем ответа водителя" else "Ищем свободную машину"
        "assigned" -> "Водитель назначен"
        "arrived" -> "Водитель на месте"
        "in_progress" -> "Поездка выполняется"
        "completed" -> "Поездка завершена"
        "cancelled" -> "Заказ отменён"
        "no_driver_found" -> "Свободных машин не найдено"
        else -> if (unavailable) "Заказ недоступен" else if (authenticationError) "Требуется вход" else if (loading) "Загрузка поездки" else "Статус уточняется"
    }

    Card(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        colors = CardDefaults.cardColors(
            containerColor = if (status in setOf("new", "accepted"))
                MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant
        )
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            PassengerTripProgress(status)
            Text(
                text = statusLabel,
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                color = when (status) {
                    "cancelled", "no_driver_found" -> MaterialTheme.colorScheme.error
                    "completed" -> MaterialTheme.colorScheme.primary
                    else -> MaterialTheme.colorScheme.primary
                },
                style = MaterialTheme.typography.titleLarge,
                fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold
            )

            if (!PassengerRouteRules93.terminal(status)) {
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    PassengerLocationShareButton94(
                        enabled = locationSharingEnabled || canStartSharing,
                        sharing = locationSharingEnabled,
                        onClick = {
                            if (locationSharingEnabled) {
                                PassengerLocationSharingService.stop(context)
                                locationSharingEnabled = false
                                locationShareError = null
                            } else {
                                val consent = latestShareTarget.value ?: return@PassengerLocationShareButton94
                                val fine = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                                val coarse = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
                                if (fine || coarse) {
                                    runCatching { PassengerLocationSharingService.start(context, consent.first, consent.second) }
                                        .onSuccess { locationSharingEnabled = true; locationShareError = null }
                                        .onFailure { locationShareError = "Не удалось включить передачу местоположения" }
                                } else {
                                    pendingShareConsent = consent
                                    locationPermissionLauncher.launch(arrayOf(
                                        Manifest.permission.ACCESS_FINE_LOCATION,
                                        Manifest.permission.ACCESS_COARSE_LOCATION
                                    ))
                                }
                            }
                        }
                    )
                    Text(
                        when {
                            locationSharingEnabled -> "Водитель и диспетчер видят вашу точку. Нажмите, чтобы отключить."
                            connectionError || authenticationError || unavailable || loading -> "Ожидаем подтверждения заказа."
                            !canShareLocation -> "Доступно после назначения водителя"
                            else -> "Передача выключена. Включите, если водителю нужно точнее найти вас."
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    locationShareError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                }
            }

            val statusHint = when (status) {
                "new" -> "Заказ отправлен. Подбор машины начнётся автоматически."
                "accepted" -> if (currentOrder?.optString("search_phase") == "awaiting_driver")
                    "Предложение отправлено. Водитель подтверждает поездку."
                    else "Проверяем свободные машины для вашего маршрута."
                "assigned" -> "Машина направляется к месту подачи."
                "arrived" -> "Проверьте номер автомобиля перед посадкой."
                "in_progress" -> "Маршрут и сведения о поездке доступны ниже."
                "no_driver_found" -> "Поиск завершён. Можно повторить заказ."
                else -> null
            }
            if (statusHint != null && !connectionError && status !in setOf("assigned", "in_progress")) Text(statusHint,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)

            currentOrder?.let { item ->
                if (!authenticationError && status in setOf("assigned", "arrived", "in_progress") &&
                    !item.isNull("driver_user_id") && item.optString("driver_user_id").isNotBlank()) {
                    key(item.optString("id"), item.optString("driver_user_id"), status) {
                        PassengerDriverCard(item.optString("id"), item.optString("driver_user_id"),
                            historicalPoint(item, "pickup").takeIf { status == "assigned" }, onDriverPoint,
                            onPickupEta = onPickupEta, tripStatus = status)
                    }
                }
                if (status == "completed") PassengerTripReceipt(item)
                if (!item.isNull("id")) TripFeedbackForm(item.getString("id"), status == "completed")
                Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    TextButton(onClick = { detailsExpanded = !detailsExpanded },
                        modifier = Modifier.weight(1f)) {
                        Text(if (detailsExpanded) "Свернуть маршрут ↑" else "Маршрут и детали ↓")
                    }
                    if (!detailsExpanded && status != "completed") item.passengerFare()?.let { amount ->
                        Text("$amount ₽", style = MaterialTheme.typography.titleMedium,
                            color = MaterialTheme.colorScheme.primary)
                    }
                }
                if (detailsExpanded) TripDetails(
                    number = item.optString("public_number").takeUnless { it.isBlank() || it == "null" } ?: orderIdentifier,
                    pickup = item.optString("pickup_address"),
                    destination = item.optString("destination_address"),
                    fare = item.passengerFare().takeUnless { status == "completed" },
                    paymentMethod = item.optString("payment_method"),
                    pickupComment = if (item.isNull("comment")) null else item.optString("comment"),
                    extras = passengerOrderExtras(item),
                    cargoDescription = if (item.isNull("cargo_description")) null else item.optString("cargo_description")
                )

            }

            if (status == "new" || status == "accepted") {
                OutlinedButton(
                    onClick = { confirmCancellation = true },
                    enabled = !cancelling && !authenticationError && !connectionError,
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Отменить заказ") }
            }
            cancellationError?.let { error ->
                Text(text = error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }

            if (status == "completed" || status == "cancelled" || status == "no_driver_found") {
                OutlinedButton(onClick = onNewTrip, modifier = Modifier.fillMaxWidth()) {
                    Text("Новая поездка")
                }
            }

            if (loading) {
                Text(
                    text = "Получаем состояние заказа...",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall
                )
            } else if (unavailable) {
                OutlinedButton(onClick = onNewTrip) { Text("Вернуться к карте") }
            } else if (authenticationError) {
                Text(
                    text = "Сеанс истёк или доступ к заказу запрещён. Войдите в профиль заново.",
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall
                )
            } else if (connectionError) {
                Text(
                    text = if (currentOrder == null) "Нет связи. Повторяем запрос…" else "Нет связи. Показан последний полученный статус.",
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall
                )
                TextButton(onClick = { refresh++ }) { Text("Обновить статус") }
            }
        }
    }
}
