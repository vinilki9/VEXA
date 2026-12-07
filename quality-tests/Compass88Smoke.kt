package ru.vexa.driver

fun main() {
    val rules = DestinationCompassRules
    val c = DestinationCompassMode.COURSE
    val n = DestinationCompassMode.NORTH
    val t = DestinationCompassMode.TARGET
    val checks = listOf(
        rules.next(c, true) == n,
        rules.next(n, true) == t,
        rules.next(t, true) == c,
        rules.next(c, false) == n,
        rules.next(n, false) == c,
        rules.next(t, false) == c,
        rules.mode(false, false) == c,
        rules.mode(true, false) == n,
        rules.mode(true, true) == t,
        rules.target(false, "manual", "leg", "end", "pickup") == "manual",
        rules.target(true, "manual", "leg", "end", "pickup") == "leg",
        rules.target(true, null, null, "end", "pickup") == "end",
        rules.target(true, null, null, null, "pickup") == "pickup",
        rules.target<String>(false, null, null, null, null) == null,
        rules.target<String>(true, "old", null, null, null) == null,
        rules.nextAction(true, false, false, true) == n,
        rules.nextAction(false, true, false, true) == t,
        rules.nextAction(false, true, false, false) == c,
        rules.nextAction(false, true, true, true) == c,
        rules.nextAction(false, false, false, true) == c,
        rules.nextAction(false, false, false, false) == c,
        rules.displayMode(false, true) == t,
        rules.displayMode(true, false) == c,
        rules.displayMode(false, false) == n,
        rules.displayMode(true, true) == t
    )
    checks.forEachIndexed { index, result -> check(result) { "Test ${index+1}" } }
    println("${checks.size}/${checks.size} compass rule checks passed")
}
