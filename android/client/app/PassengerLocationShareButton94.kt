package ru.vexa.client

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Same consent control in the draft and active-order panels. Draft never starts a service. */
@Composable
internal fun PassengerLocationShareButton94(enabled: Boolean, sharing: Boolean, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, enabled = enabled,
        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
        shape = RoundedCornerShape(14.dp),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp)) {
        Icon(Icons.Filled.MyLocation, contentDescription = null, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(6.dp))
        Text(if (sharing) "Не показывать местоположение" else "Показать водителю где Я",
            style = MaterialTheme.typography.labelLarge, maxLines = 2)
    }
}
