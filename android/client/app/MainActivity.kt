
package ru.vexa.client

import android.os.Bundle
import ru.vexa.offline.OfflineMapMode
import ru.vexa.offline.MapAppearance
import ru.vexa.offline.rememberMapNight
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.background
import androidx.compose.foundation.Image
import androidx.compose.foundation.BorderStroke
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.layout.ContentScale
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.snap
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.lightColorScheme
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

import java.time.Instant
import java.time.OffsetDateTime
import java.util.UUID

private val Ink = Color(0xFF111827)
private val PanelWhite = Color.White

private fun parsePriceQuoteExpiry(value: String): Instant? {
 return runCatching {
  Instant.parse(value)
 }.getOrNull() ?: runCatching {
  OffsetDateTime.parse(value).toInstant()
 }.getOrNull()
}

private fun lastKnownClientLocation(context: Context): Location? {
 val fine = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
 val coarse = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
 if (!fine && !coarse) return null
 val service = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
 return try {
  service.getProviders(true).mapNotNull { provider ->
   runCatching { service.getLastKnownLocation(provider) }.getOrNull()
  }.filter(::usablePassengerLocation)
   .minWithOrNull(compareBy<Location> { it.accuracy }.thenByDescending { it.elapsedRealtimeNanos })
 } catch (_: SecurityException) { null }
}

class MainActivity : ComponentActivity() {
 override fun onCreate(savedInstanceState: Bundle?) {
  super.onCreate(savedInstanceState)
  setContent {
   val context = LocalContext.current
   var selectedTheme by remember { mutableStateOf(VexaClientPreferences.getTheme(context)) }
   var defaultPayment by remember { mutableStateOf(VexaClientPreferences.getDefaultPayment(context)) }
   var settingsOpen by rememberSaveable { mutableStateOf(false) }
   var tripHistoryOpen by rememberSaveable { mutableStateOf(false) }
   var settingsRevision by remember { mutableIntStateOf(0) }
   val useDarkTheme = when (selectedTheme) {
    VexaThemeMode.DARK -> true
    VexaThemeMode.LIGHT -> false
    VexaThemeMode.SYSTEM -> androidx.compose.foundation.isSystemInDarkTheme()
   }
   val colors = if (useDarkTheme) VexaDesign.darkScheme() else VexaDesign.lightScheme()

   MaterialTheme(colorScheme = colors) {
    androidx.compose.runtime.key(ApiClient.passengerScreenKey) {
    ClientScreen(
     onOpenSettings = { settingsOpen = true },
     historyOpen = tripHistoryOpen,
     onHistoryOpenChange = { tripHistoryOpen = it },
     defaultPayment = defaultPayment,
     settingsRevision = settingsRevision,
     settingsOpen = settingsOpen
    )
    }
    if (settingsOpen) {
     BackHandler { settingsRevision++; settingsOpen = false }
     // Separate full-screen dialog keeps map, form and active order state alive
     // while the user edits settings; back or the top arrow closes this page.
     Dialog(
      onDismissRequest = { settingsRevision++; settingsOpen = false },
      properties = DialogProperties(usePlatformDefaultWidth = false)
     ) {
      VexaClientSettingsScreen(
       themeMode = selectedTheme,
       onThemeModeChange = { next ->
        VexaClientPreferences.setTheme(context, next)
        selectedTheme = next
       },
       defaultPayment = defaultPayment,
       onDefaultPaymentChange = { next ->
        VexaClientPreferences.setDefaultPayment(context, next)
        defaultPayment = next
       },
       onOpenHistory = {
        settingsRevision++
        settingsOpen = false
        tripHistoryOpen = true
       },
       onBack = { settingsRevision++; settingsOpen = false }
      )
     }
    }
   }
  }
 }
}

