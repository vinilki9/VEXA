package ru.vexa.driver

/** Observed local duty time, not an official server shift record. */
internal data class DriverShiftClock(
    val startWallMillis: Long? = null,
    val accumulatedMillis: Long = 0L,
    val runningSince: Long? = null,
    val active: Boolean = false
) {
    fun elapsed(now: Long): Long = accumulatedMillis + (runningSince?.let { (now - it).coerceAtLeast(0L) } ?: 0L)

    fun transition(authorized: Boolean, online: Boolean, onBreak: Boolean, now: Long, wall: Long): DriverShiftClock {
        if (!authorized) return DriverShiftClock()
        if (online) {
            if (runningSince != null) return this
            return if (active) copy(runningSince = now) else DriverShiftClock(wall, 0L, now, true)
        }
        if (active && onBreak) return copy(accumulatedMillis = elapsed(now), runningSince = null)
        if (active) return copy(accumulatedMillis = elapsed(now), runningSince = null, active = false)
        return this
    }
}
