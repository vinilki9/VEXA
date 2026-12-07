package ru.vexa.driver

fun main() {
    var count = 0
    fun expect(value: Boolean) { check(value); count++ }
    val seen = DriverOfferSeen95()
    expect(!seen.mark("", 200, 100))
    expect(!seen.mark("expired", 100, 100))
    expect(seen.mark("a", 200, 100))
    expect(!seen.mark("a", 200, 110))
    expect(seen.mark("b", 230, 120))
    expect(!seen.mark("a", 250, 130))
    expect(!seen.mark("a", 250, 210))
    expect(seen.mark("c", 250, 210))
    expect(seen.mark("a", 300, 250))
    seen.clear()
    expect(seen.mark("a", 300, 251))
    expect(DriverDutyRules.canStartBreak(emptyList(), false))
    expect(!DriverDutyRules.canStartBreak(emptyList(), true))
    for (state in listOf("assigned", "arrived", "in_progress")) expect(!DriverDutyRules.canStartBreak(listOf(state), false))
    expect(DriverDutyRules.canStartBreak(listOf("completed", "cancelled"), false))
    println("FIX95: $count checks passed")
}
