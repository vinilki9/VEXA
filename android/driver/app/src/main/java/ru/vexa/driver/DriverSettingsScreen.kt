package ru.vexa.driver

import androidx.activity.compose.BackHandler
import ru.vexa.offline.VexaInsetDivider
import ru.vexa.offline.VexaCompactSettings
import ru.vexa.offline.OfflineMapsScreen
import ru.vexa.offline.MapAppearanceSelector
import ru.vexa.offline.MapVisualSettingsPanel
import ru.vexa.offline.OfflineMapMode
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.semantics.Role
import androidx.compose.material.icons.filled.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat

private val themeNames = listOf("system" to "Авто", "light" to "День", "dark" to "Ночь")
private val soundNames = listOf("original" to "VEXA 01 — ORIGINAL", "sprint" to "VEXA 02 — SPRINT", "pulse" to "VEXA 03 — PULSE", "custom" to "Своя мелодия")
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DriverSettingsScreen(
    value: DriverPreferences.State,
    onValueChange: (DriverPreferences.State) -> Unit,
    onBack: () -> Unit,
    onLogout: () -> Unit,
    driverName: String,
    phone: String,
    cityName: String,
    vehicleDescription: String,
    branchName: String = "",
    rating: String = ""
) {
    VexaCompactSettings {
        DriverSettingsContent(value, onValueChange, onBack, onLogout, driverName, phone,
            cityName, vehicleDescription, branchName, rating)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DriverSettingsContent(
    value: DriverPreferences.State,
    onValueChange: (DriverPreferences.State) -> Unit,
    onBack: () -> Unit,
    onLogout: () -> Unit,
    driverName: String,
    phone: String,
    cityName: String,
    vehicleDescription: String,
    branchName: String,
    rating: String
) {
    var offlineMapsOpen by remember { mutableStateOf(false) }
    if (offlineMapsOpen) {
        BackHandler { offlineMapsOpen = false }
        OfflineMapsScreen(
            mapBaseUrl = BuildConfig.VEXA_MAP_BASE_URL,
            allowDebugHttp = BuildConfig.DEBUG,
            onBack = { offlineMapsOpen = false }
        )
        return
    }
    val context = LocalContext.current
    var notificationGranted by remember {
        mutableStateOf(Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)
    }
    val notificationLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        notificationGranted = granted
    }
    val locationGranted = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
    fun openAppSettings() {
        context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
            Uri.fromParts("package", context.packageName, null)))
    }
    var section by remember { mutableStateOf("") }
    val dark = value.theme == "dark" || (value.theme == "system" && isSystemInDarkTheme())
    fun goBack() {
        section = when (section) {
            "Спидометр", "Дорожные предупреждения", "Текущая улица", "Оформление карты и значки" -> "Навигация"
            "Мелодия заказа" -> "Звуки"
            "Безопасность" -> "Профиль и аккаунт"
            else -> ""
        }
    }
    val label = soundNames.firstOrNull { it.first == value.soundProfile }?.second ?: "VEXA 03 — PULSE"
    BackHandler(section.isNotEmpty()) { goBack() }
    Scaffold(contentWindowInsets = WindowInsets.safeDrawing, topBar = {
        Surface(color = MaterialTheme.colorScheme.surface) {
            Row(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)).heightIn(min = 48.dp).padding(end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { if (section.isEmpty()) onBack() else goBack() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Назад") }
                Text(section.ifEmpty { "Настройки" }, modifier = Modifier.weight(1f), fontSize = 20.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text("VEXA", color = MaterialTheme.colorScheme.primary, fontSize = 13.sp)
            }
        }
    }) { insets ->
        key(section) {
        LazyColumn(modifier = Modifier.fillMaxSize().padding(insets).consumeWindowInsets(insets).padding(horizontal = 8.dp), contentPadding = PaddingValues(top = 0.dp, bottom = 6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            if (section.isEmpty()) {
                item { BentoTile("Профиль и аккаунт", "Личные данные · документы · безопасность", Icons.Default.Person, 0xFF293C46, 0xFFA5C9DF, 20, dark, Modifier.fillMaxWidth(), false) { section = "Профиль и аккаунт" } }
                item { Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    BentoTile("Навигация", "2D / 3D · GPS · спидометр", Icons.Default.Navigation, 0xFF204B43, 0xFF85D6BB, 18, dark, Modifier.weight(1f), true) { section = "Навигация" }
                    BentoTile("Звуки", "Голос · сигналы · мелодия", Icons.Default.VolumeUp, 0xFF443650, 0xFFD0B0E8, 12, dark, Modifier.weight(1f), true) { section = "Звуки" }
                } }
                item { Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    BentoTile("Оформление", "Авто · День · Ночь", Icons.Default.Palette, 0xFF343E59, 0xFFB7C5F0, 20, dark, Modifier.weight(1f), true) { section = "Оформление" }
                    BentoTile("Геопозиция", "Smart GPS", Icons.Default.MyLocation, 0xFF4B393E, 0xFFE5B0BC, 14, dark, Modifier.weight(1f), true) { section = "Геопозиция" }
                } }
                item { BentoTile("Офлайн-карты России", "Загрузка и обновление", Icons.Default.Map, 0xFF354631, 0xFFB8D7A3, 20, dark, Modifier.fillMaxWidth(), false) { offlineMapsOpen = true } }
                item { BentoTile("О приложении", "0.3.44 · FIX75", Icons.Default.Info, 0xFF30353D, 0xFFB7C2CE, 18, dark, Modifier.fillMaxWidth(), false) { section = "О приложении" } }
                if (!(BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW)) item { BentoTile("Выйти из аккаунта", "", Icons.Default.ExitToApp, 0xFF39292E, 0xFFDC9292, 16, dark, Modifier.fillMaxWidth(), false, onLogout) }
            } else item {
                SettingsCard("") {
                    when(section) {
                        "Профиль и аккаунт" -> { DriverProfilePhotoCard(driverName = driverName, rating = rating); listOf(phone, cityName, branchName, vehicleDescription).filter { it.isNotBlank() }.forEach { Text(it) }; VexaInsetDivider(); BentoTile("Безопасность", "Разрешения", Icons.Default.Shield, 0xFF304448, 0xFF9CCCCC, 12, dark, Modifier.fillMaxWidth(), false) { section = "Безопасность" } }
                        "Дорожные предупреждения" -> DriverRoadHdSettings()
                        "Спидометр" -> DriverSpeedometerSettings()
                        "Текущая улица" -> CurrentStreetSettings()
                        "Звуки" -> { BentoTile("Мелодия заказа", label, Icons.Default.MusicNote, 0xFF59432C, 0xFFF2CB91, 24, dark, Modifier.fillMaxWidth(), false) { section = "Мелодия заказа" }; VexaInsetDivider(); DriverVoiceSettings() }
                        "Мелодия заказа" -> DriverOrderSoundSettings(value, onValueChange)
                        "Оформление" -> { Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { themeNames.forEach { (code, name) -> FilterChip(selected = value.theme == code, onClick = { onValueChange(value.copy(theme = code)) }, label = { Text(name) }) } }; MapAppearanceSelector(); DriverMarkerSelector() }
                        "Геопозиция" -> { SettingsToggle("Следовать за GPS на карте", value.followGps) { onValueChange(value.copy(followGps = it)) }; Text(if (locationGranted) "Геолокация разрешена" else "Геолокация не разрешена"); OutlinedButton(onClick = ::openAppSettings) { Text("Разрешения Android") } }
                        "Безопасность" -> { OutlinedButton(onClick = ::openAppSettings) { Text("Разрешения Android") }; if (Build.VERSION.SDK_INT >= 33 && !notificationGranted) OutlinedButton(onClick = { notificationLauncher.launch(Manifest.permission.POST_NOTIFICATIONS) }) { Text("Разрешить уведомления") } }
                        "О приложении" -> Text("Версия ${BuildConfig.VERSION_NAME} · FIX75")
                        "Оформление карты и значки" -> {
                            MapAppearanceSelector()
                            DriverMarkerSelector()
                            MapVisualSettingsPanel(driver = true)
                        }
                        "Навигация" -> {
                            // Source first: never hidden below the expanded styling controls.
                            Text("Источник карты", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            var mapSource by remember { mutableStateOf(OfflineMapMode.load(context)) }
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                OfflineMapMode.entries.forEach { option ->
                                    FilterChip(selected = mapSource == option, onClick = {
                                        mapSource = option
                                        OfflineMapMode.save(context, option)
                                    }, modifier = Modifier.weight(1f), label = { Text(option.label, fontSize = 12.sp) })
                                }
                            }
                            VexaInsetDivider()
                            Text("Навигатор по умолчанию", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            var navigator by remember { mutableStateOf(DriverNavigator.load(context)) }
                            DriverNavigator.values().forEach { option ->
                                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).selectable(selected = navigator == option, role = Role.RadioButton, onClick = { navigator = option; DriverNavigator.save(context, option) }).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    RadioButton(selected = navigator == option, onClick = null)
                                    Text(option.title, fontSize = 13.sp)
                                }
                            }
                            VexaInsetDivider()
                            Text("Качество графики", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                            var economy by remember { mutableStateOf(DriverMapQuality.isEconomy(context)) }
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                FilterChip(selected = economy, onClick = { economy = true; DriverMapQuality.save(context, true) }, modifier = Modifier.weight(1f), label = { Text("Экономичный", fontSize = 12.sp) })
                                FilterChip(selected = !economy, onClick = { economy = false; DriverMapQuality.save(context, false) }, modifier = Modifier.weight(1f), label = { Text("Максимальный", fontSize = 12.sp) })
                            }
                            VexaInsetDivider()
                            CompactSettingsLink("Оформление карты и значки", Icons.Default.Map) { section = "Оформление карты и значки" }
                            CompactSettingsLink("Спидометр", Icons.Default.Navigation) { section = "Спидометр" }
                            CompactSettingsLink("Дорожные предупреждения", Icons.Default.Info) { section = "Дорожные предупреждения" }
                            CompactSettingsLink("Текущая улица", Icons.Default.Map) { section = "Текущая улица" }
                        }
                    }
                }
            }
        }
        }
    }
}