@Composable
fun ClientScreen(onOpenSettings: () -> Unit, historyOpen: Boolean,
                 onHistoryOpenChange: (Boolean) -> Unit, defaultPayment: String, settingsRevision: Int = 0,
                 settingsOpen: Boolean = false) {
 val preview = BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW
 // All existing order state survives navigation to the settings dialog.
 // FIX96: reference graphite panel is independent of map day/night appearance.
 val panelColors = VexaDesign.darkScheme().copy(surface=Color(0xFF26383E),surfaceVariant=Color(0xFF35494F),
  background=Color(0xFF26383E),primary=Color(0xFF24D5C2),primaryContainer=Color(0xFF24D5C2),
  onPrimary=Color(0xFF142C32),onPrimaryContainer=Color(0xFF142C32),onSurfaceVariant=Color(0xFFC0D0D1))
 val Teal = panelColors.primary
 val CancelRed = panelColors.error
 val Ink = panelColors.onSurface
 val PanelWhite = panelColors.surface
 val secondaryText = panelColors.onSurfaceVariant

 var panelFraction by rememberSaveable { mutableFloatStateOf(PassengerPanelRules91.INITIAL) }
 var panelDragging by remember { mutableStateOf(false) }
 var tariffExpanded by rememberSaveable { mutableStateOf(false) }
 var pickup by remember { mutableStateOf("") }
 var destination by remember { mutableStateOf("") }
 var selectedPickup by remember { mutableStateOf<AddressResult?>(null) }
 var selectedDestination by remember { mutableStateOf<AddressResult?>(null) }
 val context = LocalContext.current
 var pickupComment by remember { mutableStateOf("") }
 var pickupEntrance by remember { mutableStateOf("") }
 var gpsError by remember { mutableStateOf("") }
 var gpsLoading by remember { mutableStateOf(false) }
 val gpsScope = rememberCoroutineScope()
 var gpsJob by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
 fun requestPickupPosition() {
  gpsJob?.cancel()
  gpsLoading = true
  gpsError = ""
  gpsJob = gpsScope.launch {
   try {
    val location = lastKnownClientLocation(context) ?: freshPassengerLocation(context)
    if (location == null) gpsError = "Не удалось получить точную позицию. Укажите подачу на карте."
    else {
     pickupComment = ""
     pickupEntrance = ""
     selectedPickup = AddressResult("Моя геопозиция", location.latitude, location.longitude)
     pickup = "Моя геопозиция"
    }
   } catch (e: kotlinx.coroutines.CancellationException) { throw e }
   catch (_: Exception) { gpsError = "Геопозиция недоступна. Укажите подачу на карте." }
   finally { gpsLoading = false }
  }
 }
 val gpsOwner = androidx.lifecycle.compose.LocalLifecycleOwner.current
 androidx.compose.runtime.DisposableEffect(gpsOwner) {
  val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
   if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP) {
    gpsJob?.cancel()
    gpsLoading = false
   }
  }
  gpsOwner.lifecycle.addObserver(observer)
  onDispose { gpsOwner.lifecycle.removeObserver(observer); gpsJob?.cancel() }
 }
 val gpsRequest = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
  if (!granted.values.any { it }) {
   gpsLoading = false
   gpsError = "Разрешите доступ к геопозиции или укажите подачу на карте"
  } else requestPickupPosition()
 }
 var routeAttempt by remember { mutableIntStateOf(0) }

 var tariff by remember { mutableStateOf("") }
 var catalog by remember { mutableStateOf<List<PassengerTariff>>(emptyList()) }
 var catalogStatus by remember { mutableStateOf("") }
 var catalogAttempt by remember { mutableIntStateOf(0) }
 var commentOpen by rememberSaveable { mutableStateOf(false) }

 var customerName by remember {
  mutableStateOf("")
 }

 var cargoVehicle by remember {
  mutableStateOf("Универсал")
 }

 var cargoDescription by remember {
  mutableStateOf("")
 }

 var cargoLoaders by remember {
  mutableIntStateOf(0)
 }

 var child by remember {
  mutableStateOf(false)
 }

 var animal by remember {
  mutableStateOf(false)
 }

 var payment by remember {
  mutableStateOf(defaultPayment)
 }
 LaunchedEffect(defaultPayment) { payment = defaultPayment }

 var home by remember(context) { mutableStateOf(VexaSavedPlaces.load(context, VexaSavedPlaces.HOME)) }
 var work by remember(context) { mutableStateOf(VexaSavedPlaces.load(context, VexaSavedPlaces.WORK)) }
 var savedPlaceMessage by remember { mutableStateOf("") }
 val signedInPhone = if (preview) "" else ApiClient.getPassengerPhone().orEmpty()
 LaunchedEffect(signedInPhone, catalogAttempt) {
  catalog = emptyList()
  catalogStatus = "Загрузка тарифов…"
  try {
   val items = PassengerOrderRepository.cityTariffs()
   catalog = items
   tariff = items.firstOrNull { it.id == tariff }?.id ?: items.firstOrNull()?.id.orEmpty()
   catalogStatus = if (items.isEmpty()) "В городе пока нет доступных тарифов" else ""
  } catch (e: kotlinx.coroutines.CancellationException) {
   throw e
  } catch (_: Exception) {
   tariff = ""
   catalogStatus = "Не удалось загрузить тарифы города"
  }
 }
 LaunchedEffect(signedInPhone, settingsRevision) {
  home = VexaSavedPlaces.load(context, VexaSavedPlaces.HOME)
  work = VexaSavedPlaces.load(context, VexaSavedPlaces.WORK)
 }

 var optionsMenu by remember {
  mutableStateOf(false)
 }

 var paymentMenu by remember {
  mutableStateOf(false)
 }

 var orderCreated by remember {
  mutableStateOf(false)
 }
 var orderTerminal by remember { mutableStateOf(false) }

 var orderSubmitting by remember {
  mutableStateOf(false)
 }

 var orderPublicNumber by remember {
  mutableStateOf<String?>(null)
 }

 var orderError by remember {
  mutableStateOf<String?>(null)
 }

 var pricePreview by remember {
  mutableStateOf<JSONObject?>(null)
 }

 var pricePreviewSignature by remember {
  mutableStateOf<String?>(null)
 }

 var priceQuoteSecondsRemaining by remember {
  mutableIntStateOf(0)
 }

 var priceQuoteExpired by remember {
  mutableStateOf(false)
 }

 val discardRevision = PassengerDraftStore.discardRevision.intValue
 var appliedDiscard by remember { mutableIntStateOf(discardRevision) }
 val draftKey: String? = remember(signedInPhone) { PassengerDraftStore.localKey() }
 var draftLoaded by remember(draftKey) { mutableStateOf(false) }
 var rememberedRoute by remember { mutableStateOf<PassengerSavedRoute?>(null) }
 var routeSummary by remember { mutableStateOf<String?>(null) }
 var routeError by remember { mutableStateOf<String?>(null) }
 val currentRouteOrder = orderPublicNumber.takeIf { orderCreated }
 val routeLine = rememberedRoute?.takeIf {
  !orderTerminal && it.owner == draftKey.orEmpty() && it.orderId == currentRouteOrder &&
   PassengerRouteRules93.sameEndpoints(it.from, it.to, selectedPickup, selectedDestination)
 }?.route?.line.orEmpty()

 fun forgetActiveRoute() {
  draftKey?.let { PassengerRouteMemory.clearAll(context, it); PassengerDraftStore.clear(context, it) }
  rememberedRoute = null
  routeSummary = null
  routeError = null
  selectedPickup = null
  selectedDestination = null
  pickup = ""
  destination = ""
  pickupEntrance = ""
  pickupComment = ""
 }
 fun persistActiveTrip(id: String) {
  val owner = draftKey ?: return
  PassengerRouteMemory.saveTrip(context, owner, PassengerSavedTrip(id, selectedPickup, selectedDestination, pickupEntrance))
  fun matches(value: PassengerSavedRoute) = PassengerRouteRules93.canReuse(value.orderId, id, value.owner == owner,
    PassengerRouteRules93.sameEndpoints(value.from, value.to, selectedPickup, selectedDestination))
  val old = rememberedRoute?.takeIf(::matches) ?: PassengerRouteMemory.loadRoute(context, owner)?.takeIf(::matches)
  if (old != null) {
   val promoted = old.copy(orderId = id)
   PassengerRouteMemory.saveRoute(context, promoted)
   rememberedRoute = promoted
  } else {
   PassengerRouteMemory.clearRoute(context, owner)
   rememberedRoute = null
  }
  PassengerDraftStore.clear(context, owner)
 }

 // Local restoration must not depend on a successful network request.
 LaunchedEffect(draftKey) {
  if (draftKey != null) {
   val savedTrip = if (signedInPhone.isNotBlank()) PassengerRouteMemory.loadTrip(context, draftKey) else null
   if (savedTrip != null) {
    selectedPickup = savedTrip.from
    selectedDestination = savedTrip.to
    pickup = savedTrip.from?.name.orEmpty()
    destination = savedTrip.to?.name.orEmpty()
    pickupEntrance = savedTrip.entrance
    orderPublicNumber = savedTrip.id
    orderCreated = true
    orderTerminal = false
    pricePreview = null
    pricePreviewSignature = null
   } else if (selectedPickup == null && selectedDestination == null && pickupComment.isBlank()) {
    PassengerDraftStore.load(context, draftKey)?.let { draft ->
     selectedPickup = draft.pickup
     selectedDestination = draft.destination
     pickup = draft.pickup?.name.orEmpty()
     destination = draft.destination?.name.orEmpty()
     pickupComment = draft.comment
     pickupEntrance = draft.entrance
     customerName = draft.name
     if (draft.tariff.isNotBlank() && (catalog.isEmpty() || catalog.any { it.id == draft.tariff })) tariff = draft.tariff
     if (draft.payment.isNotBlank()) payment = draft.payment
     child = draft.child
     animal = draft.animal
    }
   }
  }
  draftLoaded = true
 }
 val latestDraft = androidx.compose.runtime.rememberUpdatedState(PassengerDraft(selectedPickup, selectedDestination, pickupComment, customerName, tariff, payment, child, animal, pickupEntrance))
 val latestDraftReady = androidx.compose.runtime.rememberUpdatedState(draftLoaded)
 val latestDiscardApplied = androidx.compose.runtime.rememberUpdatedState(appliedDiscard)
 val latestOrderCreated = androidx.compose.runtime.rememberUpdatedState(orderCreated)
 // Prevent an old screen from rewriting a just-cleared or different account's data.
 fun flushDraft() {
  if (draftKey != null && draftKey == PassengerDraftStore.localKey() && latestDraftReady.value &&
      latestDiscardApplied.value == PassengerDraftStore.discardRevision.intValue) {
   if (latestOrderCreated.value) PassengerDraftStore.clear(context, draftKey)
   else PassengerDraftStore.save(context, draftKey, latestDraft.value)
  }
 }
 androidx.compose.runtime.DisposableEffect(draftKey, gpsOwner) {
  val observer = androidx.lifecycle.LifecycleEventObserver { _, event ->
   if (event == androidx.lifecycle.Lifecycle.Event.ON_STOP) flushDraft()
  }
  gpsOwner.lifecycle.addObserver(observer)
  onDispose { gpsOwner.lifecycle.removeObserver(observer); flushDraft() }
 }
 LaunchedEffect(draftKey, draftLoaded, selectedPickup, selectedDestination, pickupComment, pickupEntrance, customerName, tariff, payment, child, animal, orderCreated, appliedDiscard) {
  if (draftKey == null || !draftLoaded || appliedDiscard != discardRevision) return@LaunchedEffect
  flushDraft()
 }

 var restoreAttempt by remember { mutableIntStateOf(0) }
 var historyChecked by remember(signedInPhone) { mutableStateOf(signedInPhone.isBlank()) }
 var restoreError by remember(signedInPhone) { mutableStateOf(false) }
 val foreground = rememberPassengerForeground()
 LaunchedEffect(signedInPhone, restoreAttempt, draftLoaded, foreground) {
  if (signedInPhone.isBlank() || !draftLoaded || !foreground || historyChecked) return@LaunchedEffect
  restoreError = false
  try {
   val active = PassengerOrderRepository.getActiveOrder()
   kotlinx.coroutines.currentCoroutineContext().ensureActive()
   if (historyChecked || draftKey != PassengerDraftStore.localKey()) return@LaunchedEffect
   if (active != null) {
    val id = active.optString("id").takeIf(PassengerRouteRules93::validOrderId)
        ?: active.optString("public_number").takeIf(PassengerRouteRules93::validOrderId)
        ?: throw IllegalStateException("Не удалось определить текущий заказ")
    selectedPickup = historicalPoint(active, "pickup")
    selectedDestination = historicalPoint(active, "destination")
    pickup = active.optString("pickup_address")
    destination = active.optString("destination_address")
    pickupEntrance = entranceFromInstructions(active.optString("comment"))
    pricePreview = null
    pricePreviewSignature = null
    persistActiveTrip(id)
    orderPublicNumber = id
    orderCreated = true
    orderTerminal = false
   } else if (orderCreated && !orderTerminal) {
    // Successful server response, unlike a connection failure, invalidates the old trip.
    forgetActiveRoute()
    orderPublicNumber = null
    orderCreated = false
    orderTerminal = false
   }
   // Anonymous draft is no longer needed after a successful authenticated check.
   val guest = "guest:" + BuildConfig.VEXA_CITY_CODE
   PassengerDraftStore.clear(context, guest)
   PassengerRouteMemory.clearAll(context, guest)
   historyChecked = true
  } catch (cancel: kotlinx.coroutines.CancellationException) {
   throw cancel
  } catch (_: Exception) {
   restoreError = true
  }
 }

 LaunchedEffect(draftKey, draftLoaded, selectedPickup, selectedDestination, currentRouteOrder, orderTerminal,
     OfflineMapMode.changeCounter.intValue, routeAttempt, appliedDiscard, foreground) {
  if (!draftLoaded || appliedDiscard != discardRevision) return@LaunchedEffect
  if (draftKey != PassengerDraftStore.localKey()) return@LaunchedEffect
  val owner = draftKey.orEmpty()
  val start = selectedPickup
  val end = selectedDestination
  if (orderTerminal || start == null || end == null) {
   rememberedRoute = null
   routeSummary = null
   routeError = null
   if (draftKey != null) PassengerRouteMemory.clearRoute(context, draftKey)
   return@LaunchedEffect
  }
  fun matches(value: PassengerSavedRoute): Boolean = PassengerRouteRules93.canReuse(
   value.orderId, currentRouteOrder, value.owner == owner ||
    (value.owner.startsWith("guest:") && signedInPhone.isNotBlank() && value.orderId == null && currentRouteOrder == null),
   PassengerRouteRules93.sameEndpoints(value.from, value.to, start, end))
  val cached = rememberedRoute?.takeIf(::matches)
   ?: draftKey?.let { PassengerRouteMemory.loadRoute(context, it) }?.takeIf(::matches)
  rememberedRoute = cached?.copy(owner = owner, orderId = currentRouteOrder)
  fun summary(result: VexaRoute, saved: Boolean): String =
   "${if (saved) "Сохранённый маршрут" else if (result.offline) "Офлайн-предпросмотр (не для расчёта тарифа)" else "Маршрут"}: %.1f км, %d мин".format(
    java.util.Locale("ru", "RU"), result.meters / 1000, (result.seconds / 60).toInt())
  routeSummary = cached?.let { summary(it.route, true) }
  routeError = null
  if (draftKey != null) {
   if (cached == null) PassengerRouteMemory.clearRoute(context, draftKey)
   else if (cached.owner != owner || cached.orderId != currentRouteOrder)
    rememberedRoute?.let { PassengerRouteMemory.saveRoute(context, it) }
  }
  if (!foreground) return@LaunchedEffect
  if (cached == null) routeSummary = "Строим маршрут VEXA MAP..."
  try {
   val result = VexaRouting.route(context, start, end)
   kotlinx.coroutines.currentCoroutineContext().ensureActive()
   if (draftKey != null && draftKey != PassengerDraftStore.localKey()) return@LaunchedEffect
   // A concurrent reset must not resurrect the previous line.
   if (orderTerminal || appliedDiscard != PassengerDraftStore.discardRevision.intValue ||
       !PassengerRouteRules93.sameEndpoints(start, end, selectedPickup, selectedDestination) ||
       currentRouteOrder != orderPublicNumber.takeIf { orderCreated }) return@LaunchedEffect
   require(PassengerRouteRules93.validRoute(result)) { "Некорректная геометрия маршрута" }
   val value = PassengerSavedRoute(owner, currentRouteOrder, start, end, result)
   rememberedRoute = value
   if (draftKey != null) PassengerRouteMemory.saveRoute(context, value)
   routeSummary = summary(result, false)
  } catch (error: Exception) {
   if (error is kotlinx.coroutines.CancellationException) throw error
   routeSummary = cached?.let { summary(it.route, true) }
   routeError = if (cached != null) "Не удалось обновить маршрут. Показан сохранённый путь."
       else error.message ?: "VEXA MAP: построение маршрута недоступно"
  }
 }

 LaunchedEffect(pricePreview) {
  val preview = pricePreview

  if (preview == null) {
   priceQuoteSecondsRemaining = 0
   priceQuoteExpired = false
   return@LaunchedEffect
  }

  val expiresAtValue = preview.optString(
   "price_quote_expires_at",
   ""
  )

  val expiresAt = parsePriceQuoteExpiry(expiresAtValue)

  if (expiresAt == null) {
   priceQuoteSecondsRemaining = 0
   priceQuoteExpired = true
   return@LaunchedEffect
  }

  while (true) {
   val remainingMillis =
    java.time.Duration.between(
     Instant.now(),
     expiresAt
    ).toMillis()

   if (remainingMillis <= 0L) {
    priceQuoteSecondsRemaining = 0
    priceQuoteExpired = true
    break
   }

   priceQuoteSecondsRemaining =
    ((remainingMillis + 999L) / 1000L)
     .coerceAtMost(Int.MAX_VALUE.toLong())
     .toInt()

   priceQuoteExpired = false

   delay(1000)
  }
 }

 var showPassengerAuthDialog by remember {
  mutableStateOf(false)
 }

 val currentPricePreviewSignature = listOf(
  tariff,
  customerName.trim(),
  selectedPickup?.name.orEmpty(),
  selectedPickup?.latitude?.toString().orEmpty(),
  selectedPickup?.longitude?.toString().orEmpty(),
  selectedDestination?.name.orEmpty(),
  selectedDestination?.latitude?.toString().orEmpty(),
  selectedDestination?.longitude?.toString().orEmpty(),
  payment,
  child.toString(),
  animal.toString(),
  cargoVehicle,
  cargoDescription.trim(),
  cargoLoaders.toString(),
  pickupEntrance.trim(),
  pickupComment.trim()
 ).joinToString("|")
 val coroutineScope = rememberCoroutineScope()

 val hasCurrentPricePreview =
  pricePreview != null &&
   pricePreviewSignature == currentPricePreviewSignature &&
   !priceQuoteExpired

 val animatedFraction by animateFloatAsState(
  targetValue = panelFraction,
  animationSpec = if (panelDragging) snap() else spring(dampingRatio = 0.88f, stiffness = 420f),
  label = "PanelHeight"
 )

 var choosingPickup by remember { mutableStateOf(false) }
 var pickingDestination by remember { mutableStateOf(false) }
 var recentDestinations by remember(signedInPhone) { mutableStateOf<List<AddressResult>>(emptyList()) }
 LaunchedEffect(signedInPhone, orderCreated) {
  if (signedInPhone.isBlank() || orderCreated) return@LaunchedEffect
  try {
   val history = org.json.JSONArray(ApiClient.getPassengerOrders(limit = 50))
   recentDestinations = (0 until history.length()).mapNotNull { index ->
    history.optJSONObject(index)?.takeIf { it.optString("status") == "completed" && it.optString("city_code") == BuildConfig.VEXA_CITY_CODE }
     ?.let { historicalPoint(it, "destination") }
   }.distinctBy { Triple(it.name.trim().lowercase(), Math.round(it.latitude * 10000), Math.round(it.longitude * 10000)) }.take(3)
  } catch (cancel: kotlinx.coroutines.CancellationException) { throw cancel }
  catch (_: Exception) { recentDestinations = emptyList() }
 }
 LaunchedEffect(orderCreated) { if (orderCreated) choosingPickup = false }
 val canChoosePickup = draftLoaded && historyChecked && !gpsLoading && !orderSubmitting && !orderCreated
 BackHandler(enabled = choosingPickup) { choosingPickup = false }
 val orderFormScroll = rememberScrollState()
 LaunchedEffect(orderCreated) { if (orderCreated) orderFormScroll.scrollTo(0) }
 val density = LocalDensity.current
 val keyboardVisible = WindowInsets.ime.getBottom(density) > 0
 val mapAppearanceRevision = OfflineMapMode.changeCounter.intValue
 val darkMap = rememberMapNight(remember(mapAppearanceRevision) { MapAppearance.load(context) })

 var searchingCar by remember(orderPublicNumber) { mutableStateOf(false) }
 var routeTarget by rememberSaveable { mutableStateOf(false) }
 var routeEditorOpen by rememberSaveable { mutableStateOf(false) }
 fun applyRoute(from: AddressResult?, to: AddressResult?) {
  if (selectedPickup != from) { pickupComment = ""; pickupEntrance = "" }
  selectedPickup = from
  selectedDestination = to
  pickup = from?.name.orEmpty()
  destination = to?.name.orEmpty()


  gpsError = ""
  orderError = null
  pricePreview = null
  pricePreviewSignature = null
 }
 LaunchedEffect(discardRevision, orderSubmitting) {
  if (discardRevision != appliedDiscard && !orderSubmitting) {
   appliedDiscard = discardRevision
   if (!orderCreated) {
    gpsJob?.cancel()
    routeEditorOpen = false
    choosingPickup = false
    applyRoute(null, null)
    child = false
    animal = false
   }
  }
 }
 LaunchedEffect(orderCreated) { if (orderCreated) routeEditorOpen = false }
 if (routeEditorOpen && draftLoaded && historyChecked && !orderCreated) PassengerRouteEditor(
  selectedPickup, selectedDestination,
  saved = listOfNotNull(home?.let { "Дом" to it }, work?.let { "Работа" to it }),
  recent = recentDestinations,
  initialDestination = routeTarget,
  onApply = { from, to ->
   if (canChoosePickup) applyRoute(from, to)
   routeEditorOpen = false
  },
  onMap = { target ->
   routeEditorOpen = false
   if (canChoosePickup) { pickingDestination = target; choosingPickup = true }
  },
  onDismiss = { routeEditorOpen = false })
 var trackedCar by remember(orderPublicNumber) { mutableStateOf<MapPoint?>(null) }
 val passengerSharedPoint = PassengerLocationShareState.point.value
 BoxWithConstraints(
  modifier = Modifier.fillMaxSize().navigationBarsPadding().imePadding()
 ) {
  val screenHeightPx = with(density) { maxHeight.toPx().coerceAtLeast(1f) }
  val sheetHeight = maxHeight * (if (keyboardVisible) PassengerPanelRules91.EXPANDED else if (panelDragging) panelFraction else animatedFraction)
  VexaMapView(
   pickup = selectedPickup,
   destination = selectedDestination,
   route = routeLine,
   driverPoint = trackedCar,
   passengerPoint = passengerSharedPoint,
   searchingCar = searchingCar,
   controlsVisible = !settingsOpen && !historyOpen && !routeEditorOpen &&
       !showPassengerAuthDialog && !paymentMenu && !optionsMenu,
   compassVisible = !keyboardVisible,
   panelOverlap = if (choosingPickup) 0.dp else 28.dp,
   onChoosePickupAtGps = { if (canChoosePickup) { pickingDestination = false; choosingPickup = true } },
   canSelectSearch = canChoosePickup,
   onSelectSearch = { point, isDestination, entrance ->
    if (canChoosePickup) {
     if (isDestination) { selectedDestination = point; destination = point.name }
     else { if(selectedPickup != point) pickupComment = ""; selectedPickup = point; pickup = point.name; pickupEntrance = entrance.orEmpty(); gpsError = "" }
     orderError = null; pricePreview = null; pricePreviewSignature = null
    }
   },
   modifier = Modifier.fillMaxSize().padding(bottom = if (choosingPickup) 0.dp else (sheetHeight - 28.dp).coerceAtLeast(0.dp)),
   choosingPickup = choosingPickup,
   pickingDestination = pickingDestination,
   onConfirmPickup = { point, entrance ->
    if (canChoosePickup) {
     if (pickingDestination) {
      selectedDestination = point
      destination = point.name

     } else {
     if (selectedPickup != point) pickupComment = ""
     pickupEntrance = entrance.orEmpty()
     selectedPickup = point
     pickup = point.name

     gpsError = ""
     }
     orderError = null
     pricePreview = null
     pricePreviewSignature = null
    }
    choosingPickup = false
   },
   onCancelPickup = { choosingPickup = false },
   onEditPickupAddress = {
    if (canChoosePickup) {
     routeTarget = pickingDestination
     choosingPickup = false
     routeEditorOpen = true
    }
   }
  )

  // Keep the map header free of capsules; a 48 dp transparent settings target.
  if (!choosingPickup) IconButton(
   onClick = onOpenSettings,
   modifier = Modifier.align(Alignment.TopEnd).statusBarsPadding().padding(top = 8.dp, end = 8.dp).size(48.dp)
  ) {
   Icon(imageVector = Icons.Default.Settings, contentDescription = "Настройки VEXA",
    tint = if (darkMap) Color.White else Color(0xFF26353B), modifier = Modifier.size(26.dp))
  }

  MaterialTheme(colorScheme = panelColors) {
  if (!choosingPickup) Surface(
   modifier = Modifier
    .align(Alignment.BottomCenter)
    .fillMaxWidth()
    .height(sheetHeight),
   color = PanelWhite,
   shape = RoundedCornerShape(
    topStart = 28.dp,
    topEnd = 28.dp
   ),
   shadowElevation = 0.dp,
   border = BorderStroke(1.2.dp, Color(0xFF24D5C2))
  ) {
   Box(Modifier.fillMaxSize()) {
   Image(painterResource(R.drawable.vexa_panel96),null,Modifier.matchParentSize().clip(RoundedCornerShape(topStart=28.dp,topEnd=28.dp)),contentScale=ContentScale.FillBounds)
   Column(
    // Insets are handled once by the parent, including the keyboard.
    modifier = Modifier.fillMaxSize()
   ) {
    Box(
     modifier = Modifier
      .fillMaxWidth()
      .height(28.dp)
      .semantics { contentDescription = "Высота панели заказа" }
      .clickable(
       role = androidx.compose.ui.semantics.Role.Button,
       onClickLabel = if (panelFraction < 0.7f) "Развернуть панель" else "Свернуть панель",
       onClick = { panelFraction = PassengerPanelRules91.toggle(panelFraction) }
      )
      .pointerInput(screenHeightPx) {
       var start = PassengerPanelRules91.INITIAL
       detectVerticalDragGestures(
        onDragStart = { start = panelFraction; panelDragging = true },
        onVerticalDrag = { change, dragAmount ->
         change.consume()
         panelFraction = PassengerPanelRules91.dragged(panelFraction, dragAmount, screenHeightPx)
        },
        onDragEnd = {
         panelDragging = false
         panelFraction = PassengerPanelRules91.settle(start, panelFraction)
        },
        onDragCancel = {
         panelDragging = false
         panelFraction = PassengerPanelRules91.cancel(panelFraction)
        }
       )
      },
     contentAlignment = Alignment.Center
    ) {
     Box(
      modifier = Modifier
       .width(40.dp)
       .height(4.dp)
       .clip(RoundedCornerShape(50))
       .background(Color(0xFF24D5C2))
     )
    }

    PassengerPanelHeader96(draftKey, customerName, Modifier.padding(horizontal=12.dp,vertical=2.dp))
    Column(
     modifier = Modifier
      .weight(1f).fillMaxWidth()
      .verticalScroll(orderFormScroll)
      .padding(
       start = 12.dp,
       end = 12.dp,
       bottom = 6.dp
      ),
     verticalArrangement = Arrangement.spacedBy(4.dp)
    ) {
     if (!historyChecked) {
      Text(if (restoreError) "Не удалось проверить текущую поездку" else "Проверяем текущую поездку…",
       style = MaterialTheme.typography.bodyMedium)
      if (orderCreated && routeLine.isNotEmpty()) Text("Маршрут сохранён на устройстве. Статус поездки не подтверждён.",
       style = MaterialTheme.typography.bodySmall)
      if (restoreError) OutlinedButton(onClick = { restoreAttempt++ }) { Text("Повторить проверку") }
     }
     if (orderCreated && orderPublicNumber != null) {
     if (historyChecked || restoreError) {
     orderPublicNumber?.let { number ->
      PassengerOrderStatusPanel(
       orderIdentifier = number,
       onDriverPoint = { trackedCar = it },
       onSearchingChange = { searchingCar = it },
       onVerified = { historyChecked = true; restoreError = false },
       onTerminal = { orderTerminal = true; forgetActiveRoute() },
       onUnavailable = { orderTerminal = true; forgetActiveRoute() },
       onNewTrip = {
        forgetActiveRoute()
        if (!historyChecked) restoreAttempt++
        orderPublicNumber = null
        orderCreated = false
        orderTerminal = false
        pricePreview = null
        pricePreviewSignature = null
        orderError = null
        pickupEntrance = ""
        pickupComment = ""
       }
      )

     }
     }
      orderError?.let { Text(it, color = CancelRed) }
     } else {
     orderError?.let { Text(it, color = CancelRed, fontSize = 12.sp) }
     PassengerChoiceRow("Откуда", selectedPickup?.name ?: "Адрес подачи", enabled = canChoosePickup) { routeTarget = false; routeEditorOpen = true }
     PassengerChoiceRow("Куда", selectedDestination?.name ?: "Адрес назначения", enabled = canChoosePickup) { routeTarget = true; routeEditorOpen = true }
       Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        PassengerYellowAddressButton(passengerMapAction98(false), Modifier.weight(1f), destination = false, enabled = canChoosePickup) {
         pickingDestination = false; choosingPickup = true
        }
        PassengerYellowAddressButton(passengerMapAction98(true), Modifier.weight(1f), destination = true, enabled = canChoosePickup) {
         pickingDestination = true; choosingPickup = true
        }
       }
       Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
       OutlinedButton(
        onClick = {
         val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
          ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
         if (allowed) requestPickupPosition()
         else {
          gpsLoading = true
          gpsRequest.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
         }
        },
        enabled = canChoosePickup,
        modifier = Modifier.weight(1f).heightIn(min = 48.dp),
        contentPadding = PaddingValues(horizontal = 6.dp, vertical = 4.dp)
       ) { Text(if (gpsLoading) "Определяем…" else "Где Я (GPS)", fontSize = 12.sp, maxLines = 1) }
      androidx.compose.material3.TextButton(onClick = { commentOpen = !commentOpen },
       modifier = Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 4.dp)) {
       Text(if (commentOpen) "Скрыть детали" else if (pickupEntrance.isBlank() && pickupComment.isBlank()) "+ Подъезд" else "Подъезд · изменить", fontSize = 12.sp, maxLines = 1)
      }
      if (selectedPickup != null || selectedDestination != null) IconButton(
       enabled = canChoosePickup, onClick = { PassengerDraftStore.discard(context) }, modifier = Modifier.size(48.dp)) {
       Icon(androidx.compose.material.icons.Icons.Default.Close, contentDescription = "Очистить маршрут", tint = Teal)
      }
     }
     PassengerLocationShareButton94(enabled = false, sharing = false, onClick = {})
     Text("Доступно после назначения водителя", style = MaterialTheme.typography.labelSmall, color = secondaryText)
       if (gpsLoading) androidx.compose.material3.TextButton(onClick = {
        gpsJob?.cancel()
        gpsLoading = false
       }) { Text("Отменить определение позиции") }
       if (gpsError.isNotBlank()) Text(gpsError, color = CancelRed, fontSize = 11.sp)
     if (commentOpen) {
       OutlinedTextField(
        value = pickupEntrance,
        onValueChange = { value ->
         if (value.length <= 12 && value.all { it.isLetterOrDigit() || it == ' ' || it == '/' || it == '-' })
          pickupEntrance = value
         if (value.isNotBlank() && pickupComment.length > 475) pickupComment = pickupComment.take(475)
        },
        label = { Text("Подъезд") },
        placeholder = { Text("Например, 2") },
        modifier = Modifier.fillMaxWidth(),
        singleLine = true
       )
       OutlinedTextField(
        value = pickupComment,
        onValueChange = {
         val limit = if (pickupEntrance.isBlank()) 500 else 475
         if (it.length <= limit) pickupComment = it
        },
        label = { Text("Ориентир, вход или пожелание") },
        modifier = Modifier.fillMaxWidth(),
        singleLine = false,
        maxLines = 3
       )

     }
     routeSummary?.let { summary ->
      Text(
       summary,
       color = Teal,
       style = MaterialTheme.typography.bodySmall
      )
     }

     routeError?.let { error ->
      Text(error, color = CancelRed, fontSize = 11.sp)
      androidx.compose.material3.TextButton(
       enabled = canChoosePickup && selectedPickup != null && selectedDestination != null,
       onClick = { routeAttempt++ }) { Text("Повторить построение маршрута") }
     }

     OutlinedTextField(
      value = customerName,
      onValueChange = {
       customerName = it
       orderError = null
      },
      label = {
       Text("Имя", fontSize = 13.sp)
      },
      placeholder = {
       Text("Ваше имя", fontSize = 13.sp)
      },
      modifier = Modifier.fillMaxWidth(),
      textStyle = MaterialTheme.typography.bodyMedium.copy(fontSize = 13.sp),
      shape = RoundedCornerShape(12.dp),
      singleLine = true
     )

     PassengerChoiceRow("Выбрать тариф", catalog.firstOrNull { it.id == tariff }?.name ?: "Тариф не выбран",
      enabled = !orderSubmitting) { tariffExpanded = !tariffExpanded }
     if (tariffExpanded && catalog.isNotEmpty()) {
      PassengerTariffCards(catalog, tariff, !orderSubmitting) { id ->
       tariff = id
       tariffExpanded = false
       orderError = null
      }
      androidx.compose.material3.TextButton(enabled = !orderSubmitting, onClick = { catalogAttempt++ }) { Text("Обновить тарифы", fontSize = 12.sp) }
     }
     if (catalogStatus.isNotEmpty()) {
      Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
       Text(catalogStatus, modifier = Modifier.weight(1f), color = secondaryText, fontSize = 11.sp)
       if (catalogStatus != "Загрузка тарифов…") androidx.compose.material3.TextButton(onClick = { catalogAttempt++ }) {
        Text("Повторить", fontSize = 12.sp)
       }
      }
     }
     PassengerChoiceRow("Оплата", payment, onClick = { paymentMenu = true })
     if (paymentMenu) PassengerPaymentSheet(payment,
      onSelect = { method -> payment = method; paymentMenu = false },
      onDismiss = { paymentMenu = false })

     val selectedTariff = catalog.firstOrNull { it.id == tariff }
     selectedTariff?.let { item ->
      val terms = listOfNotNull(
       item.minimum?.let { "Минимальная цена ${fareAmount(it)} ₽" },
       item.freeWait?.takeIf { it > 0 }?.let { "Бесплатное ожидание $it мин" }
      )
      if (terms.isNotEmpty()) Text(terms.joinToString(" · "), style = MaterialTheme.typography.bodySmall,
       color = secondaryText)
     }
     if (selectedTariff?.cargo == true) {
      Text(
       "Тип грузового автомобиля",
       color = Ink,
       style = MaterialTheme.typography.titleSmall
      )

      Column(
       verticalArrangement = Arrangement.spacedBy(6.dp)
      ) {
       listOf(
        "Универсал",
        "Каблук / небольшой фургон",
        "Средний грузовой фургон",
        "Газель"
       ).forEach { vehicle ->
        FilterChip(
         selected = cargoVehicle == vehicle,
         onClick = {
          cargoVehicle = vehicle
         },
         label = {
          Text(vehicle)
         }
        )
       }
      }

      OutlinedTextField(
       value = cargoDescription,
       onValueChange = {
        cargoDescription = it
       },
       label = {
        Text("Описание груза")
       },
       modifier = Modifier.fillMaxWidth(),
       minLines = 2
      )

      Text(
       "Дополнительная услуга",
       color = Ink,
       style = MaterialTheme.typography.titleSmall
      )

      Text("Количество грузчиков")

      Row(
       horizontalArrangement = Arrangement.spacedBy(8.dp)
      ) {
       (0..4).forEach { count ->
        FilterChip(
         selected = cargoLoaders == count,
         onClick = {
          cargoLoaders = count
         },
         label = {
          Text(
           if (count == 0) {
            "Без грузчиков"
           } else {
            "$count"
           }
          )
         }
        )
       }
      }
     }

     if (selectedTariff != null && !selectedTariff.cargo) Box {
      PassengerChoiceRow("Пожелания",
       listOfNotNull("Детское кресло".takeIf { child }, "С животным".takeIf { animal })
        .joinToString(" · ").ifBlank { "Добавить к поездке" },
       onClick = { optionsMenu = true })
      if (optionsMenu) PassengerWishesSheet(
       selectedTariff, child, animal,
       onApply = { seat, pet -> child = seat; animal = pet; optionsMenu = false },
       onDismiss = { optionsMenu = false })
     }

     if (destination.isBlank() && recentDestinations.isNotEmpty() && canChoosePickup) {
      Text("Недавние назначения", style = MaterialTheme.typography.labelLarge)
      Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
       recentDestinations.forEach { place ->
        androidx.compose.material3.AssistChip(onClick = {
         destination = place.name
         selectedDestination = place

         orderError = null
         pricePreview = null
         pricePreviewSignature = null
        }, label = { Text(place.name, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
         modifier = Modifier.widthIn(max = 220.dp)) })
       }
      }
     }
     if (!preview && signedInPhone.isNotBlank() &&
         (home != null || work != null || selectedDestination != null)) {
     VexaClientQuickDestinations(
      home = home.takeUnless { preview || ApiClient.getAccessToken().isNullOrBlank() },
      work = work.takeUnless { preview || ApiClient.getAccessToken().isNullOrBlank() },
      hasSelectedDestination = selectedDestination != null,
      canEditRoute = canChoosePickup,
      onUse = { place ->
       destination = place.name
       selectedDestination = place

       pricePreview = null
       pricePreviewSignature = null
       savedPlaceMessage = "Адрес выбран. Стоимость будет рассчитана заново."
      },
      onSave = { kind ->
       if (!preview) selectedDestination?.let { point ->
        runCatching { VexaSavedPlaces.save(context, kind, point) }
         .onSuccess {
          home = VexaSavedPlaces.load(context, VexaSavedPlaces.HOME)
          work = VexaSavedPlaces.load(context, VexaSavedPlaces.WORK)
          savedPlaceMessage = "Адрес сохранён только на этом устройстве"
         }.onFailure { savedPlaceMessage = it.message.orEmpty() }
       }
      }
     )
     if (savedPlaceMessage.isNotBlank()) {
      Text(savedPlaceMessage, color = secondaryText, fontSize = 11.sp)
     }
     }

     // Здесь отображается карточка предварительного расчёта.
     // Пассажиру показываем только итоговую стоимость поездки.
     if (
      pricePreview != null &&
      pricePreviewSignature == currentPricePreviewSignature
     ) {
      val preview = pricePreview!!

      val totalPrice = preview.passengerFare()

      val minutes = priceQuoteSecondsRemaining / 60
      val seconds = priceQuoteSecondsRemaining % 60

      Surface(
       modifier = Modifier.fillMaxWidth(),
       shape = RoundedCornerShape(20.dp),
       color = if (priceQuoteExpired) {
        CancelRed.copy(alpha = 0.08f)
       } else {
        MaterialTheme.colorScheme.primaryContainer
       },
       border = androidx.compose.foundation.BorderStroke(1.dp,
        if (priceQuoteExpired) CancelRed.copy(alpha = 0.35f)
        else MaterialTheme.colorScheme.primary.copy(alpha = 0.38f))
      ) {
       Column(
        modifier = Modifier.padding(10.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp)
       ) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
         Column(Modifier.weight(1f)) {
          Text(if (priceQuoteExpired) "Расчёт устарел" else "Стоимость поездки",
           color = if (priceQuoteExpired) CancelRed else MaterialTheme.colorScheme.onPrimaryContainer,
           style = MaterialTheme.typography.labelLarge)
          Text(totalPrice?.let { "$it ₽" } ?: "Цена уточняется",
           color = if (priceQuoteExpired) CancelRed else MaterialTheme.colorScheme.onPrimaryContainer,
           fontSize = 30.sp, fontWeight = androidx.compose.ui.text.font.FontWeight.Bold)
         }
         if (!priceQuoteExpired) Text("%02d:%02d".format(minutes, seconds),
          color = if (priceQuoteSecondsRemaining <= 20) CancelRed else MaterialTheme.colorScheme.onPrimaryContainer,
          style = MaterialTheme.typography.titleMedium)
        }

        FareComponents(preview)

        if (priceQuoteExpired) {
         Text(
          "Срок действия расчёта истёк. " +
                  "Для заказа необходимо рассчитать стоимость заново.",
          color = CancelRed,
          fontSize = 12.sp
         )
        } else {
         Text(
          "После подтверждения заказа стоимость фиксируется.",
          color = secondaryText,
          fontSize = 11.sp
         )
        }
       }
      }
     }


     }
    }
    if (!orderCreated) {
     HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.4f))
     Column(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 6.dp)) {
      orderError?.let { Text(it, color = CancelRed, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis) }
     Button(
      onClick = {
       if (orderCreated || orderSubmitting) {
        return@Button
       }

       if (ApiClient.getAccessToken().isNullOrBlank()) {
        showPassengerAuthDialog = true
        return@Button
       }

       if (customerName.isBlank()) {
        orderError = "Укажите ваше имя."
        return@Button
       }

       val pickupAddress = selectedPickup
       val destinationAddress = selectedDestination

       if (pickupAddress == null) {
        orderError = "Выберите адрес подачи из подсказок."
        return@Button
       }

       if (destinationAddress == null) {
        orderError = "Выберите адрес назначения из подсказок."
        return@Button
       }

       if (routeLine.isEmpty()) {
        orderError = "Дождитесь построения маршрута."
        return@Button
       }

       val requestSignature =
        currentPricePreviewSignature

       val hasCurrentPreview =
        pricePreview != null &&
         pricePreviewSignature == requestSignature &&
         !priceQuoteExpired

       orderSubmitting = true
       orderError = null

       coroutineScope.launch {
        try {
         if (!hasCurrentPreview) {
          val preview =
           PassengerOrderRepository.previewOrderPrice(
            requestedTariffId = tariff,
            customerName = customerName.trim(),
            pickupAddress = pickupAddress.name,
            destinationAddress = destinationAddress.name,
            pickupLatitude = pickupAddress.latitude,
            pickupLongitude = pickupAddress.longitude,
            destinationLatitude = destinationAddress.latitude,
            destinationLongitude = destinationAddress.longitude,
            paymentLabel = payment,
            childSeat = child,
            animalTransport = animal,
            cargoVehicle = cargoVehicle,
            cargoDescription = cargoDescription,
            cargoLoaders = cargoLoaders,
            pickupComment = pickupInstructions(pickupEntrance, pickupComment)
           )

          pricePreview = preview
          pricePreviewSignature = requestSignature

         } else {
          val priceQuoteToken =
           pricePreview?.optString("price_quote_token").orEmpty()

          if (priceQuoteToken.isBlank()) {
           throw IllegalStateException(
            "Сервер не вернул токен расчёта стоимости. " +
                    "Рассчитайте стоимость заново."
           )
          }

          // Один токен ценового предложения всегда даёт один
          // и тот же ключ. Повтор после сетевой ошибки не создаст
          // второй заказ, если сервер уже обработал первый запрос.
          val idempotencyKey = UUID.nameUUIDFromBytes(
           priceQuoteToken.toByteArray(Charsets.UTF_8)
          ).toString()

          val response =
           PassengerOrderRepository.createOrder(
            requestedTariffId = tariff,
            customerName = customerName.trim(),
            pickupAddress = pickupAddress.name,
            destinationAddress = destinationAddress.name,
            pickupLatitude = pickupAddress.latitude,
            pickupLongitude = pickupAddress.longitude,
            destinationLatitude = destinationAddress.latitude,
            destinationLongitude = destinationAddress.longitude,
            paymentLabel = payment,
            childSeat = child,
            animalTransport = animal,
            cargoVehicle = cargoVehicle,
            cargoDescription = cargoDescription,
            cargoLoaders = cargoLoaders,
            pickupComment = pickupInstructions(pickupEntrance, pickupComment),
            priceQuoteToken = priceQuoteToken,
            idempotencyKey = idempotencyKey
           )

          val confirmedOrderId = response.optString("id").takeIf(PassengerRouteRules93::validOrderId)
           ?: response.optString("public_number").takeIf(PassengerRouteRules93::validOrderId)
           ?: throw IllegalStateException("Сервер не вернул идентификатор заказа. Проверьте текущую поездку.")
          persistActiveTrip(confirmedOrderId)
          orderPublicNumber = confirmedOrderId

          orderCreated = true
          orderTerminal = false
         }
        } catch (cancel: kotlinx.coroutines.CancellationException) {
         throw cancel
        } catch (error: Exception) {
         val errorMessage = error.message
          ?: "Не удалось выполнить запрос. Попробуйте ещё раз."

         val requiresPriceRecalculation =
          errorMessage.contains(
           "Ошибка сервера: 409"
          ) && (
           errorMessage.contains(
            "ценовое предложение",
            ignoreCase = true
           ) ||
           errorMessage.contains(
            "Рассчитайте стоимость повторно",
            ignoreCase = true
           ) ||
           errorMessage.contains(
            "Параметры заказа изменились",
            ignoreCase = true
           )
          )

         if (requiresPriceRecalculation) {
          pricePreview = null
          pricePreviewSignature = null

          orderError =
           "Срок действия расчёта истёк или параметры цены изменились. " +
                   "Проверьте стоимость и нажмите «Рассчитать стоимость» ещё раз."
         } else {
          orderError = if (error is ApiHttpException) error.userMessage else errorMessage
         }
        } finally {
         orderSubmitting = false
        }
       }
      },
      enabled = !preview && !gpsLoading && draftLoaded && historyChecked && !orderSubmitting && !orderCreated && catalog.any { it.id == tariff },
      modifier = Modifier
       .fillMaxWidth()
       .heightIn(min = 48.dp),
      colors = ButtonDefaults.buttonColors(
       containerColor = Teal,
       disabledContainerColor = Color(0xFF203C41),
       disabledContentColor = Color(0xFFBFD3D4)
      ),
      border = BorderStroke(1.dp, Color(0xFF24D5C2)),
      shape = RoundedCornerShape(14.dp)
     ) {
      if (orderSubmitting) {
       CircularProgressIndicator(
        modifier = Modifier.size(22.dp),
        color = Color.White,
        strokeWidth = 2.dp
       )
      } else {
       Text(
        text = when {
         preview -> "Тестовый режим · заказ отключён"
         orderCreated -> "Заказ создан"
         hasCurrentPricePreview -> pricePreview?.passengerFare()?.let { "Заказать за $it ₽" } ?: "Подтвердить и заказать"
         else -> "Рассчитать стоимость"
        },
        fontSize = 13.sp, maxLines = 2
       )
      }
     }

     }
    }
   }
  }

   } // PNG background box
  } // graphite order-panel theme

  if (historyOpen) {
   VexaTripHistoryDialog(
    onDismiss = { onHistoryOpenChange(false) },
    repeatEnabled = !orderCreated || orderTerminal,
    onRepeatTrip = { previousPickup, previousDestination ->
     if (orderCreated && !orderTerminal) {
      orderError = "Сначала завершите текущий заказ. Новый маршрут пока не выбран."
      onHistoryOpenChange(false)
     } else {
      if (orderTerminal) forgetActiveRoute()
      pickupComment = ""
      pickupEntrance = ""
      gpsError = ""
      pickup = previousPickup.name
      destination = previousDestination.name
      selectedPickup = previousPickup
      selectedDestination = previousDestination


      pricePreview = null
      pricePreviewSignature = null
      orderCreated = false
      orderTerminal = false
      orderPublicNumber = null
      orderError = null
      panelFraction = PassengerPanelRules91.EXPANDED
      onHistoryOpenChange(false)
     }
    }
   )
  }

  if (!preview && showPassengerAuthDialog) {
   PassengerAuthDialog(
    onAuthenticated = {
     home = VexaSavedPlaces.load(context, VexaSavedPlaces.HOME)
     work = VexaSavedPlaces.load(context, VexaSavedPlaces.WORK)
     showPassengerAuthDialog = false
    },
    onDismiss = {
     showPassengerAuthDialog = false
    }
   )
  }
 }
}

