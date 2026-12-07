package ru.vexa.driver

import ru.vexa.offline.VexaSettingsSlider

import android.content.Context
import android.content.SharedPreferences
import android.media.AudioManager
import android.media.ToneGenerator
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.BorderStroke
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

internal data class SpeedometerConfig(val size:Int=82,val digits:Int=40,val weight:Int=900,val opacity:Int=100,val shape:String="rounded",val left:Boolean=true,val showLimit:Boolean=true,val sound:Boolean=false,val threshold:Int=20)
private fun speedPrefs(c:Context)=c.getSharedPreferences("vexa_speedometer",Context.MODE_PRIVATE)
private fun readSpeed(p:SharedPreferences)=SpeedometerConfig(p.getInt("size",82).coerceIn(72,120),p.getInt("digits",40).coerceIn(30,60),p.getInt("weight",900).takeIf{it in listOf(400,700,900)}?:900,p.getInt("opacity",100).coerceIn(30,100),p.getString("shape","rounded")?:"rounded",p.getBoolean("left",true),p.getBoolean("limit",true),p.getBoolean("sound",false),p.getInt("threshold",20).takeIf{it in listOf(5,10,15,20)}?:20)
private fun saveSpeed(p:SharedPreferences,s:SpeedometerConfig){p.edit().putInt("size",s.size).putInt("digits",s.digits).putInt("weight",s.weight).putInt("opacity",s.opacity).putString("shape",s.shape).putBoolean("left",s.left).putBoolean("limit",s.showLimit).putBoolean("sound",s.sound).putInt("threshold",s.threshold).apply()}
@Composable internal fun rememberSpeedometerConfig():SpeedometerConfig {
    val c=LocalContext.current;val p=remember(c){speedPrefs(c)}
    var s by remember(p) {
        if (!p.getBoolean("compact84Migrated", false)) {
            val update = p.edit()
            if (p.getInt("size", 112) == 112) update.putInt("size", 82)
            if (p.getInt("digits", 56) == 56) update.putInt("digits", 40)
            update.putBoolean("compact84Migrated", true).apply()
        }
        mutableStateOf(readSpeed(p))
    }
    DisposableEffect(p){val l=SharedPreferences.OnSharedPreferenceChangeListener{_,_->s=readSpeed(p)};p.registerOnSharedPreferenceChangeListener(l);s=readSpeed(p);onDispose{p.unregisterOnSharedPreferenceChangeListener(l)}}
    return s
}
@Composable internal fun SpeedometerFace(s:SpeedometerConfig,speed:Int?,limit:Int?,over:Boolean,modifier:Modifier=Modifier){
    val warning=speed!=null && limit!=null && speed>limit
    Column(modifier,horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(4.dp)){
        Surface(modifier=Modifier.size(s.size.dp),shape=when(s.shape){"circle"->CircleShape;"square"->RoundedCornerShape(4.dp);else->RoundedCornerShape(22.dp)},color=(if(over)Color(0xFFA32E2E) else if(warning)Color(0xFF59482D) else Color(0xFF25332F)).copy(alpha=s.opacity/100f)){
            BoxWithConstraints(contentAlignment=Alignment.Center){
                val fit=minOf(s.digits.toFloat(),maxWidth.value*if((speed?:0)>=100)0.43f else 0.65f)
                Column(horizontalAlignment=Alignment.CenterHorizontally){Text(speed?.toString()?:"—",color=Color.White,fontSize=fit.sp,lineHeight=(fit*1.05f).sp,fontWeight=FontWeight(s.weight),maxLines=1,softWrap=false);Text("км/ч",color=Color.White,fontSize=14.sp,maxLines=1)}
            }
        }
        if(s.showLimit && limit!=null) Surface(modifier=Modifier.size(44.dp),shape=CircleShape,color=Color.White,border=BorderStroke(4.dp,Color(0xFFD43B35))){Box(contentAlignment=Alignment.Center){Text(limit.toString(),color=Color.Black,fontSize=if(limit>=100)16.sp else 21.sp,fontWeight=FontWeight.Bold)}}
    }
}
@Composable internal fun SpeedometerAlertSound(over:Boolean,enabled:Boolean){
    LaunchedEffect(over,enabled){if(over && enabled && !DriverOfferAlerts.isPlaying()){val tone=runCatching{ToneGenerator(AudioManager.STREAM_MUSIC,70)}.getOrNull();if(tone!=null)try{tone.startTone(ToneGenerator.TONE_PROP_BEEP2,300);delay(400)}finally{tone.release()}}}
}
@Composable internal fun DriverSpeedometerSettings(){
    val c=LocalContext.current;val p=remember(c){speedPrefs(c)};val s=rememberSpeedometerConfig()
    fun change(v:SpeedometerConfig)=saveSpeed(p,v)
    Box(Modifier.fillMaxWidth().padding(4.dp),contentAlignment=if(s.left)Alignment.CenterStart else Alignment.CenterEnd){SpeedometerFace(s,58,60,false)}
    Text("Предварительный просмотр")
    Text("Размер блока: ${s.size} dp");VexaSettingsSlider(s.size.toFloat(),{change(s.copy(size=it.roundToInt()))},valueRange=72f..120f,steps=11)
    Text("Размер цифр: ${s.digits} sp");VexaSettingsSlider(s.digits.toFloat(),{change(s.copy(digits=it.roundToInt()))},valueRange=30f..60f,steps=14)
    Text("Жирность цифр");Row(horizontalArrangement=Arrangement.spacedBy(2.dp)){listOf(400 to "Обычные",700 to "Жирные",900 to "Макс.").forEach{(v,t)->FilterChip(s.weight==v,{change(s.copy(weight=v))},{Text(t)})}}
    Text("Фон: ${s.opacity}%");VexaSettingsSlider(s.opacity.toFloat(),{change(s.copy(opacity=it.roundToInt()))},valueRange=30f..100f,steps=13)
    Text("Форма");Row(horizontalArrangement=Arrangement.spacedBy(2.dp)){listOf("circle" to "Круг","rounded" to "Мягкая","square" to "Квадрат").forEach{(v,t)->FilterChip(s.shape==v,{change(s.copy(shape=v))},{Text(t)})}}
    Text("Расположение");Row(horizontalArrangement=Arrangement.spacedBy(2.dp)){FilterChip(s.left,{change(s.copy(left=true))},{Text("Слева")});FilterChip(!s.left,{change(s.copy(left=false))},{Text("Справа")})}
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text("Показывать лимит",Modifier.weight(1f));Switch(s.showLimit,{change(s.copy(showLimit=it))})}
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp),verticalAlignment=Alignment.CenterVertically){Text("Звук при превышении",Modifier.weight(1f));Switch(s.sound,{change(s.copy(sound=it))})}
    Text("Порог уведомления, км/ч");Row(horizontalArrangement=Arrangement.spacedBy(2.dp)){listOf(5,10,15,20).forEach{v->FilterChip(s.threshold==v,{change(s.copy(threshold=v))},{Text("+$v")})}}
    Text("Порог уведомления не является разрешённым превышением. Размер цифр автоматически ограничивается шириной блока.",style=MaterialTheme.typography.bodySmall)
    OutlinedButton(onClick={change(SpeedometerConfig())},modifier=Modifier.fillMaxWidth()){Text("Восстановить настройки")}
}
