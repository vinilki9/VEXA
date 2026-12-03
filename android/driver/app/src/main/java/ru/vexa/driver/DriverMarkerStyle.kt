package ru.vexa.driver

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Color as AColor
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import ru.vexa.offline.DriverMapPerspective

internal object DriverMarkerStyle {
    data class Choice(val shape: Int = 0, val color: Int = 0)
    val shapes = listOf("Стрелка", "Шеврон", "Седан", "Кроссовер", "Спорткар", "Грузовик", "Автобус", "Танк", "Самолёт", "Вертолёт", "Робот-доставщик", "Квадрокоптер")
    val colors = listOf(0xFF00BFAE.toInt(), 0xFFE53935.toInt(), 0xFF2979FF.toInt(),
        0xFFFFC107.toInt(), 0xFF43A047.toInt(), 0xFFF5F5F5.toInt())
    val colorNames = listOf("Бирюзовый", "Красный", "Синий", "Жёлтый", "Зелёный", "Белый")
    val revision = mutableIntStateOf(0)
    private fun key(mode: DriverMapPerspective) = "marker_" + mode.name
    fun load(context: Context, mode: DriverMapPerspective): Choice {
        val prefs = context.getSharedPreferences("vexa_driver_markers", Context.MODE_PRIVATE)
        return Choice(prefs.getInt(key(mode)+"_shape", 0).coerceIn(shapes.indices),
            prefs.getInt(key(mode)+"_color", 0).coerceIn(colors.indices))
    }
    fun save(context: Context, mode: DriverMapPerspective, choice: Choice) {
        context.getSharedPreferences("vexa_driver_markers", Context.MODE_PRIVATE).edit()
            .putInt(key(mode)+"_shape", choice.shape).putInt(key(mode)+"_color", choice.color).apply()
        revision.intValue++
    }
    fun bitmap(choice: Choice, size: Int, angle: Float = 0f, pitch: Double = 0.0): Bitmap {
        if (choice.shape >= 2) return vehicleBitmap(choice, size, angle, pitch)
        if (pitch > 0.1) return perspectiveBitmap(choice, size, angle, pitch)
        val bmp = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.scale(size / 64f, size / 64f)
        // Screen-space foreshortening follows the map perspective, without changing the selected icon.
        c.scale(1f, (1.0 - 0.30 * pitch.coerceIn(0.0, 60.0) / 60.0).toFloat(), 32f, 32f)
        c.rotate(angle, 32f, 32f)
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        val body = Path()
        when (choice.shape) {
            0 -> { body.moveTo(32f, 6f); body.lineTo(51f, 53f); body.lineTo(32f, 42f); body.lineTo(13f, 53f); body.close() }
            1 -> { body.moveTo(32f, 8f); body.lineTo(53f, 32f); body.lineTo(45f, 42f); body.lineTo(32f, 27f); body.lineTo(19f, 42f); body.lineTo(11f, 32f); body.close() }
            else -> {
                val w = if (choice.shape == 3) 14f else 11f
                body.addRoundRect(32f-w, 8f, 32f+w, 56f, 8f, 8f, Path.Direction.CW)
                p.color = AColor.rgb(33, 42, 48)
                for (x in listOf(32f-w-3f, 32f+w-1f)) for (y in listOf(16f, 40f))
                    c.drawRoundRect(x,y,x+4f,y+10f,2f,2f,p)
            }
        }
        p.style = Paint.Style.STROKE; p.strokeWidth = 5f; p.strokeJoin = Paint.Join.ROUND; p.color = AColor.rgb(24, 34, 39); c.drawPath(body,p)
        p.strokeWidth = 2.5f; p.color = AColor.WHITE; c.drawPath(body,p)
        p.style = Paint.Style.FILL; p.color = colors[choice.color]; c.drawPath(body,p)
        if (choice.shape >= 2) {
            p.color = AColor.rgb(40, 65, 80)
            c.drawRoundRect(25f, 17f, 39f, 25f, 3f, 3f, p)
            c.drawRoundRect(25f, 39f, 39f, 46f, 3f, 3f, p)
            p.color = AColor.WHITE; c.drawCircle(25f, 12f, 2f, p); c.drawCircle(39f, 12f, 2f, p)
        }
        return bmp
    }
    // Only the selected model/color is rendered on the map. Cache geometry, not GPS points.
    private val vehicleMeshes = object : LinkedHashMap<Choice, DriverVehicleMesh.Mesh>(16, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Choice, DriverVehicleMesh.Mesh>?): Boolean = size > 12
    }
    private fun vehicleBitmap(choice: Choice, size: Int, angle: Float, pitch: Double): Bitmap {
        val mesh = synchronized(vehicleMeshes) {
            vehicleMeshes.getOrPut(choice) { DriverVehicleMesh.build(choice.shape, colors[choice.color.coerceIn(colors.indices)]) }
        }
        val view = DriverVehicleMesh.View(angle, pitch)
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        canvas.scale(size / 64f, size / 64f)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val scale = mesh.scale
        fun project(v: DriverVehicleMesh.V) = view.project(v)
        val shadow = Path()
        for (i in 0..32) {
            val t = 2.0 * Math.PI * i / 32
            val v = project(DriverVehicleMesh.V(14*kotlin.math.cos(t),22*kotlin.math.sin(t),0.0))
            val x=(32+v.x*scale).toFloat(); val y=(32+v.y*scale).toFloat()
            if(i==0) shadow.moveTo(x,y) else shadow.lineTo(x,y)
        }
        shadow.close();paint.color=AColor.argb(48,20,30,32);canvas.drawPath(shadow,paint)
        val light = DriverVehicleMesh.V(-0.35,-0.48,0.8)
        // Orthographic projection, backface culling and depth sorting. No external model assets.
        mesh.faces.asSequence().filter { it.normal.dot(view.eye) > 0.0001 }
            .map { face -> face to face.vertices.map(::project) }
            .sortedBy { (_, points) -> points.map { it.depth }.average() }
            .forEach { (face,points) ->
                val path=Path().apply {
                    moveTo((32+points[0].x*scale).toFloat(),(32+points[0].y*scale).toFloat())
                    points.drop(1).forEach { lineTo((32+it.x*scale).toFloat(),(32+it.y*scale).toFloat()) };close()
                }
                val illumination=(0.64+0.52*face.normal.dot(light)).coerceIn(0.48,1.18)
                paint.style=Paint.Style.FILL;paint.color=DriverVehicleMesh.shade(face.color,illumination)
                canvas.drawPath(path,paint)
            }
        return bitmap
    }

    // Small projected meshes rendered into a transparent icon. No external assets or GL context.
    private data class V(val x: Double, val y: Double, val z: Double)
    private data class Face(val vertices: List<V>, val color: Int)
    private data class Screen(val x: Float, val y: Float, val depth: Double)

    private fun shade(color: Int, factor: Double): Int = AColor.rgb(
        (AColor.red(color) * factor).toInt().coerceIn(0, 255),
        (AColor.green(color) * factor).toInt().coerceIn(0, 255),
        (AColor.blue(color) * factor).toInt().coerceIn(0, 255))

    private fun perspectiveBitmap(choice: Choice, size: Int, angle: Float, pitch: Double): Bitmap {
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        canvas.scale(size / 64f, size / 64f)
        // Enlarge the projected cursor around its anchor, leaving 2D unchanged.
        canvas.scale(1.20f, 1.20f, 32f, 32f)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val yaw = Math.toRadians(angle.toDouble())
        // Slightly flatter perspective for all 3D cursor shapes.
        val tilt = Math.toRadians(pitch.coerceIn(0.0, 60.0) * 0.85)
        val ca = kotlin.math.cos(yaw); val sa = kotlin.math.sin(yaw)
        val ct = kotlin.math.cos(tilt); val st = kotlin.math.sin(tilt)
        fun project(v: V): Screen {
            val x = v.x * ca - v.y * sa
            val y = v.x * sa + v.y * ca
            return Screen((32 + x).toFloat(), (32 + y * ct - v.z * st).toFloat(), y * st + v.z * ct)
        }
        val faces = mutableListOf<Face>()
        val color = colors[choice.color.coerceIn(colors.indices)]
        fun face(c: Int, vararg v: V) { faces.add(Face(v.toList(), c)) }
        fun ring(points: List<Pair<Double, Double>>, z: Double) = points.map { V(it.first, it.second, z) }
        fun join(a: List<V>, b: List<V>, c: Int) {
            for (i in a.indices) {
                val j = (i + 1) % a.size
                face(shade(c, if (i % 2 == 0) 0.72 else 0.86), a[i], a[j], b[j], b[i])
            }
        }
        fun top(v: List<V>, c: Int) { faces.add(Face(v, c)) }
        fun quad(x1: Double, y1: Double, x2: Double, y2: Double, z: Double, c: Int) {
            face(c, V(x1,y1,z), V(x2,y1,z), V(x2,y2,z), V(x1,y2,z))
        }
        if (choice.shape <= 1) {
            val outline = if (choice.shape == 0) listOf(0.0 to -23.0, 16.0 to 18.0, 0.0 to 9.0, -16.0 to 18.0)
                else listOf(0.0 to -22.0, 19.0 to 1.0, 12.0 to 10.0, 0.0 to -4.0, -12.0 to 10.0, -19.0 to 1.0)
            val bottom = ring(outline, 1.0); val upper = ring(outline, 5.0)
            join(bottom, upper, color)
            // Split the concave top into convex facets for stable painter ordering.
            if (choice.shape == 0) {
                face(shade(color, 1.17), upper[0], upper[3], upper[2])
                face(color, upper[0], upper[2], upper[1])
            } else {
                face(shade(color, 1.17), upper[0], upper[3], upper[4], upper[5])
                face(color, upper[0], upper[1], upper[2], upper[3])
            }
        } else {
            val suv = choice.shape == 3
            val w = if (suv) 13.0 else 11.0
            val roof = if (suv) 12.0 else 10.0
            fun hull(width: Double, front: Double, rear: Double) = listOf(
                -width+3 to front, width-3 to front, width to front+5, width to rear-4,
                width-3 to rear, -width+3 to rear, -width to rear-4, -width to front+5)
            val lower = ring(hull(w, -23.0, 23.0), 2.0)
            val upper = ring(hull(w-0.6, -22.0, 22.0), 6.0)
            join(lower, upper, color); top(upper, color)
            val cabinBase = ring(listOf(-w+2 to -12.0, w-2 to -12.0, w-2 to 15.0, -w+2 to 15.0), 6.1)
            val cabinTop = ring(listOf(-w+4 to -5.0, w-4 to -5.0, w-4 to (if (suv) 12.0 else 8.0), -w+4 to (if (suv) 12.0 else 8.0)), roof)
            val glass = AColor.rgb(43, 75, 91)
            for (i in cabinBase.indices) {
                val j = (i+1)%4
                face(shade(glass, if (i == 0) 1.35 else 0.9), cabinBase[i], cabinBase[j], cabinTop[j], cabinTop[i])
            }
            top(cabinTop, shade(color, 1.18))
            // Distinct hood, rear deck, headlamps and tail lamps.
            quad(-w+2, -20.5, -w+5, -17.8, 6.2, AColor.rgb(255, 250, 219))
            quad(w-5, -20.5, w-2, -17.8, 6.2, AColor.rgb(255, 250, 219))
            quad(-w+2, 19.0, -w+5, 21.0, 6.2, AColor.rgb(241, 70, 65))
            quad(w-5, 19.0, w-2, 21.0, 6.2, AColor.rgb(241, 70, 65))
            for (side in listOf(-1.0, 1.0)) for (y in listOf(-13.0, 13.0)) {
                val x = side * (w-0.3)
                val tire = AColor.rgb(32, 39, 45)
                face(tire, V(x,y-4,0.0), V(x+side*2,y-4,0.0), V(x+side*2,y+4,0.0), V(x,y+4,0.0))
                face(tire, V(x+side*2,y-4,0.0), V(x+side*2,y+4,0.0), V(x+side*2,y+4,4.0), V(x+side*2,y-4,4.0))
            }
        }
        // A ground shadow uses the same heading/pitch as the mesh.
        val shadow = Path()
        for (i in 0..32) {
            val t = 2.0 * Math.PI * i / 32
            val v = project(V(18*kotlin.math.cos(t), 24*kotlin.math.sin(t), 0.0))
            if (i == 0) shadow.moveTo(v.x, v.y) else shadow.lineTo(v.x, v.y)
        }
        shadow.close(); paint.color = AColor.argb(65, 20, 35, 39); canvas.drawPath(shadow, paint)
        faces.sortedBy { f -> f.vertices.map { project(it).depth }.average() }.forEach { f ->
            val points = f.vertices.map(::project)
            val path = Path().apply {
                moveTo(points[0].x, points[0].y)
                points.drop(1).forEach { lineTo(it.x, it.y) }; close()
            }
            paint.style = Paint.Style.FILL; paint.color = f.color; canvas.drawPath(path, paint)
            paint.style = Paint.Style.STROKE; paint.strokeWidth = 0.65f; paint.strokeJoin = Paint.Join.ROUND
            paint.color = shade(f.color, 0.78); canvas.drawPath(path, paint)
        }
        return bitmap
    }

}

