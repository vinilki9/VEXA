package ru.vexa.driver

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.PhotoCamera
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File

private const val MAX_PHOTO_BYTES = 128 * 1024

private fun encodeProfilePhoto(context: Context, uri: Uri): ByteArray {
    val bitmap = if (Build.VERSION.SDK_INT >= 28) {
        ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, uri)) { decoder, info, _ ->
            val w = info.size.width
            val h = info.size.height
            require(w > 0 && h > 0 && w.toLong() * h <= 120_000_000L) { "Слишком большое изображение" }
            val scale = minOf(1.0, 512.0 / maxOf(w, h))
            decoder.setTargetSize(maxOf(1, (w * scale).toInt()), maxOf(1, (h * scale).toInt()))
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        }
    } else {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        require(bounds.outWidth > 0 && bounds.outHeight > 0 && bounds.outWidth.toLong() * bounds.outHeight <= 120_000_000L)
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / sample > 1024) sample *= 2
        val options = BitmapFactory.Options().apply { inSampleSize = sample }
        val decoded = context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
            ?: error("Не удалось прочитать фото")
        val orientation = runCatching {
            context.contentResolver.openInputStream(uri)?.use { ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL) }
        }.getOrNull() ?: ExifInterface.ORIENTATION_NORMAL
        val matrix = Matrix().apply {
            when (orientation) {
                ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> setScale(-1f, 1f)
                ExifInterface.ORIENTATION_ROTATE_180 -> setRotate(180f)
                ExifInterface.ORIENTATION_FLIP_VERTICAL -> setScale(1f, -1f)
                ExifInterface.ORIENTATION_TRANSPOSE -> { setRotate(90f); postScale(-1f, 1f) }
                ExifInterface.ORIENTATION_ROTATE_90 -> setRotate(90f)
                ExifInterface.ORIENTATION_TRANSVERSE -> { setRotate(-90f); postScale(-1f, 1f) }
                ExifInterface.ORIENTATION_ROTATE_270 -> setRotate(-90f)
            }
        }
        if (matrix.isIdentity) decoded else Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true).also { if (it !== decoded) decoded.recycle() }
    }
    try {
        val scale = minOf(1.0, 512.0 / maxOf(bitmap.width, bitmap.height))
        val small = if (scale < 1.0) Bitmap.createScaledBitmap(bitmap, maxOf(1, (bitmap.width * scale).toInt()), maxOf(1, (bitmap.height * scale).toInt()), true) else bitmap
        try {
            for (quality in listOf(85, 70, 50, 30)) {
                val output = ByteArrayOutputStream()
                check(small.compress(Bitmap.CompressFormat.JPEG, quality, output))
                if (output.size() <= MAX_PHOTO_BYTES) return output.toByteArray()
            }
            error("Не удалось уменьшить фото")
        } finally { if (small !== bitmap) small.recycle() }
    } finally { bitmap.recycle() }
}

private fun decodePhotoResponse(response: org.json.JSONObject): ByteArray? {
    if (response.isNull("photo_base64")) return null
    val text = response.optString("photo_base64")
    require(text.length <= 4 * ((MAX_PHOTO_BYTES + 2) / 3))
    return Base64.decode(text, Base64.DEFAULT).also { require(it.size <= MAX_PHOTO_BYTES) }
}

