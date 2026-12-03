package ru.vexa.driver

internal object DriverAcceptedOrderRules {
    fun confirmed(success: Boolean, accepted: Boolean, expired: Boolean, cancelled: Boolean,
                  orderId: String, status: String, offeredOrderId: String): Boolean =
        success && accepted && !expired && !cancelled && orderId.isNotBlank() &&
            status == "assigned" && (offeredOrderId.isBlank() || orderId == offeredOrderId)
    fun target(status: String): String? = when (status) {
        "assigned", "arrived" -> "pickup"
        "in_progress", "started", "on_trip", "riding" -> "destination"
        else -> null
    }
    fun usableFix(ageMs: Long, accuracy: Float): Boolean = ageMs in 0L..15_000L && accuracy > 0f && accuracy <= 75f
}
