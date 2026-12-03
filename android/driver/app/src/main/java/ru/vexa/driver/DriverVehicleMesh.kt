package ru.vexa.driver

import kotlin.math.*

/** Original low-poly meshes, x=right, y=rear, z=up. Decorative road cursor only. */
internal object DriverVehicleMesh {
    data class V(val x: Double, val y: Double, val z: Double) {
        operator fun minus(o: V) = V(x-o.x,y-o.y,z-o.z)
        fun cross(o: V) = V(y*o.z-z*o.y,z*o.x-x*o.z,x*o.y-y*o.x)
        fun dot(o: V) = x*o.x+y*o.y+z*o.z
        fun norm() = sqrt(dot(this))
    }
    data class Face(val vertices: List<V>, val color: Int) {
        val normal: V = (vertices[1]-vertices[0]).cross(vertices[2]-vertices[0]).let { n ->
            val len = n.norm().coerceAtLeast(1e-9); V(n.x/len,n.y/len,n.z/len)
        }
    }
    data class Mesh(val faces: List<Face>) {
        // Fixed across yaw/pitch to avoid size pulsing when the vehicle rotates.
        val scale = 28.0 / faces.maxOf { f -> f.vertices.maxOf { it.norm() } }.coerceAtLeast(1.0)
    }
    data class Projected(val x: Double, val y: Double, val depth: Double)
    class View(angle: Float, pitch: Double) {
        private val a = Math.toRadians(angle.toDouble())
        private val t = Math.toRadians(pitch.coerceIn(0.0,60.0)*0.85)
        private val ca=cos(a); private val sa=sin(a); private val ct=cos(t); private val st=sin(t)
        val eye = V(sa*st,ca*st,ct)
        fun project(v: V): Projected {
            val x=v.x*ca-v.y*sa; val y=v.x*sa+v.y*ca
            return Projected(x,y*ct-v.z*st,y*st+v.z*ct)
        }
    }
    private fun rgb(r:Int,g:Int,b:Int)=0xff000000.toInt() or (r shl 16) or (g shl 8) or b
    fun shade(c:Int,f:Double)=rgb(((c ushr 16 and 255)*f).roundToInt().coerceIn(0,255),
        ((c ushr 8 and 255)*f).roundToInt().coerceIn(0,255),((c and 255)*f).roundToInt().coerceIn(0,255))
    private val rubber=rgb(33,38,44); private val metal=rgb(151,165,174)
    private val glass=rgb(54,89,107); private val pale=rgb(255,247,218); private val red=rgb(226,55,48)
    private class Builder(val body:Int) {
        val faces=mutableListOf<Face>()
        fun face(c:Int, vararg v:V) { faces+=Face(v.toList(),c) }
        fun ring(w:Double, f:Double, r:Double, cut:Double, z:Double, x:Double=0.0):List<V> = listOf(
            V(x-w+cut,f,z),V(x+w-cut,f,z),V(x+w,f+cut,z),V(x+w,r-cut,z),
            V(x+w-cut,r,z),V(x-w+cut,r,z),V(x-w,r-cut,z),V(x-w,f+cut,z))
        fun loft(a:List<V>,b:List<V>,c:Int=body, sides:List<Int>?=null, top:Int=c) {
            require(a.size==b.size)
            for(i in a.indices) { val j=(i+1)%a.size; face(sides?.get(i)?:c,a[i],a[j],b[j],b[i]) }
            faces+=Face(b,top); faces+=Face(a.reversed(),c)
        }
        fun box(x:Double,y:Double,w:Double,l:Double,z:Double,h:Double,c:Int=body,cut:Double=0.6) {
            val k=cut.coerceAtMost(min(w,l)*0.4)
            loft(ring(w,y-l,y+l,k,z,x),ring(w,y-l,y+l,k,z+h,x),c)
        }
        fun disc(x:Double,y:Double,z:Double,r:Double,h:Double,c:Int,n:Int=12) {
            fun circ(level:Double)=(0 until n).map { i -> val t=i*2*PI/n; V(x+r*cos(t),y+r*sin(t),level) }
            loft(circ(z),circ(z+h),c)
        }
        fun wheel(x:Double,y:Double,z:Double,r:Double,w:Double) {
            // Closed cylinders aligned along the axle, plus visible hub caps.
            fun circle(at:Double, radius:Double)=(0 until 12).map { i -> val t=i*2*PI/12; V(at,y+radius*cos(t),z+radius*sin(t)) }
            fun cylinder(a:Double,b:Double,radius:Double,c:Int) {
                val low=circle(a,radius);val hi=circle(b,radius)
                loft(low,hi,c)
            }
            cylinder(x-w/2,x+w/2,r,rubber)
            cylinder(x-w/2-0.08,x+w/2+0.08,r*0.54,metal)
        }
        fun lamps(w:Double,front:Double,rear:Double,z:Double) {
            for(s in listOf(-1.0,1.0)) {
                box(s*(w-2.2),front+1.5,1.65,0.85,z,0.28,pale,0.25)
                box(s*(w-2.2),rear-1.5,1.65,0.85,z,0.28,red,0.25)
            }
        }
        fun car(suv:Boolean=false,sport:Boolean=false) {
            val w=if(suv) 10.5 else if(sport) 11.0 else 9.6
            val f=-22.0;val r=22.0;val shoulder=if(suv) 7.1 else if(sport) 4.8 else 5.8
            loft(ring(w-1.2,f+1,r-1,3.0,1.4),ring(w,f,r,3.0,3.8),body)
            loft(ring(w,f,r,3.0,3.8),ring(w-0.9,f+1,r-1,3.0,shoulder),body)
            val back=if(suv) 18.0 else 12.5
            loft(ring(w-1.6,-12.0,back,2.2,shoulder+0.03),
                ring(w-3.2,if(sport) -4.0 else -6.0,if(suv) 15.0 else 6.5,2.1,if(suv) 13.0 else if(sport) 9.0 else 10.5),
                glass,top=shade(body,1.16))
            // Roof rails, panoramic roof / sports spoiler, lights and mirrors.
            if(suv) for(s in listOf(-1.0,1.0)) box(s*(w-3.8),4.0,0.5,8.0,13.1,0.55,metal,0.15)
            if(sport) { box(0.0,17.4,9.0,1.2,8.0,0.7,shade(body,0.76)); for(s in listOf(-1.0,1.0)) box(s*6,17.4,0.8,1.0,shoulder,3.2,body) }
            if(!suv && !sport) box(0.0,0.0,4.0,4.0,10.55,0.18,shade(glass,0.8))
            for(s in listOf(-1.0,1.0)) {
                box(s*(w+0.6),-8.5,1.3,1.0,shoulder+0.1,0.8,body,0.4)
                for(y in listOf(-13.0,13.0)) wheel(s*(w-0.7),y,2.5,if(suv) 3.4 else 2.8,2.9)
            }
            lamps(w-0.8,f+1,r-1,shoulder+0.06)
        }
        fun truck() {
            box(0.0,0.0,8.2,22.0,1.2,2.4,shade(rubber,1.3))
            loft(ring(9.8,-23.0,-9.0,2.0,3.6),ring(9.3,-22.0,-9.5,2.0,13.8),body,
                sides=listOf(glass,body,glass,glass,body,glass,glass,body))
            box(0.0,-17.8,8.5,4.0,13.85,0.6,body,1.2)
            box(0.0,6.2,10.1,15.2,4.1,13.1,shade(body,0.85),1.0)
            box(0.0,6.2,9.7,14.7,17.22,0.18,shade(body,1.25),0.8)
            for(s in listOf(-1.0,1.0)) { for(y in listOf(-16.0,9.0,16.0)) wheel(s*9.1,y,2.7,3.2,2.7);box(s*10.6,-19.0,1.1,0.7,10.2,1.4,metal) }
            lamps(9.0,-22.0,21.4,4.0)
        }
        fun bus() {
            loft(ring(10.2,-24.0,24.0,2.7,2.0),ring(10.2,-24.0,24.0,2.7,7.4),body)
            loft(ring(10.15,-23.9,23.9,2.7,7.45),ring(9.9,-23.5,23.5,2.7,13.5),glass)
            loft(ring(9.9,-23.5,23.5,2.7,13.5),ring(9.1,-22.4,22.4,2.7,15.2),body)
            for(s in listOf(-1.0,1.0)) {
                for(y in listOf(-15.0,15.0)) wheel(s*9.2,y,2.8,3.1,2.6)
                for(y in listOf(-14.0,-6.0,2.0,10.0,18.0)) box(s*10.03,y,0.16,0.4,7.5,5.6,shade(body,0.85),0.05)
            }
            box(0.0,-3.0,5.0,7.0,15.25,1.1,metal,1.2);lamps(9.4,-23.0,23.0,7.45)
        }
        fun tank() {
            // Nonfunctional decorative tracked vehicle, no simulation or weapon controls.
            for(s in listOf(-1.0,1.0)) {
                box(s*10,0.0,3.4,18.5,0.5,6.5,rubber,2.5)
                for(y in listOf(-13.0,-7.0,-1.0,5.0,11.0)) wheel(s*13.0,y,3.0,2.3,0.8)
                box(s*10,0.0,3.5,18.7,7.0,0.7,shade(body,0.85),2.5)
            }
            loft(ring(8.8,-19.0,19.0,2.4,3.0),ring(9.2,-16.5,17.0,2.4,9.2),body)
            loft(ring(7.8,-8.2,10.0,2.5,9.25),ring(6.0,-6.0,8.0,2.4,14.2),body)
            box(0.0,-12.5,1.25,8.6,11.2,2.1,shade(body,0.75),0.5)
            disc(2.3,2.5,14.25,2.5,0.4,shade(body,1.2));box(0.0,12.5,4.5,2.4,9.3,0.25,shade(rubber,1.4))
        }
        fun plane() {
            val white=rgb(219,228,231)
            // Swept wings and tail formed from actual polygon meshes.
            fun wing(s:Double,tail:Boolean) {
                val y=if(tail) 15.0 else -5.0; val span=if(tail) 10.0 else 22.0
                val pts=listOf(V(s*2.0,y,4.3),V(s*span,y+10,4.3),V(s*span,y+13,4.3),V(s*2.0,y+9,4.3))
                val a=if(s>0) pts else pts.reversed();loft(a,a.map{it.copy(z=it.z+0.75)},if(tail) body else white)
            }
            for(s in listOf(-1.0,1.0)){wing(s,false);wing(s,true);box(s*9.0,2.5,1.8,4.0,2.4,3.2,metal,1.2)}
            loft(ring(3.1,-24.0,22.0,2.8,1.8),ring(4.1,-21.5,21.5,3.2,5.7),white)
            loft(ring(4.1,-21.5,21.5,3.2,5.7),ring(2.3,-19.2,19.5,1.9,7.8),white,top=body)
            box(0.0,-17.8,2.3,2.3,7.8,0.35,glass,0.9)
            loft(ring(0.8,12.0,22.0,0.5,7.8),ring(0.45,17.0,21.5,0.3,15.0),body)
            for(s in listOf(-1.0,1.0)) for(y in listOf(-11.0,-7.5,-4.0,-0.5,3.0,6.5,10.0)) box(s*3.0,y,0.36,0.65,6.7,0.2,glass,0.15)
        }
        fun helicopter() {
            for(s in listOf(-1.0,1.0)) { box(s*7.0,-4.0,0.8,12.0,0.3,0.8,metal); for(y in listOf(-10.0,3.0))box(s*5.8,y,0.8,0.7,1.1,3.3,metal) }
            loft(ring(6.5,-16.0,9.0,3.4,3.0),ring(8.0,-14.0,8.0,3.2,7.0),body)
            loft(ring(8.0,-14.0,8.0,3.2,7.0),ring(5.7,-11.0,6.0,2.8,12.0),glass,top=body)
            loft(ring(2.3,7.0,23.0,1.1,5.5),ring(1.35,8.0,23.0,0.8,8.5),body)
            box(0.0,21.0,0.7,2.2,8.5,4.0,body);box(0.0,0.0,0.9,0.9,12.1,2.6,metal)
            box(0.0,0.0,21.0,0.9,14.8,0.5,rubber,0.5);box(0.0,0.0,0.9,21.0,14.8,0.5,rubber,0.5)
            disc(0.0,0.0,15.35,2.0,0.55,metal)
        }
        fun rover() {
            val shell=rgb(223,230,232)
            for(s in listOf(-1.0,1.0)) for(y in listOf(-11.0,0.0,11.0)) wheel(s*10.8,y,3.0,3.2,3.3)
            loft(ring(10.5,-18.0,18.0,3.0,3.0),ring(11.2,-17.0,17.0,3.0,7.0),shade(body,0.8))
            loft(ring(11.2,-17.0,17.0,3.0,7.0),ring(10.0,-15.8,15.8,3.0,14.0),shell)
            box(0.0,0.0,9.0,10.4,14.02,0.42,body,1.5)
            box(0.0,-15.6,5.5,1.3,12.0,1.35,rubber,0.5)
            for(s in listOf(-1.0,1.0)) box(s*3.0,-16.3,0.9,0.5,13.0,0.5,pale,0.2)
            disc(0.0,9.0,14.5,1.9,1.6,metal);disc(0.0,9.0,16.1,1.4,0.45,glass)
        }
        fun drone() {
            box(0.0,0.0,6.5,10.0,3.4,5.6,body,2.5);box(0.0,-6.8,3.0,2.8,9.02,0.6,glass,0.8)
            for(s in listOf(-1.0,1.0)) for(y in listOf(-13.0,13.0)) {
                box(s*8.0,y,8.0,1.5,4.2,1.8,metal);box(0.0,y*0.5,1.5,6.8,4.2,1.8,body)
                disc(s*16.0,y,4.0,3.0,3.0,shade(body,0.75));disc(s*16.0,y,7.0,1.4,1.0,metal)
                box(s*16.0,y,6.2,0.65,8.15,0.45,rubber,0.35)
                box(s*16.0,y,0.65,6.2,8.15,0.45,rubber,0.35)
            }
        }
    }
    fun build(shape:Int,color:Int):Mesh {
        val b=Builder(color)
        when(shape) { 2->b.car();3->b.car(suv=true);4->b.car(sport=true);5->b.truck();6->b.bus();7->b.tank();8->b.plane();9->b.helicopter();10->b.rover();11->b.drone();else->b.car() }
        return Mesh(b.faces.toList())
    }
}
