package ru.vexa.client

import androidx.activity.compose.BackHandler
import ru.vexa.offline.VexaCompactSettings
import ru.vexa.offline.VexaSectionHeader
import ru.vexa.offline.VexaSettingsTile
import androidx.compose.runtime.saveable.rememberSaveable
import ru.vexa.offline.VexaInsetDivider
import ru.vexa.offline.OfflineMapsScreen
import ru.vexa.offline.MapAppearanceSelector
import ru.vexa.offline.OfflineMapMode
import androidx.compose.material3.FilterChip
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner

private fun locationEnabled(context: android.content.Context): Boolean =
    ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) ==
        PackageManager.PERMISSION_GRANTED ||
    ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) ==
        PackageManager.PERMISSION_GRANTED

/** Full-screen settings for working passenger controls. */
@Composable
fun VexaClientSettingsScreen(
    themeMode: VexaThemeMode,
    onThemeModeChange: (VexaThemeMode) -> Unit,
    defaultPayment: String,
    onDefaultPaymentChange: (String) -> Unit,
    onOpenHistory: () -> Unit,
    onBack: () -> Unit
) {
    VexaCompactSettings {
        VexaClientSettingsContent(themeMode, onThemeModeChange, defaultPayment, onDefaultPaymentChange, onOpenHistory, onBack)
    }
}

