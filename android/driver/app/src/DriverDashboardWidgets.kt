package ru.vexa.driver

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
internal fun DriverLineBadge(online: Boolean) {
    val accent = if (online) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.secondary
    val shape = RoundedCornerShape(50)
    Surface(shape = shape, color = if (online) MaterialTheme.colorScheme.tertiaryContainer else MaterialTheme.colorScheme.secondaryContainer, border = BorderStroke(1.dp, accent)) {
        Text(if (online) "● НА ЛИНИИ" else "● НЕ НА ЛИНИИ", modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
            color = accent, fontSize = 11.sp, fontWeight = FontWeight.Bold, maxLines = 1)
    }
}
@Composable
internal fun DriverMetric(title: String, value: String, modifier: Modifier = Modifier, accent: Color = MaterialTheme.colorScheme.primary) {
    Surface(modifier, shape = RoundedCornerShape(12.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 5.dp)) {
            Text(title, fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(value, fontSize = 16.sp, fontWeight = FontWeight.Bold, color = accent, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}
