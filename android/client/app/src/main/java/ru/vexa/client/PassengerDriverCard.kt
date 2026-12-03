package ru.vexa.client

import android.graphics.BitmapFactory
import android.util.Base64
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import org.json.JSONObject

internal enum class PassengerDriverGpsState {
    LOADING, FRESH, CONNECTION_LOST, STALE, NO_FIX, COMPLETED
}

@Composable
internal fun DriverGpsIndicator(state: PassengerDriverGpsState) {
    val (label, color) = when (state) {
        PassengerDriverGpsState.LOADING -> "Проверяем GPS" to MaterialTheme.colorScheme.onSurfaceVariant
        PassengerDriverGpsState.FRESH -> "GPS актуален" to Color(0xFF168A62)
        PassengerDriverGpsState.CONNECTION_LOST -> "Водитель временно потерял связь" to MaterialTheme.colorScheme.error
        PassengerDriverGpsState.STALE -> "Координаты устарели" to Color(0xFFB7791F)
        PassengerDriverGpsState.NO_FIX -> "Ожидаем первую GPS-координату" to MaterialTheme.colorScheme.onSurfaceVariant
        PassengerDriverGpsState.COMPLETED -> "Водитель завершил поездку" to MaterialTheme.colorScheme.primary
    }
    Surface(
        shape = RoundedCornerShape(50),
        color = MaterialTheme.colorScheme.surfaceVariant
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Box(Modifier.size(7.dp).background(color, CircleShape))
            Text(label, color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.labelSmall)
        }
    }
}

/**
 * Публичная карточка водителя только для активного заказа текущего пассажира.
 * Сетевые ошибки не блокируют обновление статуса поездки.
 */
@Composable
internal fun PassengerDriverCard(
    orderId: String,
    driverId: String,
    onLocationChange: (MapPoint?) -> Unit = {}
) {
    var card by remember(orderId, driverId) { mutableStateOf<JSONObject?>(null) }
    var failed by remember(orderId, driverId) { mutableStateOf(false) }
    var gpsState by remember(orderId, driverId) { mutableStateOf(PassengerDriverGpsState.LOADING) }
    val latestLocationCallback by rememberUpdatedState(onLocationChange)

    LaunchedEffect(orderId, driverId) {
        while (true) {
            try {
                val result = JSONObject(ApiClient.getOrderDriverCard(orderId))
                val accepted = result.takeIf { it.optString("driver_id") == driverId }
                card = accepted
                failed = accepted == null
                val fix = accepted?.optJSONObject("location")
                val online = accepted?.optBoolean("driver_online", true) ?: false
                val validForMs = fix?.optLong("valid_for_ms", 0L) ?: 0L
                val point = if (online && validForMs > 0L && fix != null) {
                    val latitude = fix.optDouble("latitude", Double.NaN)
                    val longitude = fix.optDouble("longitude", Double.NaN)
                    if (latitude.isFinite() && latitude in -90.0..90.0 &&
                        longitude.isFinite() && longitude in -180.0..180.0
                    ) MapPoint(latitude, longitude) else null
                } else null
                gpsState = when {
                    accepted == null || !online -> PassengerDriverGpsState.CONNECTION_LOST
                    fix == null && accepted.optString("location_state") == "no_fix" ->
                        PassengerDriverGpsState.NO_FIX
                    validForMs > 0L && point != null -> PassengerDriverGpsState.FRESH
                    else -> PassengerDriverGpsState.STALE
                }
                latestLocationCallback(point)
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                card = null
                failed = true
                gpsState = PassengerDriverGpsState.CONNECTION_LOST
                latestLocationCallback(null)
            }
            delay(15_000L)
        }
    }

    val current = card
    val encoded = current?.optString("photo_base64", "").orEmpty()
    val bitmap = remember(encoded) {
        if (encoded.isBlank() || encoded == "null" || encoded.length > 174_764) null
        else runCatching {
            val bytes = Base64.decode(encoded, Base64.DEFAULT)
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            if (bounds.outWidth !in 1..512 || bounds.outHeight !in 1..512) null
            else BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
        }.getOrNull()
    }

    Surface(
        shape = MaterialTheme.shapes.medium,
        color = MaterialTheme.colorScheme.surface,
        modifier = Modifier.fillMaxWidth()
    ) {
        Row(
            Modifier.padding(10.dp).fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Box(
                Modifier.size(64.dp).clip(CircleShape)
                    .background(MaterialTheme.colorScheme.surfaceVariant),
                contentAlignment = Alignment.Center
            ) {
                if (bitmap != null) {
                    Image(bitmap, "Фото водителя", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                } else {
                    Icon(
                        Icons.Default.Person,
                        "Фото отсутствует",
                        Modifier.size(34.dp),
                        tint = MaterialTheme.colorScheme.primary
                    )
                }
            }
            Column(
                Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(3.dp)
            ) {
                Text(
                    current?.optString("name", "Водитель") ?: "Водитель",
                    fontWeight = FontWeight.Bold
                )
                DriverGpsIndicator(gpsState)
                val rating = current?.optString("rating").orEmpty()
                if (rating.isNotBlank()) {
                    Text("★ ${rating.replace('.', ',')} / 5", color = MaterialTheme.colorScheme.primary)
                }
                current?.optJSONObject("vehicle")?.let { car ->
                    Text(
                        listOf(car.optString("make"), car.optString("model"), car.optString("color"))
                            .filter { it.isNotBlank() }.joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall
                    )
                    Text(car.optString("license_plate"), fontWeight = FontWeight.Bold)
                }
                if (current == null) {
                    Text(
                        if (failed) "Карточка временно недоступна" else "Загружаем данные…",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            }
        }
    }
}
