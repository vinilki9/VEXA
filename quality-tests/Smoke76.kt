package ru.vexa.driver
import ru.vexa.offline.*
import kotlin.math.abs
fun main() {
    var count = 0
    fun test(name: String, condition: Boolean) { check(condition) { name }; count++; println("PASS $name") }
    test("north fixed", CameraControl76.bearing(true, 92.0, 0.0) == 0.0)
    test("course without route", CameraControl76.bearing(false, 92.0, 0.0) == 92.0)
    test("last bearing", CameraControl76.bearing(false, null, 272.0) == 272.0)
    test("compass north", CameraControl76.northArrow(90.0) == -90.0)
    test("compass wrap", CameraControl76.northArrow(-90.0) == -270.0)
    test("zoom clamp high", CameraControl76.zoom(25.0) == 22.0)
    test("zoom clamp low", CameraControl76.zoom(-1.0) == 2.0)
    test("manual zoom", CameraControl76.zoom(17.5) == 17.5)
    test("cursor 82%", abs((1000 + CameraControl76.topPadding(1000,false))/2 - 820) < .001)
    test("route panel clearance", CameraControl76.topPadding(1000,true) == 400.0)
    val a = NavPoint(55.0, 37.0); val b = NavPoint(55.002,37.0)
    val road = RoadEdge("one", listOf(a,b), bearingDegrees=0.0)
    val prev = NavPoint(55.0005,37.0); val fix = NavPoint(55.00065,37.0004)
    fun lock(f: NavPoint = fix, acc: Double = 45.0, e: RoadEdge? = road, age: Double = 2.0, speed: Double? = 10.0, heading: Double? = 0.0) = CameraControl76.weakRoadLock(f,acc,e,prev,age,speed,heading)
    test("weak fix projects to verified road", lock()?.longitude == 37.0)
    test("no known road", lock(e=null)==null)
    test("expired anchor", lock(age=9.0)==null)
    test("too inaccurate", lock(acc=76.0)==null)
    test("opposite heading", lock(heading=180.0)==null)
    test("no speed", lock(speed=null)==null)
    test("far lateral jump", lock(f=NavPoint(55.00065,37.003))==null)
    test("backward movement", lock(f=NavPoint(55.00035,37.0001))==null)
    test("stopped stable", lock(f=NavPoint(55.00052,37.0001),speed=.2)==prev)
    test("implausible motion", lock(f=NavPoint(55.0018,37.0))==null)
    val nodes = listOf(OfflineNode(1,55.0,37.0),OfflineNode(2,55.002,37.0),OfflineNode(3,55.001,37.003),OfflineNode(4,55.002,37.003))
    val edges = listOf(OfflineEdge(1,2,222.0,20.0),OfflineEdge(3,4,111.0,10.0))
    val route = OfflineGraph.findRouteToNearestRoad(nodes,edges,55.0,37.0,55.001,37.0001,"test")!!
    test("destination projected onto road", abs(route.points.last().latitude-55.001)<.00001 && route.endSnapMeters<8)
    val isolated = OfflineGraph.findRouteToNearestRoad(nodes,edges,55.0,37.0,55.001,37.003,"test")!!
    test("unreachable road not invented", isolated.points.last().longitude==37.0 && isolated.endSnapMeters>100)
    println("$count checks passed")
}
