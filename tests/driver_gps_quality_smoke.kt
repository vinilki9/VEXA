package ru.vexa.driver

fun main() {
    val q = DriverGpsQuality
    var count = 0
    fun expect(value: Boolean) { check(value) { "Failed case ${count + 1}" }; count++ }
    expect(q.valid(55.0, 37.0, 5f, 100, 15000))
    expect(!q.valid(91.0, 37.0, 5f, 100, 15000))
    expect(!q.valid(55.0, Double.NaN, 5f, 100, 15000))
    expect(!q.valid(55.0, 37.0, Float.NaN, 100, 15000))
    expect(!q.valid(55.0, 37.0, 0f, 100, 15000))
    expect(!q.valid(55.0, 37.0, 501f, 100, 15000))
    expect(!q.valid(55.0, 37.0, 5f, -1, 15000))
    expect(!q.valid(55.0, 37.0, 5f, 15001, 15000))
    expect(q.valid(55.0, 37.0, 500f, 15000, 15000))
    expect(!q.prefer(1, 5f, 2, 10f, 200))
    expect(!q.prefer(2, 100f, 1, 5f, 1000))
    expect(q.prefer(2, 100f, 1, 5f, 16000))
    expect(q.prefer(2, 5f, 1, 100f, 1000))
    expect(!q.preferSource(false, 15f, true, 5f, 1000))
    expect(q.preferSource(false, 10f, true, 50f, 1000))
    expect(q.preferSource(false, 25f, true, 5f, 9000))
    expect(q.preferSource(true, 8f, false, 15f, 1000))
    expect(q.plausible(55.0,37.0,5f,1_000_000_000,55.0002,37.0,5f,2_000_000_000,1000))
    expect(!q.plausible(55.0,37.0,5f,1_000_000_000,55.02,37.0,5f,2_000_000_000,1000))
    expect(q.plausible(55.0,37.0,5f,1_000_000_000,55.02,37.0,5f,20_000_000_000,19000))
    expect(!q.plausible(55.0,37.0,5f,2_000_000_000,55.0,37.0,5f,1_000_000_000,1000))
    expect(q.plausible(55.0,37.0,25f,1_000_000_000,55.0008,37.0,25f,2_000_000_000,1000))
    for (i in 1..20) {
        expect(q.valid(55.0,37.0,i.toFloat(),i*100L,15000))
        expect(!q.valid(55.0,37.0,i.toFloat(),15000+i.toLong(),15000))
    }
    println("PASS: $count GPS policy cases")
}
