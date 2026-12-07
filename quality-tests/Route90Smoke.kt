package ru.vexa.driver

fun main() {
    var count = 0
    fun test(name: String, result: Boolean) { check(result) { name }; count++; println("PASS $name") }
    test("flat map", CameraTilt90.clamp(0.0) == 0.0)
    test("forward tilt", CameraTilt90.clamp(37.0) == 37.0)
    test("backward tilt", CameraTilt90.clamp(-5.0) == 0.0)
    test("max tilt", CameraTilt90.clamp(75.0) == 60.0)
    test("invalid tilt", CameraTilt90.clamp(Double.NaN) == 0.0)
    test("small noise ignored", !CameraTilt90.changed(20.0, 20.1))
    test("user tilt detected", CameraTilt90.changed(20.0, 30.0))
    test("nonfinite ignored", !CameraTilt90.changed(0.0, Double.NaN))
    val a = RouteIdentity90.key("order1", "assigned", 55.0, 37.0)
    test("same pickup leg", a == RouteIdentity90.key("order1", "arrived", 55.0, 37.0))
    test("trip leg changes key", a != RouteIdentity90.key("order1", "in_progress", 55.0, 37.0))
    test("different order changes key", a != RouteIdentity90.key("order2", "assigned", 55.0, 37.0))
    test("endpoint changes key", a != RouteIdentity90.key("order1", "assigned", 55.0, 37.1))
    test("valid point", RouteIdentity90.valid(55.0, 37.0))
    test("invalid point", !RouteIdentity90.valid(100.0, 37.0))
    test("invalid longitude", !RouteIdentity90.valid(55.0, 181.0))
    test("NaN rejected", !RouteIdentity90.valid(Double.NaN, 0.0))
    test("active route retained", RouteIdentity90.shouldRetain("order1", setOf("order1")))
    test("completed route removed", !RouteIdentity90.shouldRetain("order1", emptySet()))
    test("foreign route removed", !RouteIdentity90.shouldRetain("order1", setOf("order2")))
    println("$count/$count rule checks passed")
}
