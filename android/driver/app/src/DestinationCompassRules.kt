package ru.vexa.driver

internal enum class DestinationCompassMode { COURSE, NORTH, TARGET }

/** Camera-only state transitions; does not change order, route, or reported GPS. */
internal object DestinationCompassRules {
    fun mode(northUp: Boolean, targetMode: Boolean): DestinationCompassMode = when {
        targetMode -> DestinationCompassMode.TARGET
        northUp -> DestinationCompassMode.NORTH
        else -> DestinationCompassMode.COURSE
    }

    fun next(mode: DestinationCompassMode, hasTarget: Boolean): DestinationCompassMode = when (mode) {
        DestinationCompassMode.COURSE -> DestinationCompassMode.NORTH
        DestinationCompassMode.NORTH -> if (hasTarget) DestinationCompassMode.TARGET else DestinationCompassMode.COURSE
        DestinationCompassMode.TARGET -> DestinationCompassMode.COURSE
    }

    // FIX88 shows a black arrow during temporary manual pan/zoom too.
    // That black arrow must still recenter the car, not jump to the destination.
    fun displayMode(redTracking: Boolean, targetMode: Boolean): DestinationCompassMode = when {
        targetMode -> DestinationCompassMode.TARGET
        redTracking -> DestinationCompassMode.COURSE
        else -> DestinationCompassMode.NORTH
    }

    fun nextAction(redTracking: Boolean, northUp: Boolean, targetMode: Boolean, hasTarget: Boolean): DestinationCompassMode =
        if (!redTracking && !northUp && !targetMode) DestinationCompassMode.COURSE
        else next(mode(northUp, targetMode), hasTarget)

    fun <T> target(orderActive: Boolean, manual: T?, orderLeg: T?, destination: T?, pickup: T?): T? =
        if (orderActive) orderLeg ?: destination ?: pickup else manual
}
