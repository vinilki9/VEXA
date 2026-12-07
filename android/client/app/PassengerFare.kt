package ru.vexa.client

import java.math.BigDecimal
import org.json.JSONObject

internal fun JSONObject.passengerFare(): String? {
    val kopecks = optString("price_kopecks").toLongOrNull()
    val rubles = if (kopecks != null) BigDecimal.valueOf(kopecks, 2)
        else optString("price_rub").toBigDecimalOrNull() ?: return null
    if (rubles.signum() < 0) return null
    val scale = if (rubles.stripTrailingZeros().scale() <= 0) 0 else 2
    return rubles.setScale(scale, java.math.RoundingMode.HALF_UP).toPlainString().replace('.', ',')
}
