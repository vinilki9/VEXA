package ru.vexa.driver

import android.content.Context
import android.net.Uri
import android.media.MediaPlayer
import android.provider.OpenableColumns
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

internal object DriverCustomSound {
    private fun prefs(context: Context) = context.getSharedPreferences("vexa_order_sound", Context.MODE_PRIVATE)
    fun file(context: Context) = File(context.filesDir, "vexa_custom_order_audio")
    fun name(context: Context) = prefs(context).getString("name", "Своя мелодия").orEmpty()
    fun repeat(context: Context) = prefs(context).getBoolean("repeat", true)
    fun setRepeat(context: Context, value: Boolean) { prefs(context).edit().putBoolean("repeat", value).apply() }
    fun import(context: Context, uri: Uri): String {
        val temp = File.createTempFile("vexa_audio_", ".tmp", context.filesDir)
        try {
            val title = context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null } ?: "Своя мелодия"
            context.contentResolver.openInputStream(uri)?.use { input -> temp.outputStream().use { out ->
                val buffer = ByteArray(16384); var total = 0L
                while (true) { val count = input.read(buffer); if (count < 0) break; total += count; require(total <= 20L * 1024 * 1024) { "Максимум 20 МБ" }; out.write(buffer, 0, count) }
            } } ?: error("Не удалось открыть файл")
            val test = MediaPlayer()
            try { test.setDataSource(temp.absolutePath); test.prepare(); require(test.duration > 0) { "Файл не содержит аудио" } } finally { test.release() }
            check(temp.renameTo(file(context))) { "Не удалось сохранить мелодию" }
            prefs(context).edit().putString("name", title).apply(); return title
        } finally { temp.delete() }
    }
}

@Composable
internal fun DriverOrderSoundSettings(value: DriverPreferences.State, onChange: (DriverPreferences.State) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val current by rememberUpdatedState(value)
    var name by remember { mutableStateOf(DriverCustomSound.name(context)) }
    var repeat by remember { mutableStateOf(DriverCustomSound.repeat(context)) }
    var message by remember { mutableStateOf("") }
    var importing by remember { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) scope.launch {
            importing = true
            val result = withContext(Dispatchers.IO) { runCatching { DriverCustomSound.import(context, uri) } }
            result.onSuccess { name = it; onChange(current.copy(soundProfile = "custom")); message = "Мелодия сохранена" }.onFailure { message = it.message ?: "Не удалось загрузить аудио" }
            importing = false
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically) { Text("Звуковые оповещения", Modifier.weight(1f)); Switch(value.alertsEnabled, { onChange(value.copy(alertsEnabled = it)) }) }
    listOf("original" to "VEXA 01 — ORIGINAL", "sprint" to "VEXA 02 — SPRINT", "pulse" to "VEXA 03 — PULSE", "custom" to "Своя мелодия").forEach { (id, label) ->
        Row(verticalAlignment = Alignment.CenterVertically) {
            RadioButton(value.soundProfile == id, { if (id == "custom" && !DriverCustomSound.file(context).exists()) picker.launch(arrayOf("audio/*")) else onChange(value.copy(soundProfile = id)) }, enabled = !importing)
            Column(Modifier.weight(1f)) { Text(label); if (id == "pulse") Text("По умолчанию", style = MaterialTheme.typography.bodySmall); if (id == "custom" && DriverCustomSound.file(context).exists()) Text(name, style = MaterialTheme.typography.bodySmall) }
            TextButton(onClick = { DriverOfferAlerts.preview(context, value.copy(soundProfile = id, alertsEnabled = true, vibrationEnabled = false)) }, enabled = id != "custom" || DriverCustomSound.file(context).exists()) { Text("▶") }
        }
    }
    OutlinedButton(onClick = { picker.launch(arrayOf("audio/*")) }, enabled = !importing) { Text(if (importing) "Импорт…" else "Выбрать аудиофайл") }
    if (message.isNotEmpty()) Text(message, style = MaterialTheme.typography.bodySmall)
    Text("Громкость сигнала: ${value.volume}%")
    Slider(value.volume.toFloat(), { onChange(value.copy(volume = it.toInt())) }, valueRange = 0f..100f, steps = 19)
    Row(verticalAlignment = Alignment.CenterVertically) { Text("Повтор каждые 4 секунды", Modifier.weight(1f)); Switch(repeat, { repeat = it; DriverCustomSound.setRepeat(context, it) }) }
    Row(verticalAlignment = Alignment.CenterVertically) { Text("Вибрация", Modifier.weight(1f)); Switch(value.vibrationEnabled, { onChange(value.copy(vibrationEnabled = it)) }) }
    OutlinedButton(onClick = { DriverOfferAlerts.preview(context, value) }, enabled = value.alertsEnabled) { Text("Проверить сигнал") }
    DisposableEffect(Unit) { onDispose { DriverOfferAlerts.stopPreview() } }
}
