
package ru.vexa.driver

import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import ru.vexa.offline.VexaSectionBadge
import ru.vexa.offline.vexaSectionIcon
import kotlinx.coroutines.flow.collect

import android.content.Context
import android.widget.Toast
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.MotionEvent
import android.os.SystemClock
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.core.tween
import kotlinx.coroutines.delay
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.BackHandler
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.AccessTime
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Navigation
import androidx.compose.material.icons.filled.AccountBalanceWallet
import androidx.compose.material.icons.filled.Person
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import java.io.IOException
import java.text.NumberFormat
import java.util.Locale
import java.text.SimpleDateFormat
import java.util.TimeZone
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

private val VexaTeal = VexaDesign.mutedTeal
private val VexaInk = VexaDesign.graphite
private val VexaNavy = VexaDesign.surfaceDark
private val VexaBackground = VexaDesign.lightCanvas
private val VexaMuted = VexaDesign.lightScheme().onSurfaceVariant
private val VexaRed = Color(0xFFD5444D)

@Composable
private fun DriverMapLineLamp(online: Boolean) {
 val accent = if (online) Color(0xFF28E768) else Color(0xFFFF4B55)
 val description = if (online) "На линии" else "Не на линии"
 Canvas(Modifier.padding(start = 9.dp).size(28.dp).semantics { contentDescription = description }) {
  val r = size.minDimension / 2f
  drawCircle(accent.copy(alpha = 0.12f), radius = r)
  drawCircle(accent.copy(alpha = 0.28f), radius = r * 0.76f)
  drawCircle(accent, radius = r * 0.48f)
  drawCircle(Color.White.copy(alpha = 0.75f), radius = r * 0.14f,
   center = Offset(center.x - r * 0.13f, center.y - r * 0.13f))
 }
}

private fun formatWalletRubles(kopecks: Long): String {
 val formatter = NumberFormat.getNumberInstance(Locale("ru", "RU"))
 formatter.minimumFractionDigits = 2
 formatter.maximumFractionDigits = 2
 val sign = if (kopecks < 0) "−" else ""
 return sign + formatter.format(kotlin.math.abs(kopecks) / 100.0)
}

private val apiExecutor = Executors.newSingleThreadExecutor()
private val offerPollExecutor = Executors.newSingleThreadExecutor()
private val offerPollInFlight = AtomicBoolean(false)
private val mainHandler = Handler(Looper.getMainLooper())

private fun parseServerTimestampMillis(value: String): Long? {
 val match = Regex(
  """^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})$"""
 ).matchEntire(value.trim()) ?: return null

 val fraction = (match.groupValues[2] + "000").take(3)
 val normalized = "${match.groupValues[1]}.$fraction${match.groupValues[3]}"

 return try {
  val formatter = SimpleDateFormat(
   "yyyy-MM-dd'T'HH:mm:ss.SSSXXX",
   Locale.US
  )
  formatter.isLenient = false
  formatter.timeZone = TimeZone.getTimeZone("UTC")
  formatter.parse(normalized)?.time
 } catch (_: Exception) {
  null
 }
}

class MainActivity : ComponentActivity() {
 private var lastTouch by mutableStateOf(SystemClock.elapsedRealtime())
 private var touching by mutableStateOf(false)
 private var activityResumed by mutableStateOf(false)
 override fun dispatchTouchEvent(event: MotionEvent): Boolean {
  lastTouch = SystemClock.elapsedRealtime()
  when (event.actionMasked) {
   MotionEvent.ACTION_DOWN -> touching = true
   MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> touching = false
  }
  return super.dispatchTouchEvent(event)
 }
 override fun onPause() {
  activityResumed = false
  touching = false
  super.onPause()
 }
 override fun onResume() {
  super.onResume()
  activityResumed = true
  lastTouch = SystemClock.elapsedRealtime()
 }
 override fun onCreate(savedInstanceState: Bundle?) {
  super.onCreate(savedInstanceState)
  setContent {
   // Login screens and authenticated screens share the same graphite VEXA palette.
   val preferences = remember { DriverPreferences.load(this@MainActivity) }
   val systemDark = isSystemInDarkTheme()
   val dark = preferences.theme == "dark" || (preferences.theme == "system" && systemDark)
   MaterialTheme(colorScheme = if (dark) VexaDesign.darkScheme() else VexaDesign.lightScheme()) {
    DriverScreen(lastTouch = lastTouch, touching = touching, activityResumed = activityResumed)
   }
  }
 }
}

private fun runApiCall(
 action: () -> Any?,
 onResult: (Any?, String?) -> Unit
) {
 apiExecutor.execute {
  try {
   val result = action()
   mainHandler.post {
    onResult(result, null)
   }
  } catch (e: Exception) {
   mainHandler.post {
    onResult(null, e.message ?: "Ошибка соединения с сервером")
   }
  }
 }
}

@Composable
private fun VexaCard(
 dark: Boolean,
 modifier: Modifier = Modifier,
 content: @Composable ColumnScope.() -> Unit
) {
 Card(
  modifier = modifier.fillMaxWidth(),
  shape = RoundedCornerShape(22.dp),
  colors = CardDefaults.cardColors(
   containerColor = if (dark) VexaNavy else Color.White
  ),
  elevation = CardDefaults.cardElevation(
   defaultElevation = if (dark) 0.dp else 2.dp
  )
 ) {
  Column(
   modifier = Modifier.padding(16.dp),
   verticalArrangement = Arrangement.spacedBy(10.dp),
   content = content
  )
 }
}

@Composable
private fun SectionTitle(
 title: String,
 subtitle: String? = null,
 color: Color
) {
 Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
  Text(
   text = title,
   color = color,
   fontSize = 19.sp,
   fontWeight = FontWeight.Bold
  )
  if (!subtitle.isNullOrBlank()) {
   Text(
    text = subtitle,
    color = VexaMuted,
    fontSize = 12.sp
   )
  }
 }
}

@Composable
private fun DriverSatelliteGlyph(color: Color) {
 Canvas(modifier = Modifier.size(24.dp)) {
  val scale = size.width / 24f
  rotate(degrees = 45f, pivot = center) {
   drawRoundRect(
    color = color,
    topLeft = Offset(2f * scale, 9f * scale),
    size = Size(6f * scale, 6f * scale),
    cornerRadius = androidx.compose.ui.geometry.CornerRadius(1f * scale)
   )
   drawRoundRect(
    color = color,
    topLeft = Offset(9f * scale, 9f * scale),
    size = Size(6f * scale, 6f * scale),
    cornerRadius = androidx.compose.ui.geometry.CornerRadius(1f * scale)
   )
   drawRoundRect(
    color = color,
    topLeft = Offset(16f * scale, 9f * scale),
    size = Size(6f * scale, 6f * scale),
    cornerRadius = androidx.compose.ui.geometry.CornerRadius(1f * scale)
   )
  }
  drawLine(
   color = color,
   start = Offset(6f * scale, 6f * scale),
   end = Offset(3f * scale, 3f * scale),
   strokeWidth = 2f * scale,
   cap = androidx.compose.ui.graphics.StrokeCap.Round
  )
  drawLine(
   color = color,
   start = Offset(18f * scale, 18f * scale),
   end = Offset(21f * scale, 21f * scale),
   strokeWidth = 2f * scale,
   cap = androidx.compose.ui.graphics.StrokeCap.Round
  )
 }
}

