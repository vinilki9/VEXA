package ru.vexa.driver

fun main() {
    var count = 0
    fun test(name: String, ok: Boolean) { check(ok) { name }; count++; println("PASS $name") }
    test("zoom timeout 2 seconds (FIX92)", CameraControl87.resumeDelayMs(true) == 2000L)
    test("pan timeout 15 seconds", CameraControl87.resumeDelayMs(false) == 15000L)
    test("pinch zoom detected", CameraControl87.zoomChanged(16.0, 16.5))
    test("pan not zoom", !CameraControl87.zoomChanged(16.0, 16.001))
    test("nonfinite zoom rejected", !CameraControl87.zoomChanged(Double.NaN, 16.0))
    test("visible zoom increment", CameraControl87.nextZoom(16.2, null, 1.0) == 17.2)
    test("rapid repeated buttons accumulate", CameraControl87.nextZoom(16.2, 17.2, 1.0) == 18.2)
    test("zoom upper bound", CameraControl87.nextZoom(19.8, null, 1.0) == 20.0)
    test("zoom lower bound", CameraControl87.nextZoom(10.2, null, -1.0) == 10.0)
    test("cursor no route 81%", CameraControl87.topPadding(1000, false, false) == 620.0)
    test("cursor route 75%", CameraControl87.topPadding(1000, true, false) == 500.0)
    test("route panel clearance", CameraControl87.topPadding(1000, true, true) == 400.0)
    test("invalid viewport bounded", CameraControl87.topPadding(-1, false, false) == 0.0)
    println("$count checks passed")
}
