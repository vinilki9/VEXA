package ru.vexa.driver

/** Serializes responses for the same offer across the overlay and the in-app card. */
internal class DriverOfferActionGate {
    private val pending = mutableSetOf<String>()
    private val completed = linkedSetOf<String>()
    @Synchronized fun begin(id: String): Boolean = id !in completed && pending.add(id)
    @Synchronized fun finish(id: String, confirmed: Boolean) {
        pending.remove(id)
        if (confirmed) {
            completed.add(id)
            while (completed.size > 256) completed.remove(completed.first())
        }
    }
}