@Composable
internal fun DriverMarkerSelector() {
    val context = LocalContext.current
    var mode by remember { mutableStateOf(DriverMapPerspective.TWO_D) }
    var expanded by remember { mutableStateOf(false) }
    val revision = DriverMarkerStyle.revision.intValue
    val choice = remember(context, mode, revision) { DriverMarkerStyle.load(context, mode) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        val preview = remember(choice, mode) { DriverMarkerStyle.bitmap(choice, 96, pitch = if (mode == DriverMapPerspective.THREE_D) 55.0 else 0.0).asImageBitmap() }
        Image(preview, contentDescription = "Текущая метка", modifier = Modifier.size(40.dp))
        OutlinedButton(onClick = { expanded = !expanded }, modifier = Modifier.weight(1f)) {
            Text("Значок на карте ${if (expanded) "▴" else "▾"}")
        }
    }
    if (expanded) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            DriverMapPerspective.entries.forEach { item ->
                FilterChip(selected = mode == item, onClick = { mode = item }, label = { Text(item.label) })
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            DriverMarkerStyle.shapes.forEachIndexed { index, name ->
                FilterChip(selected = choice.shape == index,
                    onClick = { DriverMarkerStyle.save(context, mode, choice.copy(shape = index)) },
                    label = { Text(name) },
                    leadingIcon = {
                        val modelPreview = remember(index, choice.color, mode) {
                            DriverMarkerStyle.bitmap(choice.copy(shape = index), 96,
                                pitch = if (mode == DriverMapPerspective.THREE_D) 55.0 else 0.0).asImageBitmap()
                        }
                        Image(modelPreview, contentDescription = null, modifier = Modifier.size(34.dp))
                    })
            }
        }
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            DriverMarkerStyle.colors.forEachIndexed { index, _ ->
                val image = remember(choice.shape, index, mode) { DriverMarkerStyle.bitmap(choice.copy(color = index), 96, pitch = if (mode == DriverMapPerspective.THREE_D) 55.0 else 0.0).asImageBitmap() }
                FilterChip(selected = choice.color == index,
                    onClick = { DriverMarkerStyle.save(context, mode, choice.copy(color = index)) },
                    label = { Image(image, contentDescription = DriverMarkerStyle.colorNames[index], modifier = Modifier.size(32.dp)) })
            }
        }
    }
}
