package ru.vexa.offline

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.Typeface
import java.io.ByteArrayOutputStream
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** Local MapLibre glyph PBF ranges, rendered from the Android system sans-serif.
 * No bundled font, network request or modification of the installed MBTiles.
 * MapLibre glyphs use 24 px em size and a three-pixel SDF border.
 */
internal object LocalMapGlyphs {
    const val FONT_STACK = "VEXA Local Sans"
    private const val BORDER = 3
    private const val RADIUS = 8f
    private val cache = object : LinkedHashMap<Int, ByteArray>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Int, ByteArray>?): Boolean = size > 12
    }

    @Synchronized fun range(start: Int): ByteArray {
        require(start in 0..65280 && start % 256 == 0)
        cache[start]?.let { return it }
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = Typeface.create("sans-serif", Typeface.NORMAL)
            textSize = 24f
            color = Color.WHITE
        }
        val stack = Proto().apply {
            bytes(1, FONT_STACK.toByteArray(Charsets.UTF_8))
            bytes(2, "$start-${start + 255}".toByteArray(Charsets.UTF_8))
            for (cp in start..start + 255) {
                if (cp in 0xD800..0xDFFF || Character.isISOControl(cp)) continue
                val text = String(Character.toChars(cp))
                if (!paint.hasGlyph(text) && !Character.isWhitespace(cp)) continue
                bytes(3, glyph(cp, text, paint))
            }
        }.result()
        return Proto().apply { bytes(1, stack) }.result().also { cache[start] = it }
    }

    private fun glyph(cp: Int, text: String, paint: Paint): ByteArray {
        val bounds = Rect()
        paint.getTextBounds(text, 0, text.length, bounds)
        val width = bounds.width().coerceAtLeast(0)
        val height = bounds.height().coerceAtLeast(0)
        val advance = paint.measureText(text).roundToInt().coerceAtLeast(0)
        val bitmap = if (width > 0 && height > 0 && width <= 128 && height <= 128) {
            val w = width + BORDER * 2
            val h = height + BORDER * 2
            val image = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            try {
                Canvas(image).drawText(text, (BORDER - bounds.left).toFloat(), (BORDER - bounds.top).toFloat(), paint)
                val pixels = IntArray(w * h)
                image.getPixels(pixels, 0, w, 0, 0, w, h)
                sdf(pixels, w, h)
            } finally { image.recycle() }
        } else ByteArray(0)
        return Proto().apply {
            uint(1, cp)
            bytes(2, bitmap)
            uint(3, if (bitmap.isEmpty()) 0 else width)
            uint(4, if (bitmap.isEmpty()) 0 else height)
            sint(5, bounds.left)
            sint(6, -bounds.top)
            uint(7, advance)
        }.result()
    }

    /** Signed distance to the nearest opposite pixel, truncated at radius 8.
     * Two separable squared-distance passes avoid an expensive 2D search per pixel.
     */
    private fun sdf(pixels: IntArray, w: Int, h: Int): ByteArray {
        val inside = BooleanArray(pixels.size) { (pixels[it] ushr 24) >= 128 }
        fun distances(target: Boolean): IntArray {
            val horizontal = IntArray(pixels.size) { 81 }
            for (y in 0 until h) for (x in 0 until w) {
                var best = 81
                for (xx in maxOf(0, x - 8)..minOf(w - 1, x + 8)) {
                    if (inside[y * w + xx] == target) best = minOf(best, (x - xx) * (x - xx))
                }
                horizontal[y * w + x] = best
            }
            return IntArray(pixels.size) { i ->
                val x = i % w
                val y = i / w
                var best = 81
                for (yy in maxOf(0, y - 8)..minOf(h - 1, y + 8)) {
                    best = minOf(best, horizontal[yy * w + x] + (y - yy) * (y - yy))
                }
                best
            }
        }
        val toInside = distances(true)
        val toOutside = distances(false)
        return ByteArray(pixels.size) { i ->
            val distance = if (inside[i]) sqrt(toOutside[i].toFloat()) - 0.5f
                           else 0.5f - sqrt(toInside[i].toFloat())
            ((0.75f + distance / RADIUS) * 255f).roundToInt().coerceIn(0, 255).toByte()
        }
    }

    private class Proto {
        private val out = ByteArrayOutputStream()
        private fun varint(value: Int) {
            var v = value
            while (v and 127.inv() != 0) { out.write((v and 127) or 128); v = v ushr 7 }
            out.write(v)
        }
        fun uint(field: Int, value: Int) { varint(field shl 3); varint(value) }
        fun sint(field: Int, value: Int) = uint(field, (value shl 1) xor (value shr 31))
        fun bytes(field: Int, data: ByteArray) { varint((field shl 3) or 2); varint(data.size); out.write(data) }
        fun result(): ByteArray = out.toByteArray()
    }
}
