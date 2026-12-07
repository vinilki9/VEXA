package ru.vexa.driver

import ru.vexa.offline.NavPoint
import ru.vexa.offline.distanceMeters
import kotlin.math.*

/** Geometry-based guidance. Does not infer legal turns, lanes or junction names. */
internal class DriverGuidance(private val points: List<NavPoint>) {
    private val lengths = DoubleArray(points.size)
    init { for (i in 1 until points.size) lengths[i] = lengths[i-1] + distanceMeters(points[i-1], points[i]) }
    private var previous: Double? = null
    private var previousTime: Long? = null
    private var last: Sample? = null
    private var arrivalCount = 0
    data class Sample(val point: NavPoint, val deviation: Double, val remainingMeters: Double,
        val traveled: Double, val segment: Int, val onRoute: Boolean, val atDestination: Boolean,
        val instruction: String, val instructionMeters: Double?, val elapsed: Long)
    private fun heading(a: NavPoint, b: NavPoint): Double {
        val y = b.latitude - a.latitude
        val x = (b.longitude - a.longitude) * cos(Math.toRadians((a.latitude+b.latitude)/2))
        return Math.toDegrees(atan2(x,y))
    }
    private fun delta(a: Double,b: Double) = ((b-a+540.0)%360.0)-180.0
    private data class Turn(val at: Double, val text: String)
    private val turns: List<Turn> by lazy {
        val result = mutableListOf<Turn>()
        for (i in 1 until points.lastIndex) {
            var a=i-1; var b=i+1
            while(a>0 && lengths[i]-lengths[a]<12) a--
            while(b<points.lastIndex && lengths[b]-lengths[i]<12) b++
            if(lengths[i]-lengths[a]<5 || lengths[b]-lengths[i]<5) continue
            val angle=delta(heading(points[a],points[i]),heading(points[i],points[b]))
            if(abs(angle)<42 || (result.lastOrNull()?.let { lengths[i]-it.at<30 } == true)) continue
            result.add(Turn(lengths[i], when { abs(angle)>=150 -> "Разворот по маршруту"; angle>0 -> "Поворот направо"; else -> "Поворот налево" }))
        }
        result
    }
    fun update(fix: NavPoint, accuracy: Double, elapsed: Long, speed: Double?, bearing: Double?): Sample? {
        if(points.size<2 || !accuracy.isFinite() || accuracy !in 0.0..25.0 || !fix.latitude.isFinite() || !fix.longitude.isFinite()) return null
        val time=previousTime
        if(time!=null && elapsed<=time) return last
        val old=previous
        val dt=if(time==null) 1.0 else ((elapsed-time)/1000.0).coerceIn(0.0,60.0)
        val maxAhead=max(100.0, (speed?.coerceIn(0.0,65.0) ?: 25.0)*dt+65.0)
        val lonScale=111195.0*cos(Math.toRadians(fix.latitude)); val latScale=111195.0
        var bestScore=Double.POSITIVE_INFINITY; var bestDistance=Double.POSITIVE_INFINITY
        var bestPoint=fix; var bestAlong=0.0; var bestIndex=0
        for(i in 0 until points.lastIndex) {
            if(old!=null && (lengths[i+1]<old-65 || lengths[i]>old+maxAhead)) continue
            val a=points[i]; val b=points[i+1]
            val ax=(a.longitude-fix.longitude)*lonScale; val ay=(a.latitude-fix.latitude)*latScale
            val dx=(b.longitude-a.longitude)*lonScale; val dy=(b.latitude-a.latitude)*latScale
            val sq=dx*dx+dy*dy; if(sq<0.000001) continue
            val t=(-(ax*dx+ay*dy)/sq).coerceIn(0.0,1.0)
            val d=hypot(ax+t*dx,ay+t*dy); val along=lengths[i]+t*(lengths[i+1]-lengths[i])
            val coursePenalty=if(bearing!=null && bearing.isFinite() && (speed?:0.0)>2.5) abs(delta(bearing,heading(a,b)))/180*18 else 0.0
            val score=d+coursePenalty+(if(old!=null) abs(along-old)*0.045 else along*0.00001)
            if(score<bestScore) { bestScore=score;bestDistance=d;bestAlong=along;bestIndex=i;bestPoint=NavPoint(a.latitude+t*(b.latitude-a.latitude),a.longitude+t*(b.longitude-a.longitude)) }
        }
        if(!bestDistance.isFinite()) return null
        val on=bestDistance<=max(18.0,accuracy*1.5)
        if(on) previous=bestAlong
        previousTime=elapsed
        val remaining=(lengths.last()-bestAlong).coerceAtLeast(0.0)
        val near=on && remaining<=25 && distanceMeters(fix,points.last())<=30 && (speed?:99.0)<=3.0
        arrivalCount=if(near) arrivalCount+1 else 0
        val turn=turns.firstOrNull { it.at>=bestAlong-5 }
        val text=when { !on -> "Отклонение от маршрута"; turn!=null -> turn.text; remaining<=300 -> "Прибытие"; else -> "Двигайтесь прямо" }
        return Sample(bestPoint,bestDistance,remaining,bestAlong,bestIndex,on,arrivalCount>=2,text,
            if(!on) null else turn?.let { (it.at-bestAlong).coerceAtLeast(0.0) } ?: remaining, elapsed).also { last=it }
    }
    fun oppositeCourse(sample: Sample, bearing: Double): Boolean {
        if (!bearing.isFinite() || sample.segment !in 0 until points.lastIndex) return false
        val a = points[sample.segment]; val b = points[sample.segment + 1]
        if (distanceMeters(a,b) < 5.0) return false
        return abs(delta(bearing, heading(a,b))) >= 125.0
    }
    fun remainingLine(s: Sample): List<NavPoint> = if(!s.onRoute) points else listOf(s.point)+points.drop(s.segment+1)
}
