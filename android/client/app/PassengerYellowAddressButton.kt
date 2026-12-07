package ru.vexa.client

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

internal fun passengerMapAction98(destination: Boolean) = if (destination) "Поедем сюда" else "Поедем отсюда"

@Composable
internal fun PassengerYellowAddressButton(label: String, modifier: Modifier = Modifier,
    enabled: Boolean = true, destination: Boolean? = null, onClick: () -> Unit) {
    Button(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = if (destination == null) 48.dp else 66.dp),
        shape = RoundedCornerShape(14.dp), contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFFFCE29), contentColor = Color(0xFF20262C),
            disabledContainerColor = Color(0xFFB5A46B), disabledContentColor = Color(0xFF404040))) {
        Column(horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(3.dp)) {
            destination?.let { to ->
                Image(painter = painterResource(if (to) R.drawable.vexa_action_finish99 else R.drawable.vexa_action_pickup99),
                    contentDescription = null, modifier = Modifier.size(28.dp), alpha = if (enabled) 1f else .50f)
            }
            Text(label, fontSize = 13.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
        }
    }
}
