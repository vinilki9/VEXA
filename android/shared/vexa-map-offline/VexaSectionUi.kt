package ru.vexa.offline

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Shared decorative icon vocabulary; labels and actions remain accessible. */
fun vexaSectionIcon(title: String): ImageVector = when (title) {
    "Профиль", "Профиль и аккаунт" -> Icons.Default.Person
    "Навигация", "Навигатор" -> Icons.Default.Navigation
    "Звуки" -> Icons.Default.VolumeUp
    "Мелодия заказа" -> Icons.Default.MusicNote
    "Оформление", "Внешний вид" -> Icons.Default.Palette
    "Геопозиция", "Карта и геопозиция" -> Icons.Default.MyLocation
    "Офлайн-карты", "Офлайн-карты России", "Оформление карты и значки" -> Icons.Default.Map
    "Редактор дорог" -> Icons.Default.Tune
    "Спидометр" -> Icons.Default.Speed
    "Дорожные предупреждения" -> Icons.Default.Warning
    "Текущая улица" -> Icons.Default.Signpost
    "Безопасность" -> Icons.Default.Shield
    "Оплата", "Деньги" -> Icons.Default.AccountBalanceWallet
    "На этом устройстве" -> Icons.Default.Bookmark
    "Смена" -> Icons.Default.AccessTime
    "Заказы" -> Icons.Default.List
    "Вход в аккаунт" -> Icons.Default.DirectionsCar
    "Вход в профиль" -> Icons.Default.Person
    "О приложении" -> Icons.Default.Info
    "Выйти из аккаунта" -> Icons.Default.ExitToApp
    else -> Icons.Default.Settings
}

@Composable
fun VexaSectionBadge(icon: ImageVector, modifier: Modifier = Modifier, size: Dp = 34.dp, danger: Boolean = false) {
    val colors = MaterialTheme.colorScheme
    val tint = if (danger) colors.error else colors.primary
    Box(modifier.size(size).background(tint.copy(alpha = .12f), RoundedCornerShape(size * .30f))) {
        Icon(icon, contentDescription = null, tint = tint,
            modifier = Modifier.align(Alignment.Center).size(size * .56f))
        if (!danger) Box(Modifier.align(Alignment.TopEnd).padding(size * .12f)
            .size((size * .14f).coerceAtLeast(3.dp)).background(colors.secondary, CircleShape))
    }
}

@Composable
fun VexaSectionHeader(title: String, onBack: () -> Unit, modifier: Modifier = Modifier,
                      contentDescription: String = "Назад") {
    Surface(color = MaterialTheme.colorScheme.surface) {
        Row(modifier.fillMaxWidth().heightIn(min = 52.dp).padding(end = 10.dp),
            verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = contentDescription) }
            Text(title, modifier = Modifier.weight(1f), style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.width(6.dp))
            VexaSectionBadge(vexaSectionIcon(title))
        }
    }
}

@Composable
fun VexaSettingsTile(title: String, subtitle: String, modifier: Modifier = Modifier,
                     compact: Boolean = false, icon: ImageVector = vexaSectionIcon(title), onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val danger = title == "Выйти из аккаунта"
    Card(onClick = onClick, modifier = modifier, shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = colors.surfaceVariant, contentColor = colors.onSurface)) {
        if (compact) Column(Modifier.fillMaxWidth().heightIn(min = 86.dp).padding(horizontal = 10.dp, vertical = 7.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp)) {
            VexaSectionBadge(icon, size = 25.dp, danger = danger)
            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = 16.sp)
            if (subtitle.isNotBlank()) Text(subtitle, fontSize = 11.sp, lineHeight = 14.sp, color = colors.onSurfaceVariant)
        } else Row(Modifier.fillMaxWidth().heightIn(min = 58.dp).padding(horizontal = 10.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            VexaSectionBadge(icon, size = 32.dp, danger = danger)
            Column(Modifier.weight(1f)) {
                Text(title, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = 17.sp)
                if (subtitle.isNotBlank()) Text(subtitle, color = colors.onSurfaceVariant, fontSize = 11.sp, lineHeight = 14.sp)
            }
            Icon(Icons.Default.ChevronRight, null, tint = if (danger) colors.error else colors.primary, modifier = Modifier.size(18.dp))
        }
    }
}