@Composable
private fun DriverKeyGlyph(color: Color) {
 Canvas(modifier = Modifier.size(24.dp)) {
  val scale = size.width / 24f
  drawCircle(
   color = color,
   radius = 4.2f * scale,
   center = Offset(7.5f * scale, 7.5f * scale),
   style = Stroke(width = 2.5f * scale)
  )
  drawLine(
   color = color,
   start = Offset(10.5f * scale, 10.5f * scale),
   end = Offset(20.5f * scale, 20.5f * scale),
   strokeWidth = 2.5f * scale,
   cap = androidx.compose.ui.graphics.StrokeCap.Round
  )
  drawLine(
   color = color,
   start = Offset(15.5f * scale, 15.5f * scale),
   end = Offset(18f * scale, 13f * scale),
   strokeWidth = 2.5f * scale,
   cap = androidx.compose.ui.graphics.StrokeCap.Round
  )
  drawLine(
   color = color,
   start = Offset(18f * scale, 18f * scale),
   end = Offset(20.5f * scale, 15.5f * scale),
   strokeWidth = 2.5f * scale,
   cap = androidx.compose.ui.graphics.StrokeCap.Round
  )
 }
}

@Composable
private fun DriverSignalGlyph(color: Color) {
 Column(
  horizontalAlignment = Alignment.CenterHorizontally,
  verticalArrangement = Arrangement.spacedBy(2.dp),
  modifier = Modifier.width(26.dp)
 ) {
  listOf(24.dp, 18.dp, 12.dp, 6.dp).forEach { barWidth ->
   Box(
    modifier = Modifier
     .width(barWidth)
     .height(3.dp)
     .background(color, RoundedCornerShape(50))
   )
  }
  Box(
   modifier = Modifier
    .size(4.dp)
    .background(color, RoundedCornerShape(50))
  )
 }
}

