package ru.vexa.client

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive

/** Edit one endpoint at a time; typing alone never changes a confirmed route. */
@Composable
internal fun PassengerRouteEditor(pickup: AddressResult?, destination: AddressResult?,
    saved: List<Pair<String, AddressResult>>, recent: List<AddressResult>, initialDestination: Boolean,
    onApply: (AddressResult?, AddressResult?) -> Unit,
    onMap: (Boolean) -> Unit, onDismiss: () -> Unit) {
    val target = initialDestination
    val initial = if (target) destination else pickup
    val initialName = initial?.name.orEmpty()
    var input by rememberSaveable(target, initialName, stateSaver = TextFieldValue.Saver) {
        mutableStateOf(TextFieldValue(initialName, TextRange(0, initialName.length)))
    }
    val query = input.text
    var results by remember { mutableStateOf(emptyList<AddressResult>()) }
    var resultFor by remember { mutableStateOf("") }
    var retry by remember { mutableIntStateOf(0) }
    var searching by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val context = LocalContext.current
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    LaunchedEffect(query, target, retry) {
        results = emptyList()
        resultFor = ""
        error = ""
        searching = false
        if (query.trim().length < 2 || query == initialName) return@LaunchedEffect
        searching = true
        try {
            delay(300)
            val found = AddressSearch.search(context, query.trim())
            coroutineContext.ensureActive()
            results = found
            resultFor = query
            if (found.isEmpty()) error = "Адрес не найден. Уточните адрес или выберите точку на карте."
        } catch (e: CancellationException) { throw e }
        catch (_: Exception) {
            coroutineContext.ensureActive()
            resultFor = query
            error = "Поиск недоступен. Проверьте подключение или офлайн-карту."
        } finally { searching = false }
    }
    fun choose(point: AddressResult) {
        keyboard?.hide()
        if (target) onApply(pickup, point) else onApply(point, destination)
    }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
            Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().imePadding().padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(Modifier.fillMaxWidth()) {
                    Text(if (target) "Куда" else "Откуда", modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.headlineSmall)
                    TextButton(onClick = onDismiss) { Text("Закрыть") }
                }
                OutlinedTextField(value = input, onValueChange = { next ->
                    if (next.text.length <= 200) {
                        if (next.text != query) { results = emptyList(); resultFor = ""; error = "" }
                        input = next
                    }
                }, label = { Text(if (target) "Адрес назначения" else "Адрес подачи") },
                    placeholder = { Text("Введите улицу и номер дома") },
                    singleLine = true, modifier = Modifier.fillMaxWidth().focusRequester(focus),
                    shape = RoundedCornerShape(14.dp),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = {
                        keyboard?.hide()
                        if (query.trim().length >= 2 && query != initialName && !searching && results.isEmpty()) retry++
                    }),
                    trailingIcon = { if (query.isNotBlank()) TextButton(onClick = {
                        results = emptyList(); resultFor = ""; error = ""; input = TextFieldValue("")
                    }) { Text("×") } })
                LaunchedEffect(Unit) { focus.requestFocus(); delay(100); keyboard?.show() }
                PassengerYellowAddressButton("Выбрать на карте", modifier = Modifier.fillMaxWidth(),
                    onClick = { keyboard?.hide(); onMap(target) })
                if (pickup != null && destination != null) TextButton(onClick = {
                    keyboard?.hide(); onApply(destination, pickup)
                }) { Text("⇅ Поменять местами") }
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (query.isBlank() || query == initialName) {
                        initial?.let { PassengerChoiceRow("Текущий адрес", it.name) { choose(it) } }
                        saved.forEach { (name, point) -> PassengerChoiceRow(name, point.name) { choose(point) } }
                        if (recent.isNotEmpty()) Text("Недавние адреса", style = MaterialTheme.typography.titleSmall)
                        recent.forEach { point -> PassengerChoiceRow("Адрес", point.name) { choose(point) } }
                    }
                    if (searching) LinearProgressIndicator(Modifier.fillMaxWidth())
                    if (resultFor == query) {
                        results.forEach { point -> PassengerChoiceRow("Адрес", point.name) { choose(point) } }
                        if (error.isNotBlank()) {
                            Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                            TextButton(onClick = { retry++ }, enabled = !searching) { Text("Повторить поиск") }
                        }
                    }
                    if (query.isNotBlank() && query != initialName && query.trim().length < 2)
                        Text("Введите не менее двух символов", style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}
