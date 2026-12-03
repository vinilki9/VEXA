package ru.vexa.driver
import ru.vexa.offline.*
import kotlin.math.*
fun main() {
    fun p(x: Double, y: Double) = NavPoint(54.0 + y / 111195.0, 37.0 + x / (111195.0 * cos(Math.toRadians(54.0))))
    val a = RoadEdge("central:1:2", listOf(p(-100.0,0.0),p(100.0,0.0)), bearingDegrees=90.0)
    val b = RoadEdge("central:2:1", a.points.reversed(), bearingDegrees=270.0)
    val parallel = RoadEdge("central:3:4", listOf(p(-100.0,14.0),p(100.0,14.0)),bearingDegrees=90.0)
    val vertical = RoadEdge("central:5:6", listOf(p(0.0,-100.0),p(0.0,100.0)),bearingDegrees=0.0)
    var tests = 0
    fun verify(ok:Boolean) { check(ok) { "case ${tests+1}" }; tests++ }
    for (y in 1..20) {
        val m = DriverRoadCursor.match(p(0.0,y.toDouble()),20.0,0.0,null,listOf(a,b),null)
        verify(m != null && distanceMeters(m.point,p(0.0,0.0)) < 0.1)
    }
    verify(DriverRoadCursor.match(p(0.0,7.0),15.0,5.0,90.0,listOf(a,b,parallel),null) == null)
    verify(DriverRoadCursor.match(p(0.0,1.0),8.0,5.0,90.0,listOf(a,b,parallel),null)?.key == "central:1:2")
    verify(DriverRoadCursor.match(p(1.0,1.0),8.0,5.0,0.0,listOf(a,b,vertical),null)?.key == "central:5:6")
    verify(DriverRoadCursor.match(p(1.0,1.0),8.0,5.0,270.0,listOf(a,b,vertical),null)?.key == "central:1:2")
    verify(DriverRoadCursor.match(p(0.0,40.0),20.0,0.0,null,listOf(a,b),null) == null)
    verify(DriverRoadCursor.match(p(0.0,1.0),36.0,0.0,null,listOf(a,b),null) == null)
    verify(DriverRoadCursor.match(p(0.0,1.0),Double.NaN,0.0,null,listOf(a,b),null) == null)
    verify(DriverRoadCursor.match(p(0.0,1.0),10.0,0.0,null,emptyList(),null) == null)
    verify(DriverRoadCursor.match(p(0.0,1.0),10.0,0.0,null,listOf(a.copy(accessibleByCar=false)),null) == null)
    val prev = DriverRoadCursor.match(p(0.0,1.0),10.0,0.0,null,listOf(a,b),null)!!
    verify(DriverRoadCursor.match(p(2.0,1.0),10.0,0.0,null,listOf(a,b),prev)?.point == prev.point)
    verify(DriverRoadCursor.match(p(20.0,1.0),10.0,0.0,null,listOf(a,b),prev)?.point != prev.point)
    val smoothed = DriverRoadCursor.match(p(3.0,1.0),10.0,4.0,90.0,listOf(a,b),null,p(1.0,2.0))!!
    verify(distanceMeters(smoothed.point,p(1.0,0.0)) < 0.1)
    println("PASS: $tests road cursor checks")
}
