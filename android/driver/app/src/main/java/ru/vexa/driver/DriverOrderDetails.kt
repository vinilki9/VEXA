package ru.vexa.driver

import org.json.JSONObject
import java.math.BigDecimal

internal fun driverOrderFare(order: JSONObject): String {
    val kopecks = order.optString("price_kopecks").toLongOrNull()
    val rubles = if (kopecks != null) BigDecimal.valueOf(kopecks, 2)
        else order.optString("price_rub").toBigDecimalOrNull()
    if (rubles == null || rubles.signum() < 0) return "—"
    return rubles.setScale(if (rubles.stripTrailingZeros().scale() <= 0) 0 else 2,
        java.math.RoundingMode.HALF_UP).toPlainString().replace('.', ',')
}

internal fun driverOrderRequirements(order: JSONObject): List<String> = buildList {
    if (order.optBoolean("child_seat")) add("Детское кресло")
    if (order.optBoolean("animal_transport")) add("Перевозка животного")
    order.optJSONObject("cargo")?.let { cargo ->
        if (!cargo.isNull("vehicle")) cargo.optString("vehicle").takeIf { it.isNotBlank() }?.let { add("Грузовой автомобиль · $it") }
        val loaders = cargo.optInt("loaders")
        if (loaders > 0) add("Грузчики · $loaders")
        if (!cargo.isNull("description")) cargo.optString("description").takeIf { it.isNotBlank() }?.let { add("Груз · $it") }
    }
}
