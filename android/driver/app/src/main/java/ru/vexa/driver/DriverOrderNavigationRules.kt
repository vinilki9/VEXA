package ru.vexa.driver

internal object DriverOrderNavigationRules {
    fun target(status: String): String? = when (status) {
        "assigned", "arrived" -> "pickup"
        "in_progress" -> "destination"
        else -> null
    }
    fun confirmed(success: Boolean, accepted: Boolean, expired: Boolean, cancelled: Boolean,
                  id: String, status: String): Boolean = success && accepted && !expired && !cancelled &&
        id.isNotBlank() && status == "assigned"
    fun validFix(accuracy: Float, ageNanos: Long): Boolean =
        accuracy.isFinite() && accuracy > 0f && accuracy <= 75f && ageNanos in 0L..15_000_000_000L
}

