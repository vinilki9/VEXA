package ru.vexa.client
fun main() {
    val p = PassengerPanelRules91
    val checks = listOf(
        p.INITIAL == .5f,
        p.dragged(.5f, -100f, 1000f) == .6f,
        p.dragged(.5f, 10000f, 1000f) == .30f,
        p.dragged(.5f, -10000f, 1000f) == .86f,
        p.settle(.5f, .56f) == .86f,
        p.settle(.5f, .44f) == .30f,
        p.settle(.5f, .51f) == .5f,
        p.settle(.86f, .8f) == .5f,
        p.settle(.3f, .36f) == .5f,
        p.settle(.3f, .83f) == .86f,
        p.cancel(.49f) == .5f,
        p.toggle(.5f) == .86f,
        p.toggle(.86f) == .5f
    )
    checks.forEachIndexed { i, passed -> check(passed) { "Panel check ${i+1}" } }
    println("Panel FIX91: ${checks.size}/${checks.size} passed")
}