@Composable
private fun VexaClientSettingsContent(
    themeMode: VexaThemeMode, onThemeModeChange: (VexaThemeMode) -> Unit,
    defaultPayment: String, onDefaultPaymentChange: (String) -> Unit,
    onOpenHistory: () -> Unit, onBack: () -> Unit
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val preview = BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW
    var authorized by remember { mutableStateOf(!preview && !ApiClient.getAccessToken().isNullOrBlank()) }
    var showLogin by remember { mutableStateOf(false) }
    var confirmLogout by remember { mutableStateOf(false) }
    var confirmClearPlaces by remember { mutableStateOf(false) }
    var privacyMessage by remember { mutableStateOf("") }
    var sessionError by remember { mutableStateOf<String?>(null) }
    var paymentMenu by remember { mutableStateOf(false) }
    var offlineMapsOpen by remember { mutableStateOf(false) }
    var section by rememberSaveable { mutableStateOf("") }
    var locationGranted by remember { mutableStateOf(locationEnabled(context)) }
    var placesRevision by remember { mutableIntStateOf(0) }
    val home = remember(authorized, placesRevision) { VexaSavedPlaces.load(context, VexaSavedPlaces.HOME) }
    val work = remember(authorized, placesRevision) { VexaSavedPlaces.load(context, VexaSavedPlaces.WORK) }
    val draftRevision = PassengerDraftStore.discardRevision.intValue
    val draftPresent = remember(authorized, draftRevision) {
        authorized && PassengerDraftStore.key()?.let { PassengerDraftStore.load(context, it) != null } == true
    }

    // Refresh the permission indicator after returning from Android system settings.
    DisposableEffect(owner, context) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                locationGranted = locationEnabled(context)
            }
        }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer) }
    }

    if (offlineMapsOpen) {
        BackHandler { offlineMapsOpen = false }
        OfflineMapsScreen(
            mapBaseUrl = BuildConfig.VEXA_MAP_BASE_URL,
            allowDebugHttp = BuildConfig.DEBUG,
            onBack = { offlineMapsOpen = false }
        )
        return
    }

    BackHandler(section.isNotEmpty()) { section = "" }
    Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            VexaSectionHeader(section.ifEmpty { "Настройки" },
                onBack = { if (section.isEmpty()) onBack() else section = "" },
                contentDescription = "Назад к карте".takeIf { section.isEmpty() } ?: "Назад к настройкам")
            VexaInsetDivider()
            androidx.compose.runtime.key(section) {
            Column(
                modifier = Modifier.fillMaxWidth().weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 8.dp, vertical = 4.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                if (section.isEmpty()) {
                    VexaSettingsTile("Профиль и аккаунт", "Поездки · поддержка · аккаунт", Modifier.fillMaxWidth()) { section = "Профиль и аккаунт" }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        VexaSettingsTile("Оформление", "Авто · День · Ночь", Modifier.weight(1f), compact = true) { section = "Оформление" }
                        VexaSettingsTile("Оплата", "Способ оплаты", Modifier.weight(1f), compact = true) { section = "Оплата" }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        VexaSettingsTile("Карта и геопозиция", "Карта · GPS", Modifier.weight(1f), compact = true) { section = "Карта и геопозиция" }
                        VexaSettingsTile("На этом устройстве", "Дом · Работа", Modifier.weight(1f), compact = true) { section = "На этом устройстве" }
                    }
                    VexaSettingsTile("Офлайн-карты России", "Загрузка карт", Modifier.fillMaxWidth()) { offlineMapsOpen = true }
                    VexaSettingsTile("О приложении", BuildConfig.VERSION_NAME, Modifier.fillMaxWidth()) { section = "О приложении" }
                }
                if (section == "Оформление") SettingsSection(title = "") {
                    Text("Тема приложения", style = MaterialTheme.typography.titleSmall)
                    val choices = listOf(
                        VexaThemeMode.SYSTEM to "Авто",
                        VexaThemeMode.LIGHT to "День",
                        VexaThemeMode.DARK to "Ночь"
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        choices.forEach { (mode, label) ->
                            androidx.compose.material3.FilterChip(
                                selected = themeMode == mode,
                                onClick = { onThemeModeChange(mode) },
                                label = { Text(label) }
                            )
                        }
                    }
                }

                if (section == "Оплата") SettingsSection(title = "") {
                    Text("Способ оплаты по умолчанию", style = MaterialTheme.typography.titleSmall)
                    Spacer(Modifier.height(2.dp))
                    Box {
                        OutlinedButton(onClick = { paymentMenu = true }) {
                            Text("$defaultPayment  ▾")
                        }
                        DropdownMenu(
                            expanded = paymentMenu,
                            onDismissRequest = { paymentMenu = false }
                        ) {
                            VexaClientPreferences.paymentMethods.forEach { method ->
                                DropdownMenuItem(
                                    text = { Text(method) },
                                    onClick = {
                                        onDefaultPaymentChange(method)
                                        paymentMenu = false
                                    }
                                )
                            }
                        }
                    }
                    Text("Способ можно изменить при заказе.", style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }

                if (section == "Карта и геопозиция") SettingsSection(title = "") {
                    val sourceRevision = OfflineMapMode.changeCounter.intValue
                    val source = remember(sourceRevision) { OfflineMapMode.load(context) }
                    Text("Источник карты", style = MaterialTheme.typography.labelLarge)
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        OfflineMapMode.entries.forEach { item ->
                            FilterChip(selected = source == item, onClick = { OfflineMapMode.save(context, item) },
                                label = { Text(item.label) })
                        }
                    }
                    MapAppearanceSelector()
                    Button(onClick = { offlineMapsOpen = true }) {
                        Text("Офлайн-карты")
                    }

                    Text(
                        if (locationGranted) "Доступ к геопозиции разрешён"
                        else "Доступ к геопозиции не предоставлен",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Spacer(Modifier.height(2.dp))
                    OutlinedButton(
                        onClick = {
                            val intent = Intent(
                                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                Uri.parse("package:${context.packageName}")
                            )
                            context.startActivity(intent)
                        }
                    ) {
                        Text("Разрешения Android")
                    }
                }

                if (section == "На этом устройстве") SettingsSection(title = "") {
                    if (authorized) {
                        home?.let { Text("Дом · ${it.name}", style = MaterialTheme.typography.bodyMedium) }
                        work?.let { Text("Работа · ${it.name}", style = MaterialTheme.typography.bodyMedium) }
                        if (home != null || work != null) OutlinedButton(
                            onClick = { confirmClearPlaces = true }
                        ) { Text("Удалить адреса Дом и Работа") }
                        if (draftPresent) OutlinedButton(onClick = {
                            PassengerDraftStore.discard(context)
                            privacyMessage = "Черновик маршрута удалён."
                        }) { Text("Удалить черновик маршрута") }
                        if (home == null && work == null && !draftPresent) Text("Сохранённых адресов и черновика нет",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else Text("Войдите, чтобы управлять сохранёнными адресами.",
                        style = MaterialTheme.typography.bodySmall)
                    if (privacyMessage.isNotBlank()) {
                        Text(privacyMessage, style = MaterialTheme.typography.bodySmall)
                    }
                }

                if (section == "О приложении") SettingsSection(title = "") {
                    Text("VEXA Client · версия ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.bodyMedium)
                    Text("Карта: VEXA MAP / MapLibre", style = MaterialTheme.typography.bodySmall)
                }

                if (section == "Профиль и аккаунт") SettingsSection(title = "") {
                    Text(
                        if (preview) "Тестовый режим · без авторизации"
                        else if (authorized) "Вы вошли как ${ApiClient.getPassengerPhone().orEmpty()}"
                        else "Войдите, чтобы оформлять заказы и видеть их состояние.",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Spacer(Modifier.height(2.dp))
                    if (authorized) {
                        OutlinedButton(onClick = onOpenHistory, modifier = Modifier.fillMaxWidth()) {
                            Text("Мои поездки и поддержка")
                        }
                        OutlinedButton(onClick = { confirmLogout = true }, modifier = Modifier.fillMaxWidth(),
                            colors = androidx.compose.material3.ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text("Выйти из профиля") }
                    } else if (!preview) {
                        Button(onClick = { showLogin = true }, modifier = Modifier.fillMaxWidth()) { Text("Войти в профиль") }
                    }
                    sessionError?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                }

            }
            }
        }
    }

    if (confirmClearPlaces) {
        AlertDialog(
            onDismissRequest = { confirmClearPlaces = false },
            title = { Text("Удалить сохранённые адреса?") },
            text = { Text("Дом и Работа будут удалены только из этого профиля на устройстве. Поездки на сервере не затрагиваются.") },
            confirmButton = {
                TextButton(onClick = {
                    VexaSavedPlaces.clearCurrentAccount(context)
                    placesRevision++
                    privacyMessage = "Адреса удалены."
                    confirmClearPlaces = false
                }) { Text("Удалить") }
            },
            dismissButton = {
                TextButton(onClick = { confirmClearPlaces = false }) { Text("Отмена") }
            }
        )
    }
    if (!preview && showLogin) {
        PassengerAuthDialog(
            onAuthenticated = {
                authorized = true
                placesRevision++
                sessionError = null
                showLogin = false
            },
            onDismiss = { showLogin = false }
        )
    }
    if (confirmLogout) {
        AlertDialog(
            onDismissRequest = { confirmLogout = false },
            title = { Text("Выйти из VEXA?") },
            text = { Text("Сессия будет удалена с этого устройства. Созданные заказы на сервере сохранятся.") },
            confirmButton = {
                TextButton(onClick = {
                    try {
                        ApiClient.clearAccessToken()
                        authorized = false
                        sessionError = null
                    } catch (error: Exception) {
                        sessionError = "Не удалось полностью очистить сохранённую сессию. Повторите попытку."
                    } finally {
                        confirmLogout = false
                    }
                }) { Text("Выйти") }
            },
            dismissButton = {
                TextButton(onClick = { confirmLogout = false }) { Text("Отмена") }
            }
        )
    }
}

@Composable
private fun SettingsSection(title: String, content: @Composable () -> Unit) {
    Card(
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            if (title.isNotBlank()) {
                Text(title, style = MaterialTheme.typography.titleMedium,
                    fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.primary)
                Spacer(Modifier.height(4.dp))
            }
            content()
        }
    }
}
