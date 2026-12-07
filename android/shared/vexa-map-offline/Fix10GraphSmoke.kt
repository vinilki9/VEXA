package ru.vexa.offline

fun main() {
    val nodes = listOf(OfflineNode(1,55.75,37.60), OfflineNode(2,55.751,37.60),
        OfflineNode(3,55.752,37.60), OfflineNode(4,55.751,37.602))
    val edges = listOf(OfflineEdge(1,2,110.0,10.0), OfflineEdge(2,3,110.0,10.0),
        OfflineEdge(2,4,130.0,15.0), OfflineEdge(4,3,130.0,15.0))
    fun route(turns: Set<OfflineTurnRestriction>) = OfflineGraph.findRoute(nodes,edges,
        55.75,37.60,55.752,37.60,"central",forbiddenTurns=turns)
    check(route(emptySet())!!.points.map { it.id } == listOf(1L,2L,3L))
    check(route(setOf(OfflineTurnRestriction(1,2,3)))!!.points.map { it.id } == listOf(1L,2L,4L,3L))
    check(OfflineGraph.findRoute(nodes,edges,55.752,37.60,55.75,37.60,"central") == null)
    println("PASS: directed roads, forbidden turn detour, no reverse route")
}