@Composable
private fun CompactSettingsLink(title: String, icon: ImageVector, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(8.dp)) {
        Row(Modifier.heightIn(min = 48.dp).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(icon, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
            Text(title, modifier = Modifier.weight(1f), fontSize = 13.sp)
            Icon(Icons.Default.ChevronRight, null, modifier = Modifier.size(18.dp))
        }
    }
}

@Composable
private fun BentoTile(title: String, subtitle: String, icon: ImageVector, background: Long, accent: Long, radius: Int, dark: Boolean, modifier: Modifier, compact: Boolean, onClick: () -> Unit) {
    val bg = if (dark) Color(background) else androidx.compose.ui.graphics.lerp(Color.White, Color(background), .15f)
    val fg = if (dark) Color.White else Color(0xFF263238)
    val tint = if (dark) Color(accent) else Color(background)
    Card(onClick = onClick, modifier = modifier, shape = RoundedCornerShape(radius.dp), colors = CardDefaults.cardColors(containerColor = bg, contentColor = fg)) {
        if (compact) Column(Modifier.fillMaxWidth().heightIn(min = 64.dp).padding(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Icon(icon, null, tint = tint, modifier = Modifier.size(20.dp)); Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp); Text(subtitle, fontSize = 11.sp, color = fg.copy(alpha = .8f), maxLines = 2, overflow = TextOverflow.Ellipsis)
        } else Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 8.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(icon, null, tint = tint, modifier = Modifier.size(22.dp)); Column(Modifier.weight(1f)) { Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp); if (subtitle.isNotEmpty()) Text(subtitle, color = fg.copy(alpha = .8f), fontSize = 11.sp) }; Icon(Icons.Default.ChevronRight, null, tint = tint)
        }
    }
}

@Composable
internal fun DriverProfileScreen(
    driverName: String, phone: String, cityName: String,
    vehicleDescription: String, branchName: String, rating: String
) {
    LazyColumn(modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp),
        contentPadding = PaddingValues(top = 6.dp, bottom = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        item {
            SettingsCard("Профиль") {
                DriverProfilePhotoCard(driverName = driverName, rating = rating)
                if (phone.isNotBlank()) Text(phone)
                if (cityName.isNotBlank()) Text("Город: $cityName")
                if (branchName.isNotBlank()) Text("Филиал: $branchName")
                if (vehicleDescription.isNotBlank()) Text(vehicleDescription)
            }
        }
    }
}

@Composable
private fun SettingsCard(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)
    ) {
        Column(modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (title.isNotBlank()) Text(title, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary, fontSize = 13.sp)
            content()
        }
    }
}

@Composable
private fun SettingsToggle(title: String, checked: Boolean, enabled: Boolean = true, onChange: (Boolean) -> Unit) {
    Row(modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, modifier = Modifier.weight(1f), fontSize = 13.sp)
        Switch(checked = checked, onCheckedChange = onChange, enabled = enabled)
    }
}
