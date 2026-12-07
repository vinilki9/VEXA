package ru.vexa.offline

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CloudDownload
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Map
import androidx.compose.ui.graphics.Color
import java.io.File
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.withContext
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts

/** Shared UI for both VEXA Client and VEXA Driver. Raster or vector MBTiles; routing data remains a separate optional index. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OfflineMapsScreen(mapBaseUrl: String, allowDebugHttp: Boolean, onBack: () -> Unit) {
    val compact = LocalVexaCompactSettings.current
    val context = LocalContext.current
    val repo = remember(mapBaseUrl, allowDebugHttp) {
        OfflineMapsRepository(context, mapBaseUrl, allowDebugHttp)
    }
    val scope = rememberCoroutineScope()
    val offlineSource = remember(context) { OfflineMbtilesServer(context) }
    val navigation = remember(context) { OfflineNavigation(context) }
    val importer = remember(context) { OfflineMapFileImporter(context) }
    var importRegionId by remember { mutableStateOf("central") }
    var regionMenuOpen by remember { mutableStateOf(false) }
    var importedBytes by remember { mutableLongStateOf(0L) }
    var addressRegions by remember { mutableStateOf<Set<String>>(emptySet()) }
    var routeRegions by remember { mutableStateOf<Set<String>>(emptySet()) }
    var renderableRegions by remember { mutableStateOf<Set<String>>(emptySet()) }
    var rows by remember { mutableStateOf<List<OfflineRegion>>(emptyList()) }
    var status by remember { mutableStateOf("Чтение установленных карт...") }
    var isBusy by remember { mutableStateOf(false) }
    var activeRegion by remember { mutableStateOf<String?>(null) }
    var activeJob by remember { mutableStateOf<Job?>(null) }
    var progressBytes by remember { mutableLongStateOf(0L) }
    var progressTotal by remember { mutableLongStateOf(0L) }
    var progressPhase by remember { mutableStateOf("Загрузка") }
    var installedSizes by remember { mutableStateOf<Map<String, Long>>(emptyMap()) }
    val accent = Color(0xFF00AFA7)
    var toDelete by remember { mutableStateOf<String?>(null) }

    suspend fun reload() {
        rows = repo.localCatalog()
        installedSizes = withContext(Dispatchers.IO) {
            OfflineMapRules.districts.keys.associateWith { id ->
                File(context.filesDir, "vexa-map/offline/$id.mbtiles").length()
            }
        }
        navigation.status().let { addressRegions = it.addressRegions; routeRegions = it.routingRegions }
        renderableRegions = withContext(Dispatchers.IO) {
            offlineSource.refresh()
            offlineSource.renderableRegionIds()
        }
        try {
            rows = repo.refreshCatalog()
            status = if (rows.any { it.available }) "Каталог обновлён" else "Сервер пока не опубликовал карты округов"
        } catch (error: Exception) {
            status = "Нет связи с каталогом: ${error.message ?: "ошибка"}. Установленные пакеты доступны."
        }
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null && !isBusy && activeRegion == null) {
            val region = importRegionId
            activeJob = scope.launch {
                isBusy = true
                status = "Импорт файла MBTiles..."
                importedBytes = 0L
                try {
                    val result = importer.install(region, uri) { bytes -> importedBytes = bytes }
                    OfflineMapMode.selectRegion(context, region)
                    status = "Карта установлена: ${result.format.uppercase()}, ${OfflineMapRules.formatBytes(result.sizeBytes)}. " +
                        "Откройте навигатор — выбран офлайн-режим."
                } catch (error: Exception) {
                    status = "Ошибка импорта: ${error.message}"
                } finally {
                    isBusy = false
                    activeJob = null
                    val resultMessage = status
                    reload()
                    status = resultMessage
                }
            }
        }
    }
    LaunchedEffect(repo) { reload() }
    DisposableEffect(repo) {
        onDispose { activeJob?.cancel() } // .part remains for resume on next visit
    }

    Scaffold(contentWindowInsets = WindowInsets.safeDrawing, topBar = {
        if (compact) Surface(color = MaterialTheme.colorScheme.surface) {
            Row(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)).heightIn(min = 48.dp).padding(end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { activeJob?.cancel(); onBack() }) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Назад к настройкам")
                }
                Text("Офлайн-карты", modifier = Modifier.weight(1f), fontWeight = FontWeight.SemiBold, fontSize = 20.sp)
                VexaSectionBadge(vexaSectionIcon("Офлайн-карты"))
            }
        } else TopAppBar(title = { Text("Офлайн-карты", fontWeight = FontWeight.SemiBold) }, actions = {
            VexaSectionBadge(vexaSectionIcon("Офлайн-карты"), modifier = Modifier.padding(end = 8.dp))
        }, navigationIcon = {
            IconButton(onClick = { activeJob?.cancel(); onBack() }) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Назад к настройкам")
            }
        })
    }) { padding ->
        LazyColumn(modifier = Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).padding(horizontal = if (compact) 8.dp else 16.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp), contentPadding = PaddingValues(bottom = if (compact) 8.dp else 16.dp)) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(if (compact) 2.dp else 6.dp)) {
            Text("Карты доступны без интернета", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text("Установлено: ${rows.count { it.installed }} · ${OfflineMapRules.formatBytes(rows.filter { it.installed }.sumOf { installedSizes[it.id] ?: 0L })}",
                style = MaterialTheme.typography.bodySmall, color = accent)
            Text("Растровые PNG/JPEG/WebP и подготовленные векторные PBF работают без интернета. Поиск и маршруты требуют навигационного индекса VEXA v1.", style = MaterialTheme.typography.bodySmall)
            Text("Офлайн-маршруты экспериментальные: запреты поворотов могут быть неполными. Соблюдайте дорожные знаки.", style = MaterialTheme.typography.bodySmall)
            Box {
                Button(enabled = !isBusy && activeRegion == null, onClick = { regionMenuOpen = true }) {
                    Text("Импортировать офлайн-карту")
                }
                DropdownMenu(expanded = regionMenuOpen, onDismissRequest = { regionMenuOpen = false }) {
                    OfflineMapRules.districts.forEach { (id, title) ->
                        DropdownMenuItem(text = { Text(title) }, onClick = {
                            importRegionId = id
                            regionMenuOpen = false
                            filePicker.launch(arrayOf("*/*"))
                        })
                    }
                }
            }
            if (compact) {
                var mapStyleExpanded by remember { mutableStateOf(false) }
                OutlinedButton(onClick = { mapStyleExpanded = !mapStyleExpanded }, modifier = Modifier.fillMaxWidth()) {
                    Text(if (mapStyleExpanded) "Скрыть оформление карты" else "Оформление карты и значки")
                }
                if (mapStyleExpanded) {
                    MapAppearanceSelector()
                    MapVisualSettingsPanel()
                }
            } else {
                MapAppearanceSelector()
                MapVisualSettingsPanel()
            }
            if (isBusy && importedBytes > 0) Text("Скопировано: ${OfflineMapRules.formatBytes(importedBytes)}",
                style = MaterialTheme.typography.bodySmall)
            Text(status, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedButton(onClick = {
                if (!isBusy) scope.launch { isBusy = true; try { reload() } finally { isBusy = false } }
            }, enabled = !isBusy && activeRegion == null) { Text("Обновить каталог") }
                }
            }
                val groups = listOf(
                    "Загруженные" to rows.filter { it.installed },
                    "Загрузки" to rows.filter { !it.installed && (it.id == activeRegion || it.partialBytes > 0) },
                    "Доступные регионы" to rows.filter { !it.installed && it.id != activeRegion && it.partialBytes == 0L }
                )
                groups.forEach { (heading, regions) ->
                    if (regions.isNotEmpty()) item(key = "section-$heading") {
                        VexaInsetDivider(Modifier.padding(top = if (compact) 4.dp else 10.dp))
                        Text(heading, modifier = Modifier.padding(top = if (compact) 6.dp else 18.dp, bottom = if (compact) 2.dp else 6.dp),
                            style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    items(regions, key = { it.id }) { region ->
                        var actionsOpen by remember(region.id) { mutableStateOf(false) }
                        Row(Modifier.fillMaxWidth().padding(vertical = if (compact) 4.dp else 10.dp),
                            horizontalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 12.dp), verticalAlignment = Alignment.Top) {
                            Icon(when {
                                region.installed -> Icons.Filled.CheckCircle
                                region.downloadable -> Icons.Filled.CloudDownload
                                else -> Icons.Filled.Map
                            }, contentDescription = null, tint = if (region.installed || region.downloadable) accent else MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(top = 3.dp).size(if (compact) 20.dp else 25.dp))
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(region.title, style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.SemiBold)
                            if (region.installed) Text(OfflineMapRules.formatBytes(installedSizes[region.id] ?: 0L),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            if (region.installed) Text(
                                "Адреса: ${if (region.id in addressRegions) "есть" else "нет"} · " +
                                "Дороги: ${if (region.id in routeRegions) "есть" else "нет"}",
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                style = MaterialTheme.typography.bodySmall)
                            Text(when {
                                region.updateAvailable -> "Обновление ${region.version ?: ""} · ${OfflineMapRules.formatBytes(region.bytes)}"
                                region.installed -> "Установлена · ${region.installedVersion}"
                                region.available -> "Доступна версия ${region.version} · ${OfflineMapRules.formatBytes(region.bytes)}"
                                else -> "Пока недоступен для скачивания"
                            }, style = MaterialTheme.typography.bodySmall)
                            if (region.partialBytes > 0 && !region.installed) {
                                Text("Есть частичная загрузка: ${OfflineMapRules.formatBytes(region.partialBytes)}",
                                    style = MaterialTheme.typography.bodySmall)
                            }
                            if (activeRegion == region.id && progressTotal > 0) {
                                LinearProgressIndicator(color = accent, progress = { (progressBytes.toFloat() / progressTotal.toFloat()).coerceIn(0f,1f) },
                                    modifier = Modifier.fillMaxWidth())
                                Text("$progressPhase · ${(100.0 * progressBytes / progressTotal).toInt().coerceIn(0,100)}% · ${OfflineMapRules.formatBytes(progressBytes)} / ${OfflineMapRules.formatBytes(progressTotal)}",
                                    style = MaterialTheme.typography.bodySmall)
                            }
                            if (activeRegion == region.id && progressTotal <= 0) LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = accent)
                            Column(verticalArrangement = Arrangement.spacedBy(0.dp)) {
                                if (activeRegion == region.id) {
                                    TextButton(onClick = { activeJob?.cancel() }) { Text("Пауза") }
                                } else if (region.downloadable && (!region.installed || region.updateAvailable)) {
                                    TextButton(colors = ButtonDefaults.textButtonColors(contentColor = accent), enabled = activeRegion == null && !isBusy, onClick = {
                                        status = "Загрузка округа: ${region.title}"
                                        activeRegion = region.id
                                        progressBytes = region.partialBytes
                                        progressTotal = region.bytes
                                        progressPhase = "Загрузка"
                                        activeJob = scope.launch {
                                            var lastProgressMs = 0L
                                            try {
                                                repo.download(region.id) { sent, total, phase ->
                                                    val now = SystemClock.elapsedRealtime()
                                                    if (now - lastProgressMs >= 250L || phase != progressPhase || sent == total) {
                                                        lastProgressMs = now
                                                        withContext(Dispatchers.Main) {
                                                            progressBytes = sent
                                                            progressTotal = total
                                                            progressPhase = phase
                                                        }
                                                    }
                                                }
                                                status = "Пакет ${region.title} загружен и проверен"
                                            } catch (cancel: kotlinx.coroutines.CancellationException) {
                                                status = "Загрузка приостановлена — можно продолжить позже"
                                                throw cancel
                                            } catch (error: Exception) {
                                                status = "Ошибка загрузки ${region.title}: ${error.message}"
                                            } finally {
                                                activeRegion = null
                                                activeJob = null
                                                withContext(NonCancellable) {
                                                    val installed = repo.localCatalog().associateBy { it.id }
                                                    installedSizes = withContext(Dispatchers.IO) {
                                                        OfflineMapRules.districts.keys.associateWith { id -> File(context.filesDir, "vexa-map/offline/$id.mbtiles").length() }
                                                    }
                                                    navigation.status().let { addressRegions = it.addressRegions; routeRegions = it.routingRegions }
                                                    // Preserve the last remote catalog when a transfer is paused offline.
                                                    renderableRegions = withContext(Dispatchers.IO) {
                                                        offlineSource.refresh()
                                                        offlineSource.renderableRegionIds()
                                                    }
                                                    rows = rows.map { current ->
                                                        val disk = installed[current.id]
                                                        current.copy(
                                                            installedVersion = disk?.installedVersion,
                                                            installedSha = disk?.installedSha,
                                                            partialBytes = disk?.partialBytes ?: 0L
                                                        )
                                                    }
                                                }
                                            }
                                        }
                                    }) { Text(when {
                                        region.updateAvailable -> "Обновить"
                                        region.partialBytes > 0 -> "Продолжить"
                                        else -> "Загрузить (${OfflineMapRules.formatBytes(region.bytes)})"
                                    }) }
                                }
                                if (region.installed && region.id in renderableRegions) {
                                    TextButton(colors = ButtonDefaults.textButtonColors(contentColor = accent), enabled = activeRegion == null && !isBusy, onClick = {
                                        OfflineMapMode.selectRegion(context, region.id)
                                        status = "Выбран округ ${region.title}. Вернитесь на главную карту."
                                    }) { Text("Показать на карте") }
                                }
                            }
                            if (region.installed && region.id !in renderableRegions) {
                                Text("Этот пакет несовместим с локальным отображением. Для PBF нужна metadata.json.vector_layers и хотя бы слой дорог.",
                                    style = MaterialTheme.typography.bodySmall)
                            }
                            if (region.available && !region.downloadable && !region.installed) {
                                Text("Скачивание отключено администратором сервера", style = MaterialTheme.typography.bodySmall)
                            }
                            }
                            if (region.installed || region.partialBytes > 0) Box {
                                IconButton(enabled = activeRegion == null && !isBusy, onClick = { actionsOpen = true }) {
                                    Icon(Icons.Filled.MoreVert, contentDescription = "Действия с картой")
                                }
                                DropdownMenu(expanded = actionsOpen, onDismissRequest = { actionsOpen = false }) {
                                    if (region.installed) DropdownMenuItem(text = { Text("Проверить целостность") }, onClick = {
                                        actionsOpen = false
                                        scope.launch {
                                            isBusy = true
                                            try {
                                                status = if (repo.verifyInstalled(region.id)) "SHA-256 ${region.title}: совпадает" else "SHA-256 ${region.title}: пакет повреждён"
                                            } catch (error: Exception) { status = "Ошибка проверки: ${error.message}" }
                                            finally { isBusy = false }
                                        }
                                    })
                                    DropdownMenuItem(text = { Text("Удалить") }, onClick = { actionsOpen = false; toDelete = region.id })
                                }
                            }
                        }
                        VexaInsetDivider()
                    }
                }
        }
    }
    toDelete?.let { id ->
        AlertDialog(onDismissRequest = { toDelete = null },
            title = { Text("Удалить пакет карты?") },
            text = { Text("Файлы выбранного округа будут удалены только с этого телефона.") },
            confirmButton = { TextButton(onClick = {
                toDelete = null
                scope.launch {
                    isBusy = true
                    try { repo.delete(id); reload() }
                    finally { isBusy = false }
                }
            }) { Text("Удалить") } },
            dismissButton = { TextButton(onClick = { toDelete = null }) { Text("Отмена") } })
    }
}
