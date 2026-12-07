package ru.vexa.driver
import ru.vexa.offline.*
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.CancellationException
import java.io.IOException
fun main() = runBlocking {
    var count=0
    fun checkCase(name:String, ok:Boolean) { check(ok){name};count++;println("PASS $name") }
    val a=OfflineNode(1,55.0,37.0); val b=OfflineNode(2,55.001,37.0); val c=OfflineNode(3,55.002,37.0); val d=OfflineNode(4,55.001,37.002)
    val nodes=listOf(a,b,c,d)
    val edges=listOf(OfflineEdge(1,2,111.0,10.0),OfflineEdge(2,3,111.0,10.0),OfflineEdge(2,4,125.0,10.0))
    val forbidden=setOf(OfflineTurnRestriction(1,2,3))
    checkCase("strict route forbids turn", OfflineGraph.findRoute(nodes,edges,a.latitude,a.longitude,c.latitude,c.longitude,"test", forbiddenTurns=forbidden)==null)
    val nearest=OfflineGraph.findRouteToNearestRoad(nodes,edges,a.latitude,a.longitude,c.latitude,c.longitude,"test",forbiddenTurns=forbidden)!!
    checkCase("fallback forbids turn", nearest.points.none{it.id==3L} && nearest.endSnapMeters>100)
    val normal=OfflineRoute(listOf(a,b),111.0,10.0,"test",0.0,173.0)
    val close=normal.copy(endSnapMeters=8.0)
    var calls=mutableListOf<Boolean>()
    checkCase("closer fallback selected",DriverRouteRecovery.calculate{ n->calls.add(n);if(n) close else normal}==close && calls==listOf(false,true))
    calls.clear()
    checkCase("close normal only", DriverRouteRecovery.calculate{ n->calls.add(n);close}==close && calls==listOf(false))
    checkCase("normal retained if fallback fails", DriverRouteRecovery.calculate{ n->if(n)throw IOException("test") else normal}==normal)
    checkCase("normal retained if fallback worse", DriverRouteRecovery.calculate{ n->if(n) normal.copy(endSnapMeters=200.0) else normal}==normal)
    checkCase("cancel propagated",try{DriverRouteRecovery.calculate{ n->if(n)throw CancellationException("test") else normal};false}catch(e:CancellationException){true})
    println("$count checks passed")
}
