package ru.vexa.client

import org.json.JSONObject

/** Labels describe the saved order, rather than the editable booking form. */
internal fun passengerOrderExtras(order: JSONObject): List<String> = buildList {
    if (order.optBoolean("child_seat")) add("Детское кресло")
    if (order.optBoolean("animal_transport")) add("Перевозка животного")
    if (!order.isNull("cargo_vehicle")) {
        order.optString("cargo_vehicle").takeIf { it.isNotBlank() }?.let { add("Грузовой автомобиль · $it") }
    }
    val loaders = order.optInt("cargo_loaders")
    if (loaders > 0) add("Грузчики · $loaders")
}