@Composable
private fun ProfileAvatar(bytes: ByteArray?, modifier: Modifier = Modifier) {
    val bitmap = remember(bytes) { bytes?.let {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(it, 0, it.size, options)
        if (options.outWidth !in 1..512 || options.outHeight !in 1..512) null
        else BitmapFactory.decodeByteArray(it, 0, it.size)?.asImageBitmap()
    } }
    Box(modifier.clip(CircleShape).background(MaterialTheme.colorScheme.surfaceVariant), contentAlignment = Alignment.Center) {
        if (bitmap != null) Image(bitmap, "Фото профиля", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Icon(Icons.Default.Person, "Нет фото", Modifier.size(42.dp), tint = MaterialTheme.colorScheme.primary)
    }
}

@Composable
internal fun DriverProfilePhotoCard(driverName: String, rating: String) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val preview = BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW
    val previewFile = remember(context) { File(context.filesDir, "vexa-preview-driver-photo.jpg") }
    val cameraFile = remember(context) { File(context.cacheDir, "driver-profile-camera/capture.jpg") }
    val previewPrefs = remember(context) { context.getSharedPreferences("vexa-preview-public-profile", Context.MODE_PRIVATE) }
    var publicName by remember { mutableStateOf("") }
    var serverRating by remember { mutableStateOf("") }
    var nameDialog by remember { mutableStateOf(false) }
    var nameDraft by remember { mutableStateOf("") }
    var photo by remember { mutableStateOf<ByteArray?>(null) }
    var staged by remember { mutableStateOf<ByteArray?>(null) }
    var busy by remember { mutableStateOf(true) }
    var errorText by remember { mutableStateOf("") }
    var loaded by remember { mutableStateOf(false) }
    var removeConfirm by remember { mutableStateOf(false) }
    fun reload() {
        scope.launch {
            busy = true
            errorText = ""
            try {
                if (preview) {
                    photo = withContext(Dispatchers.IO) { previewFile.takeIf { it.isFile && it.length() <= MAX_PHOTO_BYTES }?.readBytes() }
                    publicName = previewPrefs.getString("display_name", "").orEmpty()
                } else {
                    val response = withContext(Dispatchers.IO) { DriverApiClient.getProfilePhoto() }
                    photo = decodePhotoResponse(response)
                    publicName = response.optString("display_name", "").takeUnless { it == "null" }.orEmpty()
                    serverRating = response.optString("rating", "").takeUnless { it == "null" }.orEmpty()
                }
                loaded = true
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { errorText = "Не удалось загрузить фото" }
            finally { busy = false }
        }
    }
    LaunchedEffect(Unit) { reload() }
    fun prepare(uri: Uri, fromCamera: Boolean = false) {
        scope.launch {
            busy = true
            errorText = ""
            try { staged = withContext(Dispatchers.IO) { encodeProfilePhoto(context, uri) } }
            catch (e: CancellationException) { throw e }
            catch (_: Exception) { errorText = "Не удалось прочитать изображение" }
            finally { if (fromCamera) cameraFile.delete(); busy = false }
        }
    }
    fun save(bytes: ByteArray?) {
        scope.launch {
            busy = true
            errorText = ""
            try {
                photo = withContext(Dispatchers.IO) {
                    if (preview) {
                        if (bytes == null) { if (previewFile.exists()) check(previewFile.delete()); null }
                        else {
                            val file = File(context.filesDir, "vexa-preview-driver-photo.tmp")
                            file.writeBytes(bytes)
                            java.nio.file.Files.move(file.toPath(), previewFile.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING)
                            bytes
                        }
                    } else decodePhotoResponse(DriverApiClient.updateProfilePhoto(bytes?.let { Base64.encodeToString(it, Base64.NO_WRAP) }))
                }
                loaded = true
                staged = null
                removeConfirm = false
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { errorText = "Не удалось сохранить фото. Повторите попытку." }
            finally { busy = false }
        }
    }
    fun saveName() {
        val name = nameDraft.trim().takeIf { it.isNotEmpty() }
        if (name != null && (name.length !in 2..80 || !name.any { it.isLetter() } || !name.all { it.isLetter() || it in " -'’‐‑." })) {
            errorText = "Введите имя без телефона и контактов"; return
        }
        scope.launch {
            busy = true
            errorText = ""
            try {
                publicName = withContext(Dispatchers.IO) {
                    if (preview) {
                        check(previewPrefs.edit().putString("display_name", name.orEmpty()).commit())
                        name.orEmpty()
                    } else DriverApiClient.updatePublicName(name).optString("display_name", "").takeUnless { it == "null" }.orEmpty()
                }
                nameDialog = false
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { errorText = "Не удалось сохранить имя" }
            finally { busy = false }
        }
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) prepare(uri)
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { success ->
        if (success) prepare(FileProvider.getUriForFile(context, "${context.packageName}.profilecamera", cameraFile), true)
        else cameraFile.delete()
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        ProfileAvatar(photo, Modifier.size(80.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(publicName.ifBlank { driverName }, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            val shownRating = serverRating.ifBlank { rating }
            Text(if (shownRating.isBlank() || preview) "Рейтинг: —" else "★ ${shownRating.replace('.', ',')} / 5", color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.SemiBold)
            if (preview) Text("Тестовый профиль", style = MaterialTheme.typography.labelSmall)
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = { gallery.launch("image/*") }, enabled = !busy, modifier = Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 6.dp, vertical = 4.dp)) {
            Icon(Icons.Default.PhotoLibrary, null, Modifier.size(18.dp)); Spacer(Modifier.width(4.dp)); Text("Галерея")
        }
        OutlinedButton(onClick = {
            try {
                cameraFile.parentFile?.mkdirs(); cameraFile.delete()
                camera.launch(FileProvider.getUriForFile(context, "${context.packageName}.profilecamera", cameraFile))
            } catch (_: Exception) { errorText = "Камера недоступна" }
        }, enabled = !busy, modifier = Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 6.dp, vertical = 4.dp)) {
            Icon(Icons.Default.PhotoCamera, null, Modifier.size(18.dp)); Spacer(Modifier.width(4.dp)); Text("Камера")
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        OutlinedButton(onClick = { nameDraft = publicName; errorText = ""; nameDialog = true }, enabled = !busy,
            modifier = Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp)) { Text("Имя для пассажиров") }
        if (photo != null) TextButton(onClick = { removeConfirm = true }, enabled = !busy) { Text("Удалить фото") }
    }
    if (nameDialog) AlertDialog(onDismissRequest = { if (!busy) nameDialog = false }, title = { Text("Имя для пассажиров") },
        text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(value = nameDraft, onValueChange = { if (it.length <= 80) nameDraft = it }, singleLine = true, label = { Text("Имя") }, enabled = !busy)
            Text("Имя увидит пассажир назначенной поездки. Пустое поле скрывает имя.", style = MaterialTheme.typography.bodySmall)
            if (errorText.isNotBlank()) Text(errorText, color = MaterialTheme.colorScheme.error)
        } },
        confirmButton = { Button(onClick = ::saveName, enabled = !busy) { Text("Сохранить") } },
        dismissButton = { TextButton(onClick = { nameDialog = false }, enabled = !busy) { Text("Отмена") } })
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (errorText.isNotBlank()) Text(errorText, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
    if (!loaded && !busy) TextButton(onClick = ::reload) { Text("Повторить загрузку") }
    staged?.let { candidate ->
        AlertDialog(onDismissRequest = { if (!busy) staged = null }, title = { Text("Фото профиля") },
            text = { Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                ProfileAvatar(candidate, Modifier.size(128.dp))
                Text(if (preview) "Фото останется на этом телефоне." else "Фото будет видно пассажиру во время назначенной поездки.")
                if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (errorText.isNotBlank()) Text(errorText, color = MaterialTheme.colorScheme.error)
            } },
            confirmButton = { Button(onClick = { save(candidate) }, enabled = !busy) { Text("Сохранить") } },
            dismissButton = { TextButton(onClick = { staged = null }, enabled = !busy) { Text("Отмена") } })
    }
    if (removeConfirm) AlertDialog(onDismissRequest = { if (!busy) removeConfirm = false }, title = { Text("Удалить фото?") },
        text = { Text("В профиле будет стандартный значок.") },
        confirmButton = { Button(onClick = { save(null) }, enabled = !busy) { Text("Удалить") } },
        dismissButton = { TextButton(onClick = { removeConfirm = false }, enabled = !busy) { Text("Отмена") } })
}
