package ru.vexa.offline

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Path
import org.maplibre.android.maps.Style

/** Local sprite for both map clients; the map package never needs a remote icon URL. */
fun Style.installEntranceDoorIcon(context: Context, night: Boolean) {
    val density = context.resources.displayMetrics.density
    val size = (24 * density).toInt().coerceAtLeast(24)
    val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
    val canvas = Canvas(bitmap)
    canvas.scale(size / 24f, size / 24f)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    paint.color = Color.WHITE
    canvas.drawRoundRect(RectF(1f, 1f, 23f, 23f), 5f, 5f, paint)
    paint.color = if (night) Color.rgb(25, 36, 39) else Color.rgb(38, 53, 56)
    canvas.drawRoundRect(RectF(2.2f, 2.2f, 21.8f, 21.8f), 4f, 4f, paint)
    paint.color = Color.rgb(25, 216, 201)
    canvas.drawRoundRect(RectF(6.5f, 4.5f, 17.5f, 21f), 1.7f, 1.7f, paint)
    paint.color = Color.rgb(7, 45, 50)
    canvas.drawRect(8f, 7f, 16f, 15f, paint)
    paint.color = Color.rgb(255, 190, 85)
    canvas.drawCircle(15.6f, 17.5f, 1f, paint)
    addImage("vexa-entrance-door", bitmap)
    installPoiIcons(context, night)
}

/** Antialiased, local category symbols. Existing installer is the only required call. */
private fun Style.installPoiIcons(context: Context, night: Boolean) {
    val px = (24f * context.resources.displayMetrics.density).toInt().coerceAtLeast(24)
    val categories = mapOf("health" to 0xFFB64B62.toInt(), "shop" to 0xFF9B642A.toInt(),
        "food" to 0xFF9A5938.toInt(), "fuel" to 0xFF426FA6.toInt(), "parking" to 0xFF426FA6.toInt(),
        "barrier" to 0xFFA46725.toInt(), "pickup" to 0xFF127A73.toInt(), "general" to 0xFF526E80.toInt())
    for ((kind, color) in categories) {
        val image = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888).apply {
            density = context.resources.displayMetrics.densityDpi
        }
        val c = Canvas(image); c.scale(px / 24f, px / 24f)
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
        p.color = if (night) Color.rgb(19, 28, 32) else Color.rgb(246, 249, 246)
        c.drawCircle(12f, 12f, 11.5f, p)
        p.color = color; c.drawCircle(12f, 12f, 9.8f, p)
        p.color = Color.WHITE; p.strokeWidth = 1.9f
        fun line(x: Float, y: Float, xx: Float, yy: Float) = c.drawLine(x,y,xx,yy,p)
        fun outline(l: Float, t: Float, r: Float, b: Float) {
            p.style = Paint.Style.STROKE; c.drawRoundRect(l,t,r,b,1f,1f,p); p.style = Paint.Style.FILL
        }
        when(kind) {
            "health" -> { line(12f,7f,12f,17f); line(7f,12f,17f,12f) }
            "shop" -> { outline(7f,10f,17f,17f); p.style=Paint.Style.STROKE; c.drawArc(9f,6f,15f,13f,180f,180f,false,p); p.style=Paint.Style.FILL }
            "food" -> { line(8f,7f,8f,17f); line(6f,7f,6f,10f); line(10f,7f,10f,10f); line(6f,10f,10f,10f); line(15f,7f,15f,17f); line(15f,7f,17f,11f) }
            "fuel" -> { outline(7f,6f,14f,18f); line(8f,10f,13f,10f); line(14f,12f,17f,12f); line(17f,12f,17f,16f); line(17f,12f,17f,8f) }
            "parking" -> { line(9f,17f,9f,7f); p.style=Paint.Style.STROKE; c.drawArc(7f,7f,16f,13f,-90f,180f,false,p); p.style=Paint.Style.FILL; line(9f,7f,12f,7f); line(9f,13f,12f,13f) }
            "barrier" -> { line(7f,17f,7f,9f); line(7f,10f,17f,7f); line(17f,17f,17f,15f) }
            "pickup" -> { outline(6f,10f,18f,15f); line(8f,10f,10f,7f); line(10f,7f,14f,7f); line(14f,7f,16f,10f); line(8f,15f,8f,17f); line(16f,15f,16f,17f) }
            else -> { c.drawCircle(12f,10f,3f,p); val path=Path().apply { moveTo(9f,11f); lineTo(12f,17f); lineTo(15f,11f); close() }; c.drawPath(path,p) }
        }
        addImage("vexa-poi-$kind", image)
    }
}
