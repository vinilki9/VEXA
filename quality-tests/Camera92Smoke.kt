package ru.vexa.client

import ru.vexa.offline.MapCamera92
import kotlin.math.abs
import kotlin.math.pow

fun main() {
    var count=0
    fun test(name:String, passed:Boolean) { check(passed) { name }; count++; println("PASS $name") }
    fun close(a:Double,b:Double) = abs(a-b)<1e-8
    val r=MapCamera92
    test("standard zoom both apps",r.standardZoom(0)==15.0)
    test("Client old default migrates",r.migrateHalfSteps(-2,false)==0)
    test("Driver old default migrates",r.migrateHalfSteps(0,true)==0)
    test("custom legacy zoom preserved",r.standardZoom(r.migrateHalfSteps(1,true))==17.5)
    test("custom Client zoom preserved",r.standardZoom(r.migrateHalfSteps(2,false))==18.5)
    test("half step zoom",r.standardZoom(1)==15.5)
    test("at standstill",r.speedZoom(15.0,0.0)==15.0)
    test("at threshold",r.speedZoom(15.0,60.0)==15.0)
    for (i in 1..6) {
        val speed=60.0+15*i
        val zoom=r.speedZoom(15.0,speed)
        test("visible width at $speed",close(2.0.pow(15.0-zoom),1.1.pow(i)))
    }
    test("continuous between thresholds",r.speedZoom(15.0,67.5)<15 && r.speedZoom(15.0,67.5)>r.speedZoom(15.0,75.0))
    val fast=r.speedZoom(15.0,120.0)
    test("speed decrease zooms closer",r.speedZoom(15.0,90.0)>fast)
    test("speed decrease reaches exactly standard",r.speedZoom(15.0,45.0)==15.0)
    test("custom base",close(r.speedZoom(17.0,90.0)-r.speedZoom(15.0,90.0),2.0))
    test("manual overrides fast speed",r.speedZoom(15.0,130.0,manual=17.37)==17.37)
    test("manual overrides low speed",r.speedZoom(15.0,30.0,manual=17.37)==17.37)
    test("disabled speed zoom",r.speedZoom(15.0,120.0,false)==15.0)
    test("configurable threshold",r.speedZoom(15.0,90.0,start=90)==15.0)
    test("configurable step and percentage",close(2.0.pow(15-r.speedZoom(15.0,80.0,step=20,percent=20)),1.2))
    test("invalid speed",r.speedZoom(15.0,Double.NaN)==15.0)
    test("nonfinite manual ignored",r.speedZoom(15.0,60.0,manual=Double.NaN)==15.0)
    test("GPS smoothing",r.filteredSpeed(60.0,100.0)==78.0)
    test("GPS loss holds last known speed",r.filteredSpeed(78.0,null)==78.0)
    test("no jump on invalid speed",r.filteredSpeed(78.0,-1.0)==78.0)
    test("initial reliable GPS speed",r.filteredSpeed(null,75.0)==75.0)
    test("two second zoom resume",r.ZOOM_RESUME_MS==2000L)
    test("pan resume unchanged",r.PAN_RESUME_MS==15000L)
    test("red to black",PassengerCamera92.FOLLOW.next(true)==PassengerCamera92.NORTH)
    test("black to yellow",PassengerCamera92.NORTH.next(true)==PassengerCamera92.TARGET)
    test("black without target to red",PassengerCamera92.NORTH.next(false)==PassengerCamera92.FOLLOW)
    test("yellow to red",PassengerCamera92.TARGET.next(true)==PassengerCamera92.FOLLOW)
    test("manual compass to red",PassengerCamera92.MANUAL.next(true)==PassengerCamera92.FOLLOW)
    println("FIX92: $count/$count checks passed")
}
