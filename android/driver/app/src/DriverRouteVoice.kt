package ru.vexa.driver

import android.content.Context
import android.location.Location
import android.location.LocationManager
import android.media.AudioAttributes
import android.os.Bundle
import android.os.SystemClock
import android.speech.tts.TextToSpeech
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import ru.vexa.offline.NavPoint
import java.util.Locale
import kotlin.math.roundToInt

private data class VoiceOptions(val enabled: Boolean = true, val volume: Int = 80, val mode: String = "full", val reroute: Boolean = true, val arrival: Boolean = true)
private fun voicePrefs(context: Context) = context.getSharedPreferences("vexa_route_voice", Context.MODE_PRIVATE)
private fun readVoice(context: Context): VoiceOptions = voicePrefs(context).let {
    VoiceOptions(it.getBoolean("enabled", true), it.getInt("volume", 80).coerceIn(0,100), it.getString("mode", "full") ?: "full", it.getBoolean("reroute", true), it.getBoolean("arrival", true))
}
private fun saveVoice(context: Context, value: VoiceOptions) {
    voicePrefs(context).edit().putBoolean("enabled",value.enabled).putInt("volume",value.volume).putString("mode",value.mode).putBoolean("reroute",value.reroute).putBoolean("arrival",value.arrival).apply()
}
private class VoiceEngine(context: Context) {
    var ready by mutableStateOf(false)
        private set
    var status by mutableStateOf("Подключение синтезатора речи…")
        private set
    private var engine: TextToSpeech? = null
    private var closed = false
    init {
        engine = TextToSpeech(context.applicationContext) { result ->
            android.os.Handler(android.os.Looper.getMainLooper()).post {
                if (!closed) {
                    val tts = engine
                    if (result == TextToSpeech.SUCCESS && tts != null) {
                        val language = tts.setLanguage(Locale("ru", "RU"))
                        ready = language >= TextToSpeech.LANG_AVAILABLE
                        if (ready) {
                            tts.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                            tts.setSpeechRate(0.96f)
                        }
                    }
                    status = if (ready) "Русский голос готов" else "Установите русский голос в настройках синтеза речи Android"
                }
            }
        }
    }
    fun speak(text: String, volume: Int): Boolean {
        if (!ready || volume <= 0 || closed || DriverOfferAlerts.isPlaying()) return false
        val params = Bundle().apply { putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, volume / 100f) }
        return engine?.speak(text, TextToSpeech.QUEUE_FLUSH, params, "vexa-${SystemClock.elapsedRealtime()}") == TextToSpeech.SUCCESS
    }
    fun stop() { engine?.stop() }
    fun close() { closed = true; engine?.stop(); engine?.shutdown(); engine = null }
}
@Composable
private fun rememberVoiceEngine(context: Context): VoiceEngine {
    val engine = remember(context) { VoiceEngine(context) }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(engine, owner) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) engine.stop() }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer); engine.close() }
    }
    return engine
}
@Composable
internal fun DriverVoiceSettings() {
    val context = LocalContext.current
    var options by remember(context) { mutableStateOf(readVoice(context)) }
    val engine = rememberVoiceEngine(context)
    fun update(next: VoiceOptions) { options = next; saveVoice(context,next); if (!next.enabled || next.volume == 0) engine.stop() }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Text("Голосовое ведение маршрута"); Text("Повороты и предупреждения", style = MaterialTheme.typography.bodySmall) }
        Switch(checked = options.enabled, onCheckedChange = { update(options.copy(enabled = it)) })
    }
    if (options.enabled) {
        Text("Громкость навигации: ${options.volume}%")
        Slider(value = options.volume.toFloat(), onValueChange = { update(options.copy(volume = it.roundToInt())) }, valueRange = 0f..100f, steps = 19)
        listOf("full" to "Все манёвры", "important" to "Только ближайшие манёвры", "alerts" to "Только предупреждения").forEach { (key, label) ->
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                RadioButton(selected = options.mode == key, onClick = { update(options.copy(mode = key)) }); Text(label)
            }
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) { Text("Перестроение маршрута", Modifier.weight(1f)); Switch(checked = options.reroute, onCheckedChange = { update(options.copy(reroute = it)) }) }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) { Text("Прибытие к концу маршрута", Modifier.weight(1f)); Switch(checked = options.arrival, onCheckedChange = { update(options.copy(arrival = it)) }) }
        Text(engine.status, style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = { engine.speak("Через двести метров поверните направо", options.volume) }, enabled = engine.ready && options.volume > 0) { Text("Проверить голос") }
    }
}
private class VoiceGate {
    val announced = mutableSetOf<String>()
    var lastSpoken = -10_000L
    var wasRebuilding = false
    var arrived = false
}
@Composable
internal fun DriverRouteVoice(points: List<NavPoint>, fix: Location?, gpsFresh: Boolean, active: Boolean, rebuilding: Boolean, legKey: String, arrival: Boolean, hdData: HdData = HdData()) {
    val context = LocalContext.current
    val engine = rememberVoiceEngine(context)
    var options by remember(context) { mutableStateOf(readVoice(context)) }
    DisposableEffect(context) {
        val prefs = voicePrefs(context)
        val listener = android.content.SharedPreferences.OnSharedPreferenceChangeListener { _, _ -> options = readVoice(context) }
        prefs.registerOnSharedPreferenceChangeListener(listener)
        onDispose { prefs.unregisterOnSharedPreferenceChangeListener(listener) }
    }
    val owner = LocalLifecycleOwner.current
    var foreground by remember(owner) { mutableStateOf(owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) }
    DisposableEffect(owner) {
        val listener = LifecycleEventObserver { _, _ -> foreground = owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED) }
        owner.lifecycle.addObserver(listener)
        onDispose { owner.lifecycle.removeObserver(listener) }
    }
    val tracker = remember(points, legKey) { DriverGuidance(points) }
    val gate = remember(points, legKey) { VoiceGate() }
    val roadSpoken = remember(legKey) { mutableMapOf<String,Long>() }
    LaunchedEffect(points, legKey, active, rebuilding, arrival, fix, gpsFresh, options, engine.ready, foreground, hdData) {
        if (!options.enabled || !foreground || options.volume == 0 || !engine.ready) { engine.stop(); return@LaunchedEffect }
        if (arrival && options.arrival && !gate.arrived) {
            if (engine.speak("Вы достигли конца маршрута", options.volume)) gate.arrived = true
            return@LaunchedEffect
        }
        if (!active) { engine.stop(); gate.announced.clear(); gate.arrived = false; return@LaunchedEffect }
        if (rebuilding) {
            if (!gate.wasRebuilding) {
                engine.stop()
                if (options.reroute) engine.speak("Перестраиваем маршрут", options.volume)
            }
            gate.wasRebuilding = true; return@LaunchedEffect
        }
        gate.wasRebuilding = false
        if (!gpsFresh || fix == null || fix.provider != LocationManager.GPS_PROVIDER || !fix.hasAccuracy() || fix.accuracy > 25f || (SystemClock.elapsedRealtimeNanos()-fix.elapsedRealtimeNanos) !in 0L..5_000_000_000L) return@LaunchedEffect
        val sample = tracker.update(NavPoint(fix.latitude,fix.longitude),fix.accuracy.toDouble(),fix.elapsedRealtimeNanos/1_000_000L,if(fix.hasSpeed()) fix.speed.toDouble() else null,if(fix.hasBearing()) fix.bearing.toDouble() else null) ?: return@LaunchedEffect
        if (!sample.onRoute) return@LaunchedEffect
        if (sample.atDestination && options.arrival && !gate.arrived) { if (engine.speak("Вы достигли конца маршрута",options.volume)) gate.arrived = true; return@LaunchedEffect }
        // One voice engine for turns and road alerts; do not interrupt imminent turns.
        val roadPrefs = context.getSharedPreferences("vexa_road_hd", Context.MODE_PRIVATE)
        if (roadPrefs.getBoolean("sound",false) && roadPrefs.getBoolean("speech97",true) &&
            !gate.arrived && (options.mode == "alerts" || (sample.instructionMeters ?: Double.POSITIVE_INFINITY) > 45.0)) {
            val warning = nextHdAlert(context,hdData,fix,gpsFresh,points)
            val time = SystemClock.elapsedRealtime()
            if (warning != null && time - (roadSpoken[warning.obj.id] ?: -120_000L) > 90_000L && time-gate.lastSpoken >= 6000L) {
                val distance = ((warning.metres/10.0).roundToInt()*10).coerceAtLeast(10)
                if (engine.speak("Через $distance метров: ${warning.obj.label}", minOf(options.volume,roadPrefs.getInt("volume",70)))) {
                    roadSpoken[warning.obj.id] = time; gate.lastSpoken = time
                    roadSpoken.entries.removeAll { time-it.value>300_000L }
                    return@LaunchedEffect
                }
            }
        }
        if (options.mode == "alerts" || gate.arrived) return@LaunchedEffect
        val maneuver = when(sample.instruction) { "Поворот направо" -> "поверните направо"; "Поворот налево" -> "поверните налево"; "Разворот по маршруту" -> "развернитесь, если это разрешено"; else -> return@LaunchedEffect }
        val distance = sample.instructionMeters ?: return@LaunchedEffect
        val threshold = when { distance <= 45 -> 45; distance <= 200 && options.mode == "full" -> 200; distance <= 500 && options.mode == "full" -> 500; else -> return@LaunchedEffect }
        val key = "${sample.instruction}:${((sample.traveled+distance)/10).roundToInt()}:$threshold"
        val now = SystemClock.elapsedRealtime()
        if (key in gate.announced || now-gate.lastSpoken < 6000L) return@LaunchedEffect
        val meters = ((distance/10).roundToInt()*10).coerceAtLeast(10)
        if (engine.speak("Через $meters метров $maneuver",options.volume)) { gate.announced.add(key); gate.lastSpoken = now }
    }
}
