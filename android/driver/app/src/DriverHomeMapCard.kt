package ru.vexa.driver

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import org.json.JSONObject

@Composable
internal fun DriverHomeMapCard(cityName: String, followGps: Boolean, activeOrder: JSONObject?, modifier: Modifier = Modifier, onGuidanceChanged: (Boolean) -> Unit = {}, ordersConfirmed: Boolean = true) {
    DriverMap(autoCenter = followGps, modifier = modifier, activeOrder = activeOrder, onGuidanceChanged = onGuidanceChanged, ordersConfirmed = ordersConfirmed)
}
