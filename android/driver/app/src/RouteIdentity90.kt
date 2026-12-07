package ru.vexa.driver

internal object CameraTilt90 {
    fun clamp(value: Double): Double = if (value.isFinite()) value.coerceIn(0.0, 60.0) else 0.0
    fun changed(before: Double, after: Double): Boolean = before.isFinite() && after.isFinite() && kotlin.math.abs(before - after) >= 0.5
}

internal object RouteIdentity90 {
    fun key(orderId: String, status: String, latitude: Double, longitude: Double): String =
        "$orderId|${if (status == "in_progress") "destination" else "pickup"}|$latitude|$longitude"
    fun valid(latitude: Double, longitude: Double): Boolean = latitude in -90.0..90.0 && longitude in -180.0..180.0
    fun shouldRetain(orderId: String, active: Set<String>): Boolean = orderId.isNotBlank() && orderId in active
}
