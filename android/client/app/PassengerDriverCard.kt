package ru.vexa.client

import android.graphics.BitmapFactory
import android.util.Base64
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import org.json.JSONObject

@Composable
internal fun PassengerDriverCard(orderId: String, driverId: String, pickup: AddressResult?,
    onDriverPoint: (MapPoint?) -> Unit, onPickupEta: (Int?) -> Unit, tripStatus: String = "assigned") {
    var card by remember(orderId, driverId) { mutableStateOf<JSONObject?>(null) }
    var failed by remember(orderId, driverId) { mutableStateOf(false) }
    var retry by remember(orderId, driverId) { mutableStateOf(0) }
    var requestStarted by remember(orderId, driverId) { mutableStateOf(0L) }
    val foreground = rememberPassengerForeground()
    LaunchedEffect(orderId, driverId, tripStatus, foreground, retry) {
        if (!foreground) { card = null; return@LaunchedEffect }
        while (true) {
            try {
                val started = android.os.SystemClock.elapsedRealtime()
                val result = JSONObject(ApiClient.getOrderDriverCard(orderId))
                requestStarted = started
                card = result.takeIf { it.optString("driver_id") == driverId }
                failed = card == null
            } catch (e: CancellationException) { throw e }
            catch (e: ApiHttpException) {
                if (e.statusCode in setOf(401, 403, 404)) card = null
                failed = true
            }
            catch (_: Exception) { failed = true }
            delay(15_000)
        }
    }
    val current = card
    val fix = remember(current) {
        current?.optJSONObject("location")?.let { loc ->
            val lat = loc.optDouble("latitude", Double.NaN)
            val lon = loc.optDouble("longitude", Double.NaN)
            val recorded = runCatching { java.time.Instant.parse(loc.getString("recorded_at")).toEpochMilli() }.getOrNull()
            val remaining = if (!loc.isNull("valid_for_ms")) {
                loc.optLong("valid_for_ms", 0L).coerceIn(0L, 90_000L)
            } else {
                val age = recorded?.let { System.currentTimeMillis() - it }
                if (age != null && age in 0L until 90_000L) 90_000L - age else 0L
            }
            if (lat in -90.0..90.0 && lon in -180.0..180.0 && remaining > 0L)
                MapPoint(lat, lon) to (requestStarted + remaining) else null
        }
    }
    var point by remember(orderId, driverId) { mutableStateOf<MapPoint?>(null) }
    val publish by rememberUpdatedState(onDriverPoint)
    DisposableEffect(orderId, driverId) { onDispose { publish(null) } }
    LaunchedEffect(orderId, driverId, fix, foreground) {
        val remaining = (fix?.second ?: 0L) - android.os.SystemClock.elapsedRealtime()
        point = if (foreground && remaining > 0L) fix?.first else null
        publish(point)
        if (point != null) {
            delay(remaining)
            point = null
            publish(null)
        }
    }
    val context = androidx.compose.ui.platform.LocalContext.current
    var eta by remember(point, pickup) { mutableStateOf<Int?>(null) }
    val publishEta by rememberUpdatedState(onPickupEta)
    DisposableEffect(orderId, driverId, tripStatus) { onDispose { publishEta(null) } }
    LaunchedEffect(point, pickup, tripStatus, failed) {
        publishEta(null)
        if (tripStatus != "assigned" || failed || point == null || pickup == null) {
            return@LaunchedEffect
        }
        val car = point ?: return@LaunchedEffect
        val target = pickup ?: return@LaunchedEffect
        try {
            val route = VexaRouting.route(context, AddressResult("Машина", car.latitude, car.longitude), target)
            if (route.seconds.isFinite() && route.seconds >= 0) {
                eta = kotlin.math.ceil(route.seconds / 60).toInt().coerceAtLeast(1)
                publishEta(eta)
            } else publishEta(null)
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) { eta = null; publishEta(null) }
    }
    val encoded = current?.optString("photo_base64", "").orEmpty()
    val bitmap = remember(encoded) {
        if (encoded.isBlank() || encoded == "null" || encoded.length > 174764) null
        else runCatching {
            val bytes = Base64.decode(encoded, Base64.DEFAULT)
            val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
            if (options.outWidth !in 1..512 || options.outHeight !in 1..512) null
            else BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
        }.getOrNull()
    }
    val vehicle = current?.optJSONObject("vehicle")
    val plate = vehicle?.takeUnless { it.isNull("license_plate") }?.optString("license_plate")?.trim().orEmpty()
    val carDescription = vehicle?.let { car ->
        listOf("make", "model", "color").filterNot { car.isNull(it) }
            .map { car.optString(it).trim() }.filter { it.isNotBlank() }.joinToString(" · ")
    }.orEmpty()
    var copied by remember(plate) { mutableStateOf(false) }
    Surface(shape = androidx.compose.foundation.shape.RoundedCornerShape(20.dp),
        color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (tripStatus == "assigned") {
                val minutes = eta.takeIf { point != null && !failed }
                Text(minutes?.let { "≈ $it мин до подачи" } ?: "Машина едет",
                    style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.primary)
                Text(when {
                    failed && point != null -> "Связь прервалась · на карте последняя позиция"
                    failed -> "Не удалось обновить положение машины"
                    point == null -> "Ожидаем свежие координаты"
                    minutes == null -> "Координаты получены. Время подачи уточняется."
                    else -> "Время может измениться по дороге"
                }, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (failed) {
                TextButton(onClick = { retry++ }) { Text("Обновить данные машины") }
            }
            if (carDescription.isNotBlank() || plate.isNotBlank()) {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (carDescription.isNotBlank()) Text(carDescription, style = MaterialTheme.typography.titleSmall,
                        maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                    if (plate.isNotBlank()) {
                        Row(verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Surface(shape = androidx.compose.foundation.shape.RoundedCornerShape(10.dp),
                                color = MaterialTheme.colorScheme.surface) {
                                Text(plate, Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                                    style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                            }
                            TextButton(onClick = {
                                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                                clipboard.setPrimaryClip(ClipData.newPlainText("Номер машины VEXA", plate))
                                copied = true
                            }) { Text(if (copied) "Скопировано" else "Копировать") }
                        }
                    }
                }
            } else if (current != null) {
                Text("Сведения об автомобиле уточняются", style = MaterialTheme.typography.bodySmall)
            }
            HorizontalDivider()
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.size(48.dp).clip(CircleShape).background(MaterialTheme.colorScheme.surface),
                    contentAlignment = Alignment.Center) {
                    if (bitmap != null) Image(bitmap, "Фото водителя", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                    else Icon(Icons.Default.Person, null, Modifier.size(28.dp), tint = MaterialTheme.colorScheme.primary)
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    val name = current?.takeUnless { it.isNull("name") }?.optString("name")
                        ?.takeIf { it.isNotBlank() } ?: "Водитель"
                    Text(name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                    val rating = current?.takeUnless { it.isNull("rating") }?.optString("rating")
                        ?.toDoubleOrNull()?.takeIf { it.isFinite() && it in 0.0..5.0 }
                    if (rating != null) Text("★ ${String.format(java.util.Locale("ru"), "%.1f", rating)}",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                    if (current == null) Text(if (failed) "Данные временно недоступны" else "Загружаем данные…",
                        style = MaterialTheme.typography.bodySmall)
                    else if (failed && tripStatus != "assigned") Text("Обновляем данные…",
                        style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}
