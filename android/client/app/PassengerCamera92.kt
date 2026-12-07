package ru.vexa.client

/** Red follows the actual passenger GPS, black is north-up, yellow shows a real target. */
internal enum class PassengerCamera92 {
    FOLLOW, NORTH, TARGET, MANUAL;
    fun next(hasTarget:Boolean):PassengerCamera92 = when(this) {
        FOLLOW -> NORTH
        NORTH -> if(hasTarget) TARGET else FOLLOW
        TARGET, MANUAL -> FOLLOW
    }
}
