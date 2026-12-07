package ru.vexa.client

/** Pure rules: a saved line must belong to exactly the selected endpoints and trip. */
internal object PassengerRouteRules93 {
    const val MAX_POINTS = 100_000
    fun validPoint(lat: Double, lon: Double): Boolean =
        lat.isFinite() && lon.isFinite() && lat in -90.0..90.0 && lon in -180.0..180.0

    fun sameEndpoints(a: AddressResult?, b: AddressResult?, from: AddressResult?, to: AddressResult?): Boolean =
        a != null && b != null && from != null && to != null &&
            a.latitude == from.latitude && a.longitude == from.longitude &&
            b.latitude == to.latitude && b.longitude == to.longitude

    fun validRoute(route: VexaRoute): Boolean = route.line.size in 2..MAX_POINTS &&
        route.meters.isFinite() && route.meters >= 0 && route.seconds.isFinite() && route.seconds >= 0 &&
        route.line.all { validPoint(it.latitude, it.longitude) }

    fun canReuse(savedOrder: String?, currentOrder: String?, sameOwner: Boolean, samePoints: Boolean): Boolean =
        sameOwner && samePoints && (savedOrder == currentOrder || savedOrder == null && currentOrder != null)

    fun terminal(status: String) = status in setOf("completed", "cancelled", "no_driver_found")
    fun active(status: String) = status in setOf("new", "accepted", "assigned", "arrived", "in_progress")
    fun validOrderId(id: String) = id.isNotBlank() && id != "null" && id.length <= 80
}
