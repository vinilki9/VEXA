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

internal fun driverOrderDynamicPricing(order: JSONObject): List<String> = buildList {
    val multiplier = order.optString("dynamic_pricing_multiplier", "1").toBigDecimalOrNull()
    if (multiplier != null && multiplier > BigDecimal.ONE) {
        add("Повышающий коэффициент ×" + multiplier.stripTrailingZeros().toPlainString().replace('.', ','))
    }
    val adjustment = order.optLong("fare_dynamic_adjustment_kopecks", 0L)
    if (adjustment > 0L) {
        val amount = BigDecimal.valueOf(adjustment, 2).stripTrailingZeros().toPlainString().replace('.', ',')
        add("Надбавка к цене · $amount ₽")
    }
    val breakdown = order.optJSONObject("dynamic_pricing_breakdown")
    val approval = breakdown?.optJSONObject("approval")
    when (approval?.optString("decision_source")) {
        "automation" -> add("Коэффициент подтверждён автоматизацией")
        "dispatcher" -> add("Коэффициент подтверждён диспетчером")
    }
    val reasons = breakdown?.optJSONArray("reasons")
    if (reasons != null) {
        for (index in 0 until reasons.length()) {
            val reason = reasons.optString(index).takeIf { it.isNotBlank() }
            if (reason != null) add(reason)
        }
    }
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