@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun DriverScreen(lastTouch: Long = 0L, touching: Boolean = false, activityResumed: Boolean = true) {
 val context = androidx.compose.ui.platform.LocalContext.current
 val preview = BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW
 var login by remember { mutableStateOf("") }
 var password by remember { mutableStateOf("") }

 var authorized by remember {
  mutableStateOf(preview || DriverApiClient.getAccessToken() != null)
 }

 var initialSessionRestorePending by remember {
  mutableStateOf(!preview && DriverApiClient.getAccessToken() != null)
 }

 var loading by remember { mutableStateOf(false) }
 var online by remember { mutableStateOf(false) }
 // Visual break mode is session-local; the server's is_online flag is authoritative.
 var onBreak by remember { mutableStateOf(false) }

 var driverName by remember { mutableStateOf(if (preview) "Тестовый водитель" else "Водитель") }
 var phone by remember { mutableStateOf("") }
 var cityName by remember { mutableStateOf("Оболенск") }
 var branchName by remember { mutableStateOf("") }
 var rating by remember { mutableStateOf("") }
 var vehicleDescription by remember { mutableStateOf("") }

 var orders by remember { mutableStateOf(listOf<JSONObject>()) }
 var ordersConfirmed by remember { mutableStateOf(preview) }
 var currentOffer by remember { mutableStateOf<JSONObject?>(null) }
 var offerDeadlineMillis by remember { mutableStateOf(0L) }
 var offerSecondsLeft by remember { mutableStateOf(0) }
 var offerActionInProgress by remember { mutableStateOf(false) }
 var lastResolvedOfferId by remember { mutableStateOf("") }
 var offerPollStatusMessage by remember { mutableStateOf("") }
 var walletBalanceKopecks by remember { mutableStateOf<Long?>(null) }
 var walletAvailableKopecks by remember { mutableStateOf<Long?>(null) }

 var gpsHealthy by remember { mutableStateOf(false) }
 var serverHealthy by remember { mutableStateOf(false) }
 var authHealthy by remember { mutableStateOf(false) }
 var selectedStatusDetails by remember {
  mutableStateOf<Pair<String, String>?>(null)
 }

 var errorMessage by remember { mutableStateOf("") }
 var infoMessage by remember { mutableStateOf("") }

 var driverPreferences by remember(context) {
  mutableStateOf(DriverPreferences.load(context))
 }
  var mainTab by remember { mutableStateOf(0) }
  var mapGuidanceActive by remember { mutableStateOf(false) }
  val mapTab = mainTab == 2
  var supportOpen by remember { mutableStateOf(false) }
  var shiftClock by remember { mutableStateOf(DriverShiftClock()) }
  LaunchedEffect(authorized, online, onBreak) {
   shiftClock = shiftClock.transition(authorized, online, onBreak, SystemClock.elapsedRealtime(), System.currentTimeMillis())
  }
  LaunchedEffect(mainTab) { if (mainTab != 2) mapGuidanceActive = false }
  var settingsReturnTab by remember { mutableStateOf(0) }
  BackHandler(enabled = mainTab != 0) { mainTab = if (mainTab == 5) settingsReturnTab else 0 }
 fun updatePreferences(next: DriverPreferences.State) {
  driverPreferences = next
  DriverPreferences.save(context, next)
 }

 DriverGpsReporter(
  enabled = authorized && !preview,
  onMessage = { message ->
   infoMessage = message
  }
 )

 LaunchedEffect(context, authorized) {
  if (preview) return@LaunchedEffect
  val healthPrefs = context.getSharedPreferences(
   DriverLocationService.STATUS_PREFS,
   Context.MODE_PRIVATE
  )
  var lastAlertId = healthPrefs.getLong(
   DriverLocationService.KEY_ALERT_ID,
   0L
  )

  while (true) {
   gpsHealthy = authorized && healthPrefs.getBoolean(
    DriverLocationService.KEY_GPS_OK,
    false
   )
   serverHealthy = authorized && healthPrefs.getBoolean(
    DriverLocationService.KEY_SERVER_OK,
    false
   )
   authHealthy = authorized && healthPrefs.getBoolean(
    DriverLocationService.KEY_AUTH_OK,
    false
   )

   val currentAlertId = healthPrefs.getLong(
    DriverLocationService.KEY_ALERT_ID,
    0L
   )
   if (currentAlertId != lastAlertId) {
    lastAlertId = currentAlertId
    val alert = healthPrefs.getString(
     DriverLocationService.KEY_ALERT,
     ""
    ).orEmpty()
    if (alert.isNotBlank()) {
     Toast.makeText(context, alert, Toast.LENGTH_SHORT).show()
    }
   }

   kotlinx.coroutines.delay(1000)
  }
 }

 LaunchedEffect(authorized, online) {
  if (preview || !authorized || !online) {
   currentOffer = null
   offerDeadlineMillis = 0L
   offerSecondsLeft = 0
   offerActionInProgress = false
   offerPollStatusMessage = ""
  } else {
   while (true) {
    if (
     !offerActionInProgress &&
     offerPollInFlight.compareAndSet(false, true)
    ) {
     offerPollExecutor.execute {
      try {
       val response = DriverApiClient.getOrderOffers()
       val offers = response.optJSONArray("offers")
       val firstOffer = if (offers != null && offers.length() > 0) {
        offers.optJSONObject(0)
       } else {
        null
       }

       mainHandler.post {
        offerPollInFlight.set(false)

        if (authorized && online && !offerActionInProgress) {
         offerPollStatusMessage = ""

         if (firstOffer == null) {
          currentOffer = null
          offerDeadlineMillis = 0L
          offerSecondsLeft = 0
         } else {
          val offerId = firstOffer.optString("offer_id")
          if (offerId.isNotBlank() && offerId != lastResolvedOfferId) {
           val currentId = currentOffer?.optString("offer_id").orEmpty()
           if (currentId != offerId) {
            currentOffer = firstOffer
            val timeoutSeconds = firstOffer.optInt(
             "response_timeout_seconds",
             13
            ).coerceAtLeast(1)
            val serverDeadline = parseServerTimestampMillis(
             firstOffer.optString("expires_at")
            )
            offerDeadlineMillis = serverDeadline
             ?: (System.currentTimeMillis() +
                 (timeoutSeconds - 2).coerceAtLeast(1) * 1000L)
           } else {
            currentOffer = firstOffer
           }
          }
         }
        }
       }
      } catch (e: Exception) {
       val statusMessage = when (e) {
        is DriverApiHttpException -> when {
         e.statusCode == 401 || e.statusCode == 403 ->
          "Ошибка авторизации (HTTP ${e.statusCode}). Проверьте вход в аккаунт водителя."
         e.statusCode in 500..599 ->
          "Сервер временно недоступен (HTTP ${e.statusCode}). VEXA продолжит проверку автоматически."
         else ->
          "Сервер вернул ошибку HTTP ${e.statusCode}: ${e.message.orEmpty()}"
        }
        is IOException ->
         "Нет связи с сервером. VEXA автоматически возобновит получение заказов после восстановления интернета."
        else ->
         "Не удалось получить предложения заказов: ${e.message ?: "неизвестная ошибка"}"
       }
       mainHandler.post {
        offerPollInFlight.set(false)
        if (authorized && online) {
         offerPollStatusMessage = statusMessage
        }
       }
      }
     }
    }

    kotlinx.coroutines.delay(2000)
   }
  }
 }

 LaunchedEffect(currentOffer?.optString("offer_id"), offerDeadlineMillis) {
  while (currentOffer != null && offerDeadlineMillis > 0L) {
   val remainingMillis = offerDeadlineMillis - System.currentTimeMillis()
   if (remainingMillis <= 0L) {
    currentOffer?.let {
     lastResolvedOfferId = it.optString("offer_id")
    }
    currentOffer = null
    offerSecondsLeft = 0
    break
   }

   offerSecondsLeft = ((remainingMillis + 999L) / 1000L)
    .toInt()
    .coerceAtLeast(1)
   kotlinx.coroutines.delay(250)
  }
 }

 val systemDark = isSystemInDarkTheme()
 val dark = driverPreferences.theme == "dark" ||
         (driverPreferences.theme == "system" && systemDark)

 val backgroundColor = if (dark) VexaDesign.graphite else VexaDesign.lightCanvas
 val foregroundColor = if (dark) VexaDesign.textDark else VexaDesign.textLight
 val secondaryText = if (dark) VexaDesign.darkScheme().onSurfaceVariant else VexaDesign.lightScheme().onSurfaceVariant
 val cardColor = if (dark) VexaDesign.surfaceDark else VexaDesign.lightSurface

 fun loadDriverData() {
  if (preview) return
  loading = true
  errorMessage = ""

  runApiCall(
   action = {
    val profile = DriverApiClient.getProfile()
    val activeOrders = DriverApiClient.getActiveOrders()
    val wallet = DriverApiClient.getWallet()
    Triple(profile, activeOrders, wallet)
   },
   onResult = { result, error ->
    loading = false

    if (error != null) {
     errorMessage = error
     return@runApiCall
    }

    val data = result as Triple<*, *, *>
    val profile = data.first as JSONObject
    val activeOrders = data.second as JSONObject
    val wallet = data.third as JSONObject

    walletBalanceKopecks = wallet.optLong("balance_kopecks", 0L)
    walletAvailableKopecks = wallet.optLong("available_kopecks", 0L)

    driverName = profile.optString("username", "Водитель")
    phone = profile.optString("phone", "")
    online = profile.optBoolean("is_online", false)
    if (online) onBreak = false
    rating = profile.optString("rating", "")

    cityName = profile
     .optJSONObject("city")
     ?.optString("name", "Оболенск")
     ?: "Оболенск"

    branchName = profile
     .optJSONObject("branch")
     ?.optString("name", "")
     ?: ""

    val vehicles = profile.optJSONArray("vehicles")
    vehicleDescription = if (
     vehicles != null && vehicles.length() > 0
    ) {
     val vehicle = vehicles.getJSONObject(0)
     listOf(
      vehicle.optString("make"),
      vehicle.optString("model"),
      vehicle.optString("color"),
      vehicle.optString("license_plate")
     )
      .filter { it.isNotBlank() && it != "null" }
      .joinToString(" · ")
    } else {
     "Автомобиль не указан"
    }

    val orderArray = activeOrders.optJSONArray("orders")
    val loadedOrders = mutableListOf<JSONObject>()

    if (orderArray != null) {
     for (i in 0 until orderArray.length()) {
      loadedOrders.add(orderArray.getJSONObject(i))
     }
    }

    if (orderArray != null) {
     DriverRouteStore90(context).retainOrders(loadedOrders.filter { it.optString("status") in setOf("assigned", "arrived", "in_progress") }.map { it.optString("id") }.toSet())
     ordersConfirmed = true
    }
    orders = loadedOrders
    authorized = true
    infoMessage = "Данные водителя обновлены"
   }
  )
 }

 LaunchedEffect(initialSessionRestorePending) {
  if (initialSessionRestorePending) {
   initialSessionRestorePending = false
   loadDriverData()
  }
 }

 fun changeOnlineStatus(value: Boolean, startBreak: Boolean = false) {
  if (preview) return
  if (loading) return
  if (!value && !DriverDutyRules.canStartBreak(orders.map { it.optString("status") }, currentOffer != null)) {
   errorMessage = "Сначала завершите активную поездку или ответьте на предложение."
   return
  }

  loading = true
  errorMessage = ""

  runApiCall(
   action = {
    DriverApiClient.setOnline(value)
   },
   onResult = { result, error ->
    loading = false

    if (error != null) {
     errorMessage = error
     return@runApiCall
    }

    val response = result as JSONObject
    online = response.optBoolean("is_online", value)
    onBreak = !online && startBreak
    if (!online) DriverLocationService.stop(context)

    infoMessage = if (onBreak) {
     "Перерыв. Новые заказы не предлагаются"
    } else if (online) {
     "Вы вышли на линию"
    } else {
     "Вы сняты с линии"
    }

    if (online) {
     loadDriverData()
    }
   }
  )
 }

 fun refreshOrders(announce: Boolean = true) {
  if (preview) return
  if (loading) return

  loading = true
  errorMessage = ""

  runApiCall(
   action = {
    DriverApiClient.getActiveOrders()
   },
   onResult = { result, error ->
    loading = false

    if (error != null) {
     errorMessage = error
     return@runApiCall
    }

    val response = result as JSONObject
    val array = response.optJSONArray("orders")
    val updated = mutableListOf<JSONObject>()

    if (array != null) {
     for (i in 0 until array.length()) {
      updated.add(array.getJSONObject(i))
     }
    }

    if (array != null) {
     DriverRouteStore90(context).retainOrders(updated.filter { it.optString("status") in setOf("assigned", "arrived", "in_progress") }.map { it.optString("id") }.toSet())
     ordersConfirmed = true
    }
    orders = updated
    if (announce) infoMessage = "Список заказов обновлён"
   }
  )
 }

 LaunchedEffect(authorized) {
  if (!authorized || preview) return@LaunchedEffect
  DriverOrderOverlayEvents.revision.collect { revision ->
   if (revision > 0L) refreshOrders(announce = false)
  }
 }

 // One-shot event shared by in-app acceptance and the overlay service. Do not relaunch
 // on polling or recomposition; only process while the Activity is resumed.
 val acceptedEvent by DriverAcceptedOrder.pending.collectAsState()
 LaunchedEffect(authorized, activityResumed, acceptedEvent) {
  val event = acceptedEvent ?: return@LaunchedEffect
  if (!authorized || preview || !activityResumed) return@LaunchedEffect
  if (!DriverAcceptedOrder.take(event)) return@LaunchedEffect
  DriverAcceptedOrder.clearNotification(context)
  if (event.session != DriverApiClient.getAccessToken()) return@LaunchedEffect
  if (SystemClock.elapsedRealtime() - event.createdAt !in 0L..120_000L) {
   refreshOrders(announce = false)
   return@LaunchedEffect
  }
  val order = event.order
  val id = order.optString("id")
  orders = listOf(order) + orders.filterNot { it.optString("id") == id }
  currentOffer?.let { lastResolvedOfferId = it.optString("offer_id") }
  currentOffer = null
  offerDeadlineMillis = 0L
  offerSecondsLeft = 0
  mainTab = 2
  infoMessage = "Заказ принят · маршрут к пассажиру"
  val choice = DriverNavigator.load(context)
  val pickup = order.optJSONObject("pickup")
  val lat = pickup?.optDouble("latitude", Double.NaN) ?: Double.NaN
  val lon = pickup?.optDouble("longitude", Double.NaN) ?: Double.NaN
  if (choice != DriverNavigator.BUILTIN && !choice.launch(context, lat, lon)) {
   infoMessage = "${choice.title} недоступен · маршрут в VEXA MAP"
  }
 }

 fun respondToOffer(accept: Boolean) {
  if (preview) return
  val offer = currentOffer ?: return
  if (offerActionInProgress) return

  val offerId = offer.optString("offer_id")
  if (offerId.isBlank()) {
   errorMessage = "Не удалось определить предложение заказа"
   return
  }

  val actionSession = DriverApiClient.getAccessToken()
  val offeredOrderId = offer.optJSONObject("order")?.optString("id").orEmpty()
  offerActionInProgress = true
  errorMessage = ""

  runApiCall(
   action = {
    if (accept) {
     DriverApiClient.acceptOrderOffer(offerId)
    } else {
     DriverApiClient.rejectOrderOffer(offerId)
    }
   },
   onResult = { result, error ->
    offerActionInProgress = false

    if (error != null) {
     errorMessage = error
     return@runApiCall
    }

    if (actionSession != DriverApiClient.getAccessToken()) return@runApiCall
    val response = result as JSONObject
    val failed = !response.optBoolean("success", true) ||
     response.optBoolean("expired", false) ||
     response.optBoolean("cancelled", false)

    if (failed) {
     lastResolvedOfferId = offerId
     currentOffer = null
     offerDeadlineMillis = 0L
     offerSecondsLeft = 0
     infoMessage = response.optString(
      "message",
      "Предложение больше недоступно"
     )
    } else {
     lastResolvedOfferId = offerId
     currentOffer = null
     offerDeadlineMillis = 0L
     offerSecondsLeft = 0

     if (accept) {
      if (!DriverAcceptedOrder.publish(response, offeredOrderId, actionSession)) {
       infoMessage = "Проверяем подтверждение заказа"
       refreshOrders()
      }
     } else {
      infoMessage = "Вы отказались от заказа"
     }
    }
   }
  )
 }

 fun advanceOrder(order: JSONObject) {
  if (preview) return
  if (loading) return

  val orderId = order.optString("id")
  val currentStatus = order.optString("status")
  val statusSession = DriverApiClient.getAccessToken()

  val nextStatus = when (currentStatus) {
   "assigned" -> "arrived"
   "arrived" -> "in_progress"
   "in_progress" -> "completed"
   else -> return
  }

  loading = true
  errorMessage = ""

  runApiCall(
   action = {
    val response = DriverApiClient.updateOrderStatus(
     orderId = orderId,
     status = nextStatus
    )
    val wallet = if (nextStatus == "completed") {
     runCatching { DriverApiClient.getWallet() }.getOrNull()
    } else {
     null
    }
    Pair(response, wallet)
   },
   onResult = { result, error ->
    loading = false
    if (statusSession != DriverApiClient.getAccessToken()) return@runApiCall

    if (error != null) {
     errorMessage = error
     // Статус мог сохраниться на сервере, даже если ответ потерялся.
     refreshOrders(announce = false)
    } else {
     val data = result as Pair<*, *>
     val statusResponse = data.first as? JSONObject
     val confirmedOrder = statusResponse?.optJSONObject("order")?.takeIf {
      statusResponse?.optBoolean("success", false) == true && it.optString("id") == orderId && it.optString("status") == nextStatus
     }
     if (confirmedOrder != null) {
      orders = orders.filterNot { it.optString("id") == orderId }
      if (nextStatus != "completed") orders = listOf(confirmedOrder) + orders
      else DriverRouteStore90(context).finishOrder(orderId)
      if (nextStatus == "in_progress") mainTab = 2
     }
     val wallet = data.second as? JSONObject
     if (wallet != null) {
      walletBalanceKopecks = wallet.optLong("balance_kopecks", 0L)
      walletAvailableKopecks = wallet.optLong("available_kopecks", 0L)
     }
     infoMessage = when {
      nextStatus == "completed" && wallet == null ->
       "Поездка завершена. Баланс обновится после восстановления связи"
      nextStatus == "completed" -> "Поездка завершена. Баланс обновлён"
      else -> "Статус заказа обновлён"
     }
     refreshOrders(announce = false)
    }
   }
  )
 }

 MaterialTheme(
  colorScheme = if (dark) VexaDesign.darkScheme() else VexaDesign.lightScheme()
 ) {
  Surface(
   modifier = Modifier.fillMaxSize(),
   color = backgroundColor
  ) {
   if (!authorized) {
    Column(
     modifier = Modifier
      .fillMaxSize()
      .background(backgroundColor)
      .padding(24.dp),
     horizontalAlignment = Alignment.CenterHorizontally,
     verticalArrangement = Arrangement.Center
    ) {
     VexaSectionBadge(vexaSectionIcon("Вход в аккаунт"), size = 72.dp)
     Spacer(Modifier.height(8.dp))

     Text(
      text = "ВОДИТЕЛЬ",
      color = foregroundColor,
      fontSize = 13.sp,
      fontWeight = FontWeight.Bold,
      letterSpacing = 4.sp
     )

     Spacer(Modifier.height(30.dp))

     VexaCard(dark = dark) {
      SectionTitle(
       title = "Вход в аккаунт",
       subtitle = "Введите данные учётной записи водителя",
       color = foregroundColor
      )

      OutlinedTextField(
       value = login,
       onValueChange = { login = it },
       modifier = Modifier.fillMaxWidth(),
       label = { Text("Логин или телефон") },
       singleLine = true,
       enabled = !loading,
       shape = RoundedCornerShape(14.dp)
      )

      OutlinedTextField(
       value = password,
       onValueChange = { password = it },
       modifier = Modifier.fillMaxWidth(),
       label = { Text("Пароль") },
       singleLine = true,
       enabled = !loading,
       visualTransformation = PasswordVisualTransformation(),
       keyboardOptions = KeyboardOptions(
        keyboardType = KeyboardType.Password
       ),
       shape = RoundedCornerShape(14.dp)
      )

      if (errorMessage.isNotBlank()) {
       Text(
        text = errorMessage,
        color = MaterialTheme.colorScheme.error,
        fontSize = 12.sp
       )
      }

      Button(
       onClick = {
        if (login.isBlank() || password.isBlank()) {
         errorMessage = "Введите логин и пароль"
         return@Button
        }

        loading = true
        errorMessage = ""

        runApiCall(
         action = {
          DriverApiClient.login(
           login.trim(),
           password
          )
          DriverApiClient.getProfile()
          DriverApiClient.getActiveOrders()
         },
         onResult = { _, error ->
          loading = false

          if (error != null) {
           DriverRouteStore90(context).clearAll(); DriverApiClient.clearAccessToken()
           errorMessage = error
          } else {
           password = ""
           loadDriverData()
          }
         }
        )
       },
       modifier = Modifier
        .fillMaxWidth()
        .height(52.dp),
       enabled = !loading,
       shape = RoundedCornerShape(15.dp),
       colors = ButtonDefaults.buttonColors(
        containerColor = VexaTeal,
        contentColor = VexaInk
       )
      ) {
       Text(
        text = if (loading) "Подключение..." else "ВОЙТИ",
        fontWeight = FontWeight.Bold
       )
      }

      Text(
       text = "Сервер VEXA · локальный компьютер",
       color = VexaMuted,
       fontSize = 11.sp
      )
     }
    }
   } else {
    val canBreak = DriverDutyRules.canStartBreak(orders.map { it.optString("status") }, currentOffer != null)
    val activeOrder = orders.firstOrNull { it.optString("status") in setOf("assigned", "arrived", "in_progress") }
    Scaffold(
     modifier = Modifier.fillMaxSize(),
     containerColor = backgroundColor,
     bottomBar = {
      NavigationBar(containerColor = MaterialTheme.colorScheme.surface, tonalElevation = 0.dp) {
       val labels = listOf("Смена", "Заказы", "Навигатор", "Деньги", "Профиль")
       val icons = listOf(Icons.Default.AccessTime, Icons.Default.List, Icons.Default.Navigation, Icons.Default.AccountBalanceWallet, Icons.Default.Person)
       labels.forEachIndexed { index, label ->
        NavigationBarItem(selected = mainTab == index, onClick = { mainTab = index }, icon = { Icon(icons[index], contentDescription = label, modifier = Modifier.size(28.dp)) },
         label = { Text(label, fontSize = 9.sp, maxLines = 1, softWrap = false) },
         colors = NavigationBarItemDefaults.colors(
          selectedIconColor = when (index) { 1 -> MaterialTheme.colorScheme.secondary; 3 -> MaterialTheme.colorScheme.tertiary; else -> MaterialTheme.colorScheme.primary },
          selectedTextColor = when (index) { 1 -> MaterialTheme.colorScheme.secondary; 3 -> MaterialTheme.colorScheme.tertiary; else -> MaterialTheme.colorScheme.primary },
          unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
          unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant,
          indicatorColor = when (index) { 1 -> MaterialTheme.colorScheme.secondaryContainer; 3 -> MaterialTheme.colorScheme.tertiaryContainer; else -> MaterialTheme.colorScheme.primary.copy(alpha = 0.13f) }))
       }
      }
     }
    ) { innerPadding ->
     val settingsMenu: @Composable () -> Unit = {
       var headerMenu by remember { mutableStateOf(false) }
       Box {
        IconButton(onClick = { headerMenu = true }) { Icon(Icons.Default.Settings, contentDescription = "Настройки", tint = if (mapTab) Color(0xFFE89A48) else MaterialTheme.colorScheme.secondary, modifier = Modifier.size(26.dp)) }
        DropdownMenu(expanded = headerMenu, onDismissRequest = { headerMenu = false }) {
         DropdownMenuItem(text = { Text("Настройки") }, onClick = { headerMenu = false; settingsReturnTab = mainTab; mainTab = 5 })
         DropdownMenuItem(text = { Text("Служба поддержки") }, onClick = { headerMenu = false; supportOpen = true })
         DropdownMenuItem(text = { Text("Диагностика") }, onClick = {
          headerMenu = false
          selectedStatusDetails = "Диагностика VEXA" to "GPS сервера: ${if (gpsHealthy) "OK" else "не подтверждён"}\nСервер: ${if (serverHealthy) "OK" else "не подтверждён"}\nАвторизация: ${if (authHealthy) "OK" else "не подтверждена"}"
         })
        }
       }
     }
     Column(Modifier.fillMaxSize().padding(innerPadding)) {
      AnimatedVisibility(visible = mainTab != 5 && !mapTab,
       enter = fadeIn(tween(250)) + expandVertically(tween(250)),
       exit = fadeOut(tween(350)) + shrinkVertically(tween(350))) {
       Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
       val pageTitle = when (mainTab) { 0 -> "Смена"; 1 -> "Заказы"; 3 -> "Деньги"; 4 -> "Профиль"; else -> "Навигатор" }
       Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        VexaSectionBadge(vexaSectionIcon(pageTitle), size = 34.dp)
        Column(Modifier.weight(1f)) {
         Text(pageTitle, color = foregroundColor, fontWeight = FontWeight.Bold, fontSize = 18.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
         if (preview) Text("ТЕСТОВЫЙ РЕЖИМ", color = secondaryText, fontSize = 9.sp)
        }
       }
       DriverLineBadge(online)
       settingsMenu()
      }
      }
      if (mainTab == 2) {
       Box(Modifier.fillMaxWidth().weight(1f)) {
        DriverHomeMapCard(cityName = cityName, followGps = driverPreferences.followGps, activeOrder = activeOrder, ordersConfirmed = ordersConfirmed,
         modifier = Modifier.fillMaxSize(), onGuidanceChanged = { mapGuidanceActive = it })
        // Floating controls do not reserve vertical space above the map.
        Surface(modifier = Modifier.align(Alignment.TopEnd).padding(top = 4.dp, end = 8.dp),
         shape = RoundedCornerShape(24.dp), color = Color(0xE820262C)) {
         Row(verticalAlignment = Alignment.CenterVertically) {
          DriverMapLineLamp(online = online)
          settingsMenu()
         }
        }
       }
       if (currentOffer != null && online) {
        val offer = currentOffer!!
        val offerOrder = offer.optJSONObject("order") ?: JSONObject()
        Surface(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 3.dp), shape = RoundedCornerShape(12.dp),
         color = MaterialTheme.colorScheme.surfaceVariant) {
         Column(Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
          Text("Новый заказ · $offerSecondsLeft сек. · ${driverOrderFare(offerOrder)} ₽", color = MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.Bold, fontSize = 13.sp)
          Text(offerOrder.optJSONObject("pickup")?.optString("address") ?: "Адрес подачи не указан", maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 12.sp)
          Text(offerOrder.optJSONObject("destination")?.optString("address") ?: "Адрес назначения не указан", maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 12.sp)
          val offerRequirements = driverOrderRequirements(offerOrder).joinToString(" · ")
          if (offerRequirements.isNotBlank()) Text(offerRequirements, fontSize = 12.sp,
           color = MaterialTheme.colorScheme.primary, maxLines = 2, overflow = TextOverflow.Ellipsis)
          Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
           OutlinedButton(onClick = { respondToOffer(false) }, enabled = !offerActionInProgress && offerSecondsLeft > 0, modifier = Modifier.weight(1f)) { Text("Отказаться", fontSize = 12.sp) }
           Button(onClick = { respondToOffer(true) }, enabled = !offerActionInProgress && offerSecondsLeft > 0, modifier = Modifier.weight(1f)) { Text("Принять", fontSize = 12.sp) }
          }
         }
        }
       }
       if (activeOrder != null) {
        Button(onClick = { mainTab = 1 }, modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp)) { Text("Активный заказ · открыть") }
       }
       if (loading) LinearProgressIndicator(Modifier.fillMaxWidth().height(3.dp))
       if (errorMessage.isNotBlank() || offerPollStatusMessage.isNotBlank() || infoMessage.isNotBlank()) {
        TextButton(onClick = { selectedStatusDetails = "Состояние VEXA" to listOf(errorMessage, offerPollStatusMessage, infoMessage).filter { it.isNotBlank() }.joinToString("\n") },
         modifier = Modifier.fillMaxWidth().heightIn(min = 32.dp), contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp)) {
         Text(errorMessage.ifBlank { offerPollStatusMessage.ifBlank { infoMessage } }, maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 11.sp)
        }
       }
       } else if (mainTab == 0) {
        DriverShiftScreen(
         preview = preview, online = online, onBreak = onBreak, loading = loading,
         canBreak = canBreak, clock = shiftClock, city = cityName, rating = rating,
         activeCount = orders.count { it.optString("status") in setOf("assigned", "arrived", "in_progress") },
         offerSeconds = if (online && currentOffer != null) offerSecondsLeft else 0,
         balance = walletBalanceKopecks,
         statusMessage = errorMessage.ifBlank { offerPollStatusMessage.ifBlank { infoMessage } },
         onToggle = {
          if (preview) { online = !online; onBreak = false } else changeOnlineStatus(!online)
         },
         onBreakToggle = { if (onBreak) changeOnlineStatus(true) else if (canBreak) changeOnlineStatus(false, true) },
         onOrders = { mainTab = 1 }, onNavigate = { mainTab = 2 }
        )
       } else if (mainTab == 4) {
       DriverProfileScreen(driverName, phone, cityName, vehicleDescription, branchName, rating)
      } else if (mainTab == 5) {
    DriverSettingsScreen(
     value = driverPreferences,
     onValueChange = ::updatePreferences,
     onBack = { mainTab = settingsReturnTab },
     onLogout = {
      DriverRouteStore90(context).clearAll(); DriverApiClient.clearAccessToken()
      DriverLocationService.stop(context)
      authorized = false
      supportOpen = false
      online = false
      onBreak = false
      orders = emptyList()
      ordersConfirmed = false
      mainTab = 0
      errorMessage = ""
      infoMessage = "Вы вышли из профиля"
     },
     driverName = driverName,
     phone = phone,
     cityName = cityName,
     vehicleDescription = vehicleDescription,
     branchName = branchName, rating = rating
    )
      } else if (mainTab == 3) {
       var financeRefresh by remember { mutableStateOf(0) }
       var financeLoading by remember { mutableStateOf(false) }
       var financeBusy by remember { mutableStateOf(false) }
       PullToRefreshBox(isRefreshing = financeLoading, onRefresh = { if (!preview && !financeLoading && !financeBusy) financeRefresh++ }, modifier = Modifier.fillMaxSize()) {
       Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Деньги", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        if (preview) {
         Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
          Column(Modifier.padding(16.dp)) {
           Text("Демонстрационный баланс", color = secondaryText, fontSize = 13.sp)
           DriverMoneyAmount("0 ₽", dark)
          }
         }
         Text("Тестовый режим. Реальные финансовые операции отключены.")
         OutlinedButton(onClick = { selectedStatusDetails = "Выплаты" to "В тестовой сборке деньги не выводятся." }) { Text("О выплатах") }
        } else DriverFinancePanel(dark = dark, foregroundColor = foregroundColor, secondaryText = secondaryText,
            externalRefresh = financeRefresh, onRefreshState = { busy, operation -> financeLoading = busy; financeBusy = operation })
       }
       }
      } else {
       PullToRefreshBox(isRefreshing = loading && !preview, onRefresh = { refreshOrders() }, modifier = Modifier.fillMaxSize()) {
       LazyColumn(modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp), verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 12.dp)) {
     if (currentOffer != null && online) {
      item {
       val offer = currentOffer!!
       val order = offer.optJSONObject("order") ?: JSONObject()
       val pickup = order.optJSONObject("pickup")
        ?.optString("address", "Не указан")
        ?: "Не указан"
       val destination = order.optJSONObject("destination")
        ?.optString("address", "Не указан")
        ?: "Не указан"
       val orderNumber = order.optString(
        "public_number",
        order.optString("id", "—")
       )
       val price = driverOrderFare(order)
       val distanceMeters = offer.optInt("distance_to_pickup_meters", -1)
       val distanceText = when {
        distanceMeters < 0 -> ""
        distanceMeters >= 1000 -> String.format(
         Locale("ru", "RU"),
         "%.1f км",
         distanceMeters / 1000.0
        )
        else -> "$distanceMeters м"
       }

       VexaCard(dark = dark) {
        Row(
         modifier = Modifier.fillMaxWidth(),
         verticalAlignment = Alignment.CenterVertically
        ) {
         Column(modifier = Modifier.weight(1f)) {
          Text(
           text = "НОВОЕ ПРЕДЛОЖЕНИЕ",
           color = VexaTeal,
           fontSize = 12.sp,
           fontWeight = FontWeight.ExtraBold,
           letterSpacing = 1.sp
          )
          Text(
           text = "Заказ № $orderNumber",
           color = foregroundColor,
           fontSize = 18.sp,
           fontWeight = FontWeight.Bold
          )
         }
         Surface(
          color = if (offerSecondsLeft <= 5) {
           MaterialTheme.colorScheme.errorContainer
          } else {
           VexaTeal.copy(alpha = 0.16f)
          },
          shape = RoundedCornerShape(14.dp)
         ) {
          Text(
           text = "$offerSecondsLeft сек.",
           modifier = Modifier.padding(
            horizontal = 12.dp,
            vertical = 9.dp
           ),
           color = if (offerSecondsLeft <= 5) {
            MaterialTheme.colorScheme.onErrorContainer
           } else {
            if (dark) VexaTeal else Color(0xFF087F75)
           },
           fontSize = 16.sp,
           fontWeight = FontWeight.ExtraBold
          )
         }
        }

        HorizontalDivider(
         color = if (dark) Color.White.copy(alpha = 0.08f)
         else Color.Black.copy(alpha = 0.06f)
        )

        driverOrderRequirements(order).forEach { requirement ->
         Text(requirement, color = VexaTeal, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
        }
        if (!order.isNull("comment") && order.optString("comment").isNotBlank()) {
         Text("Подача: ${order.optString("comment")}", color = secondaryText, fontSize = 12.sp)
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
         Text(
          text = "ОТКУДА",
          color = VexaMuted,
          fontSize = 9.sp,
          fontWeight = FontWeight.Bold
         )
         Text(
          text = pickup,
          color = foregroundColor,
          fontSize = 14.sp,
          fontWeight = FontWeight.Medium
         )
        }

        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
         Text(
          text = "КУДА",
          color = VexaMuted,
          fontSize = 9.sp,
          fontWeight = FontWeight.Bold
         )
         Text(
          text = destination,
          color = foregroundColor,
          fontSize = 14.sp,
          fontWeight = FontWeight.Medium
         )
        }

        Row(
         modifier = Modifier.fillMaxWidth(),
         verticalAlignment = Alignment.CenterVertically
        ) {
         if (price.isNotBlank() && price != "null") {
          Text(
           text = "Стоимость: $price ₽",
           color = foregroundColor,
           fontSize = 17.sp,
           fontWeight = FontWeight.Bold
          )
         }
         Spacer(Modifier.weight(1f))
         if (distanceText.isNotBlank()) {
          Text(
           text = "До подачи: $distanceText",
           color = secondaryText,
           fontSize = 11.sp
          )
         }
        }

        Text(
         text = "Ответьте до окончания таймера. Если не успеть, предложение автоматически перейдёт следующему водителю.",
         color = secondaryText,
         fontSize = 11.sp
        )

        Row(
         modifier = Modifier.fillMaxWidth(),
         horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
         OutlinedButton(
          onClick = { respondToOffer(false) },
          enabled = !offerActionInProgress && offerSecondsLeft > 0,
          modifier = Modifier.weight(1f).height(50.dp),
          shape = RoundedCornerShape(14.dp)
         ) {
          Text("ОТКЛОНИТЬ")
         }

         Button(
          onClick = { respondToOffer(true) },
          enabled = !offerActionInProgress && offerSecondsLeft > 0,
          modifier = Modifier.weight(1f).height(50.dp),
          shape = RoundedCornerShape(14.dp),
          colors = ButtonDefaults.buttonColors(
           containerColor = VexaTeal,
           contentColor = VexaInk
          )
         ) {
          Text(
           text = if (offerActionInProgress) "ОТПРАВКА..." else "ПРИНЯТЬ",
           fontWeight = FontWeight.Bold
          )
         }
        }
       }
      }
     }

     if (offerPollStatusMessage.isNotBlank() && online) {
      item {
       Surface(
        modifier = Modifier.fillMaxWidth(),
        color = MaterialTheme.colorScheme.errorContainer,
        shape = RoundedCornerShape(14.dp)
       ) {
        Text(
         text = offerPollStatusMessage,
         modifier = Modifier.padding(12.dp),
         color = MaterialTheme.colorScheme.onErrorContainer,
         fontSize = 12.sp
        )
       }
      }
     }

     item {
      Row(
       modifier = Modifier.fillMaxWidth(),
       verticalAlignment = Alignment.CenterVertically
      ) {
       Column {
        Text(
         text = "Активные заказы",
         color = foregroundColor,
         fontSize = 20.sp,
         fontWeight = FontWeight.Bold
        )
        Text(
         text = "Ваши текущие поездки",
         color = secondaryText,
         fontSize = 11.sp
        )
       }

       Spacer(Modifier.weight(1f))

       if (errorMessage.isNotBlank()) OutlinedButton(
        onClick = { refreshOrders() },
        enabled = !preview && !loading
       ) {
        Text("Повторить", color = VexaTeal)
       }
      }
     }

     if (orders.isEmpty()) {
      item {
       VexaCard(dark = dark) {
        Box(
         modifier = Modifier
          .fillMaxWidth()
          .padding(vertical = 20.dp),
         contentAlignment = Alignment.Center
        ) {
         Column(
          horizontalAlignment = Alignment.CenterHorizontally,
          verticalArrangement = Arrangement.spacedBy(8.dp)
         ) {
          Text(
           text = "—",
           color = VexaTeal,
           fontSize = 32.sp,
           fontWeight = FontWeight.Bold
          )
          Text(
           text = "Активных заказов пока нет",
           color = foregroundColor,
           fontWeight = FontWeight.SemiBold
          )
          Text(
           text = "Новые назначения появятся здесь",
           color = secondaryText,
           fontSize = 11.sp
          )
         }
        }
       }
      }
     } else {
      items(
       items = orders,
       key = { it.optString("id") }
      ) { order ->
       val pickup = order
        .optJSONObject("pickup")
        ?.optString("address", "Не указан")
        ?: "Не указан"

       val destination = order
        .optJSONObject("destination")
        ?.optString("address", "Не указан")
        ?: "Не указан"

       val status = order.optString("status")
       val orderNumber = order.optString(
        "public_number",
        order.optString("id")
       )

       val statusText = when (status) {
        "new" -> "Новый заказ"
        "accepted" -> "Принят диспетчером"
        "assigned" -> "Водитель назначен"
        "arrived" -> "Вы на месте"
        "in_progress" -> "Поездка выполняется"
        "completed" -> "Поездка завершена"
        "cancelled" -> "Заказ отменён"
        else -> status
       }

       val nextAction = when (status) {
        "assigned" -> "Я на месте"
        "arrived" -> "Начать поездку"
        "in_progress" -> "Завершить поездку"
        else -> null
       }

       val price = driverOrderFare(order)

       VexaCard(dark = dark) {
        Row(
         modifier = Modifier.fillMaxWidth(),
         verticalAlignment = Alignment.CenterVertically
        ) {
         Text(
          text = "ЗАКАЗ № $orderNumber",
          color = VexaTeal,
          fontSize = 13.sp,
          fontWeight = FontWeight.Bold
         )

         Spacer(Modifier.weight(1f))

         Surface(
          color = VexaTeal.copy(alpha = 0.14f),
          shape = RoundedCornerShape(50)
         ) {
          Text(
           text = statusText,
           modifier = Modifier.padding(
            horizontal = 10.dp,
            vertical = 6.dp
           ),
           color = if (dark) VexaTeal else Color(0xFF087F75),
           fontSize = 10.sp,
           fontWeight = FontWeight.SemiBold
          )
         }
        }

        HorizontalDivider(
         color = if (dark) Color.White.copy(alpha = 0.08f)
         else Color.Black.copy(alpha = 0.06f)
        )

        Column(
         verticalArrangement = Arrangement.spacedBy(5.dp)
        ) {
         Text(
          text = "ОТКУДА",
          color = VexaMuted,
          fontSize = 9.sp,
          fontWeight = FontWeight.Bold
         )
         Text(
          text = pickup,
          color = foregroundColor,
          fontSize = 14.sp,
          fontWeight = FontWeight.Medium
         )
         driverOrderRequirements(order).forEach { requirement ->
          Text(requirement, color = VexaTeal, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
         }
         val pickupInstructions = if (order.isNull("comment")) "" else order.optString("comment").trim()
         if (pickupInstructions.isNotBlank()) {
          Text("Ориентир / комментарий: $pickupInstructions",
           color = secondaryText, fontSize = 12.sp)
         }
        }

        Row(
         modifier = Modifier.padding(start = 5.dp),
         verticalAlignment = Alignment.CenterVertically
        ) {
         Box(
          modifier = Modifier
           .width(2.dp)
           .height(18.dp)
           .background(VexaTeal)
         )
         Text(
          text = "  ↓",
          color = VexaTeal,
          fontSize = 12.sp
         )
        }

        Column(
         verticalArrangement = Arrangement.spacedBy(5.dp)
        ) {
         Text(
          text = "КУДА",
          color = VexaMuted,
          fontSize = 9.sp,
          fontWeight = FontWeight.Bold
         )
         Text(
          text = destination,
          color = foregroundColor,
          fontSize = 14.sp,
          fontWeight = FontWeight.Medium
         )
        }

        val pickupPoint = order.optJSONObject("pickup")
        val destinationPoint = order.optJSONObject("destination")
        val passengerPhone = order.optString("customer_phone")
        Row(
         modifier = Modifier.fillMaxWidth(),
         horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
         OutlinedButton(
          onClick = { DriverQuickActions.openNavigator(context, pickupPoint) },
          enabled = DriverQuickActions.validPoint(pickupPoint),
          modifier = Modifier.weight(1f)
         ) { Text("К подаче", fontSize = 12.sp) }
         OutlinedButton(
          onClick = { DriverQuickActions.openNavigator(context, destinationPoint) },
          enabled = DriverQuickActions.validPoint(destinationPoint),
          modifier = Modifier.weight(1f)
         ) { Text("К адресу", fontSize = 12.sp) }
        }
        if (DriverQuickActions.validPhone(passengerPhone)) {
         OutlinedButton(
          onClick = { DriverQuickActions.openDialer(context, passengerPhone) },
          modifier = Modifier.fillMaxWidth()
         ) { Text("Позвонить пассажиру") }
        }
        Text(
         "Навигация откроется во внешнем приложении",
         color = secondaryText,
         fontSize = 10.sp
        )

        if (price.isNotBlank() && price != "null") {
         Row(
          modifier = Modifier.fillMaxWidth(),
          verticalAlignment = Alignment.CenterVertically
         ) {
          Text(
           text = "Стоимость поездки",
           color = secondaryText,
           fontSize = 12.sp
          )
          Spacer(Modifier.weight(1f))
          Text(
           text = "$price ₽",
           color = foregroundColor,
           fontSize = 18.sp,
           fontWeight = FontWeight.Bold
          )
         }
        }

        if (nextAction != null) {
         Button(
          onClick = { advanceOrder(order) },
          enabled = !loading,
          modifier = Modifier
           .fillMaxWidth()
           .height(50.dp),
          shape = RoundedCornerShape(14.dp),
          colors = ButtonDefaults.buttonColors(
           containerColor = VexaTeal,
           contentColor = VexaInk
          )
         ) {
          Text(
           text = nextAction,
           fontWeight = FontWeight.Bold
          )
         }
        }
       }
      }
     }
     if (loading) {
      item {
       LinearProgressIndicator(
        modifier = Modifier
         .fillMaxWidth()
         .height(3.dp),
        color = VexaTeal,
        trackColor = VexaTeal.copy(alpha = 0.15f)
       )
      }
     }

     if (errorMessage.isNotBlank()) {
      item {
       Surface(
        color = MaterialTheme.colorScheme.errorContainer,
        shape = RoundedCornerShape(12.dp)
       ) {
        Text(
         text = errorMessage,
         modifier = Modifier.padding(12.dp),
         color = MaterialTheme.colorScheme.onErrorContainer,
         fontSize = 12.sp
        )
       }
      }
     }

     if (infoMessage.isNotBlank()) {
      item {
       Text(
        text = infoMessage,
        color = VexaTeal,
        fontSize = 11.sp
       )
      }
     }

       }
       }
      }
     }
    }
   }
   if (supportOpen && authorized) {
    DriverSupportDialog(onDismiss = { supportOpen = false })
   }
   if (selectedStatusDetails != null) {
    val details = selectedStatusDetails!!
    AlertDialog(
     onDismissRequest = { selectedStatusDetails = null },
     title = {
      Text(
       text = details.first,
       fontWeight = FontWeight.Bold
      )
     },
     text = {
      Text(details.second)
     },
     confirmButton = {
      TextButton(
       onClick = { selectedStatusDetails = null }
      ) {
       Text("Понятно")
      }
     }
    )
   }
  }
 }
}

@Composable
private fun ClipMapContainer(
 content: @Composable () -> Unit
) {
 Surface(
  shape = RoundedCornerShape(16.dp),
  color = Color.Transparent
 ) {
  content()
 }
}
