package ru.vexa.driver

/** Main-thread owned set of still-live offer IDs; transient empty polls cannot re-alert. */
internal class DriverOfferSeen95 {
    private val deadlines = mutableMapOf<String, Long>()
    fun mark(id: String, deadline: Long, now: Long): Boolean {
        deadlines.entries.removeAll { it.value <= now }
        if (id.isBlank() || deadline <= now) return false
        val first = !deadlines.containsKey(id)
        deadlines[id] = maxOf(deadlines[id] ?: deadline, deadline)
        return first
    }
    fun clear() = deadlines.clear()
}
