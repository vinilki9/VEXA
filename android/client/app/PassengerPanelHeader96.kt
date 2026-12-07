package ru.vexa.client

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.AtomicFile
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.DirectionsCar
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest

/** Optional private, device-local photo. Never uploaded or reused for another account. */
@Composable
internal fun PassengerPanelHeader96(owner: String?, name: String, modifier: Modifier = Modifier) {
    key(owner) {
        val context = LocalContext.current
        val scope = rememberCoroutineScope()
        val file = remember(owner) { owner?.let { value ->
            val hash = MessageDigest.getInstance("SHA-256").digest(value.toByteArray()).joinToString("") { "%02x".format(it.toInt() and 255) }
            File(context.noBackupFilesDir,"vexa_avatar96_$hash.png")
        } }
        var photo by remember(file) { mutableStateOf<Bitmap?>(null) }
        var menu by remember { mutableStateOf(false) }
        var error by remember { mutableStateOf(false) }
        LaunchedEffect(file) { photo=withContext(Dispatchers.IO) { file?.let { runCatching { AtomicFile(it).openRead().use { input -> BitmapFactory.decodeStream(input) } }.getOrNull() } } }
        val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
            if(uri!=null && file!=null) scope.launch {
                val result=withContext(Dispatchers.IO) {
                    runCatching {
                        val options=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                        context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it,null,options) }
                        require(options.outWidth>0 && options.outHeight>0)
                        var sample=1
                        while(maxOf(options.outWidth,options.outHeight)/sample>512) sample*=2
                        val decoded=context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it,null,BitmapFactory.Options().apply { inSampleSize=sample }) } ?: throw IllegalArgumentException("Image unavailable")
                        val size=minOf(decoded.width,decoded.height)
                        val cropped=Bitmap.createBitmap(decoded,(decoded.width-size)/2,(decoded.height-size)/2,size,size)
                        val thumbnail=Bitmap.createScaledBitmap(cropped,256,256,true)
                        val atomic=AtomicFile(file); val output=atomic.startWrite()
                        try { check(thumbnail.compress(Bitmap.CompressFormat.PNG,100,output)); atomic.finishWrite(output) }
                        catch(t:Throwable) { atomic.failWrite(output); throw t }
                        thumbnail
                    }.getOrNull()
                }
                photo=result ?: photo; error=result==null
            }
        }
        Row(modifier.fillMaxWidth(), verticalAlignment=Alignment.CenterVertically, horizontalArrangement=Arrangement.spacedBy(9.dp)) {
            Box {
                Surface(onClick={menu=true},enabled=file!=null,modifier=Modifier.size(48.dp),shape=CircleShape,color=Color(0xFF163C40),border=BorderStroke(1.5.dp,Color(0xFF24D5C2))) {
                    Box(contentAlignment=Alignment.Center) {
                        val image=photo
                        if(image!=null) Image(image.asImageBitmap(),"Фото пользователя",Modifier.fillMaxSize().clip(CircleShape),contentScale=ContentScale.Crop)
                        else Icon(Icons.Default.Person,"Добавить фото пользователя",Modifier.size(29.dp),tint=Color(0xFF24D5C2))
                    }
                }
                DropdownMenu(expanded=menu,onDismissRequest={menu=false}) {
                    DropdownMenuItem(text={Text("Выбрать фото")},onClick={menu=false;picker.launch("image/*")})
                    if(photo!=null) DropdownMenuItem(text={Text("Удалить фото")},onClick={menu=false;file?.let { AtomicFile(it).delete() };photo=null})
                }
            }
            Column(Modifier.weight(1f)) {
                Row {
                    Text("V",fontSize=20.sp,fontStyle=FontStyle.Italic,fontWeight=FontWeight.Black,color=Color(0xFF24D5C2))
                    Text("EXA",fontSize=20.sp,fontStyle=FontStyle.Italic,fontWeight=FontWeight.Black,color=Color.White)
                }
                Text(if(error) "Не удалось открыть фото" else if(name.isBlank()) "Заказ и маршрут" else "Заказ и маршрут · ${name.trim()}",fontSize=11.sp,color=Color(0xFF24D5C2),maxLines=1,overflow=TextOverflow.Ellipsis)
            }
            Icon(Icons.Default.DirectionsCar,null,Modifier.size(28.dp),tint=Color(0xFF24D5C2))
        }
    }
}
