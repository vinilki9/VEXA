package ru.vexa.client

/** Keep the existing Backend comment contract while making the entrance explicit in Client. */
internal fun pickupInstructions(entrance: String, comment: String): String {
    val entranceLabel = entrance.trim().take(12)
        .filter { it.isLetterOrDigit() || it == ' ' || it == '/' || it == '-' }
        .takeIf { it.isNotBlank() }?.let { "Подъезд $it" }
    val commentLimit = 500 - (entranceLabel?.length ?: 0) - (if (entranceLabel == null) 0 else 3)
    return listOfNotNull(entranceLabel, comment.trim().take(commentLimit).takeIf { it.isNotBlank() })
        .joinToString(" · ")
}

internal fun entranceFromInstructions(value: String): String =
    Regex("^Подъезд\\s+([\\p{L}\\p{N}/-]{1,12})(?:\\s*·|$)", RegexOption.IGNORE_CASE)
        .find(value.trim())?.groupValues?.get(1).orEmpty()
