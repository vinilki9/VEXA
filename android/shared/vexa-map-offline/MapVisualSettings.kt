package ru.vexa.offline

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlin.math.roundToInt

/** Per-app display preferences. No account or map data changes. */
data class MapVisualSettings(
    val icons: Int = 100, val labels: Int = 150, val zoomOffset: Int = 0,
    val streets: Boolean = true, val houses: Boolean = true, val entrances: Boolean = true,
    val poi: Boolean = true, val roadSigns: Boolean = true, val markings: Boolean = true,
    val buildings3d: Boolean = true,
    val streetLabels: Int = 180, val placeLabels: Int = 150, val addressLabels: Int = 100,
    val roadProfile: String = "{}",
    val streetSpacing: Int = 340, val textHalo: Int = 110
) {
    val standardZoom: Double get() = MapCamera92.standardZoom(zoomOffset)
    val iconScale: Float get() = icons / 100f
    // At 150%, the agreed FIX63 sizes are used (20/19/18/16/15).
    val labelScale: Float get() = labels / 150f
    val streetLabelScale: Float get() = streetLabels / 180f
    val placeLabelScale: Float get() = placeLabels / 150f
    val addressLabelScale: Float get() = addressLabels / 100f
    companion object {
        val revision = mutableIntStateOf(0)
        private const val PREFS = "vexa_map_visual_fix63"
        fun load(c: Context, driver: Boolean = false): MapVisualSettings {
            val p = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val driverApp = driver || c.packageName == "ru.vexa.driver"
            // FIX71: the old default (-3) may have been stored by another settings edit.
            if (!p.getBoolean("zoomDefault71Migrated",false)) {
                val oldZoom = p.getInt("zoom",-3)
                p.edit().putInt("zoom", if (oldZoom == -3) -2 else oldZoom)
                    .putBoolean("zoomDefault71Migrated",true).apply()
            }
            if (driverApp && !p.getBoolean("zoomDefault76Migrated",false)) {
                val oldZoom = p.getInt("zoom",-2)
                p.edit().putInt("zoom", if (oldZoom == -2) 0 else oldZoom)
                    .putBoolean("zoomDefault76Migrated",true).apply()
            }
            // FIX84: migrate old icon defaults once; keep the HD spacing and halo fields.
            if (!p.getBoolean("iconDefault84Migrated", false)) {
                val oldIcons = p.getInt("icons", 250)
                p.edit().putInt("icons", if (oldIcons == 250) 100 else oldIcons.coerceIn(75, 175))
                    .putBoolean("iconDefault84Migrated", true).apply()
            }
            // FIX92 uses half-zoom steps around 15.0; preserve intentional custom scales.
            if (!p.contains("zoomHalfSteps92")) {
                p.edit().putInt("zoomHalfSteps92", MapCamera92.migrateHalfSteps(p.getInt("zoom", if(driverApp) 0 else -2), driverApp)).apply()
            }
            return MapVisualSettings(p.getInt("icons",100).coerceIn(75,175), p.getInt("labels",150).coerceIn(75,250),
                p.getInt("zoomHalfSteps92",0).coerceIn(-10,10), p.getBoolean("streets",true), p.getBoolean("houses",true),
                p.getBoolean("entrances",true), p.getBoolean("poi",true), p.getBoolean("signs",true),
                p.getBoolean("markings",true), p.getBoolean("3d",true), p.getInt("streetLabels",180).coerceIn(75,250),
                p.getInt("placeLabels",150).coerceIn(75,250), p.getInt("addressLabels",100).coerceIn(75,250), p.getString("roadProfile68", "{}") ?: "{}",
                p.getInt("streetSpacingHD",340).coerceIn(180,500), p.getInt("textHaloHD",110).coerceIn(50,180))
        }
        fun save(c: Context, v: MapVisualSettings) {
            c.getSharedPreferences(PREFS,Context.MODE_PRIVATE).edit().putInt("icons",v.icons).putInt("labels",v.labels)
                .putInt("streetLabels",v.streetLabels).putInt("placeLabels",v.placeLabels).putInt("addressLabels",v.addressLabels)
                .putInt("streetSpacingHD",v.streetSpacing).putInt("textHaloHD",v.textHalo)
                .putString("roadProfile68",v.roadProfile).putBoolean("zoomDefault71Migrated",true).putInt("zoomHalfSteps92",v.zoomOffset).putBoolean("streets",v.streets).putBoolean("houses",v.houses)
                .putBoolean("entrances",v.entrances).putBoolean("poi",v.poi).putBoolean("signs",v.roadSigns)
                .putBoolean("markings",v.markings).putBoolean("3d",v.buildings3d).apply()
            revision.intValue++
        }
    }
}
@Composable fun MapVisualSettingsPanel(driver: Boolean = false) {
    val c = LocalContext.current
    var v by remember(c) { mutableStateOf(MapVisualSettings.load(c, driver)) }
    fun save(next: MapVisualSettings) { v = next; MapVisualSettings.save(c,next) }
    Column(verticalArrangement = Arrangement.spacedBy(if (LocalVexaCompactSettings.current) 2.dp else 4.dp)) {
        Text("Детализация карты", style = MaterialTheme.typography.titleMedium)
        var editor by remember { mutableStateOf(false) }
        OutlinedButton(onClick={editor=true},modifier=Modifier.fillMaxWidth()){Text("Редактор дорог и названий")}
        if(editor) RoadStyleEditor68(v, onClose={editor=false}, onSave={save(v.copy(roadProfile=it));editor=false})
        Text("Размер объектов: ${v.icons}%")
        var iconDraft by remember(v.icons) { mutableStateOf(v.icons.toFloat()) }
        VexaSettingsSlider(value=iconDraft,onValueChange={iconDraft=it},onValueChangeFinished={save(v.copy(icons=(iconDraft/25).roundToInt()*25))},valueRange=75f..175f,steps=3)
        VisualFontSlider("Названия улиц",v.streetLabels){save(v.copy(streetLabels=it))}
        VisualFontSlider("Названия объектов",v.labels){save(v.copy(labels=it))}
        VisualFontSlider("Населённые пункты",v.placeLabels){save(v.copy(placeLabels=it))}
        VisualFontSlider("Номера домов и подъездов",v.addressLabels){save(v.copy(addressLabels=it))}
        Text("Расстояние между названиями улиц: ${v.streetSpacing} px")
        var spacingDraft by remember(v.streetSpacing) { mutableStateOf(v.streetSpacing.toFloat()) }
        VexaSettingsSlider(value=spacingDraft,onValueChange={spacingDraft=it},onValueChangeFinished={save(v.copy(streetSpacing=(spacingDraft/10).roundToInt()*10))},valueRange=180f..500f,steps=31)
        Text("Контур текста объектов: ${v.textHalo}%")
        var haloDraft by remember(v.textHalo) { mutableStateOf(v.textHalo.toFloat()) }
        VexaSettingsSlider(value=haloDraft,onValueChange={haloDraft=it},onValueChangeFinished={save(v.copy(textHalo=(haloDraft/10).roundToInt()*10))},valueRange=50f..180f,steps=12)
        Text("Шрифт улиц ограничивается шириной дороги. На узких дорогах увеличение ограничено.",style=MaterialTheme.typography.bodySmall)
        run {
            Text("Стандартный масштаб: ${v.standardZoom}")
            var zoomDraft by remember(v.zoomOffset) { mutableStateOf(v.zoomOffset.toFloat()) }
            VexaSettingsSlider(value=zoomDraft,onValueChange={zoomDraft=it},onValueChangeFinished={save(v.copy(zoomOffset=zoomDraft.roundToInt()))},valueRange=-10f..10f,steps=19)
        }
        VisualToggle("Названия улиц",v.streets){save(v.copy(streets=it))}
        VisualToggle("Номера домов",v.houses){save(v.copy(houses=it))}
        VisualToggle("Подъезды",v.entrances){save(v.copy(entrances=it))}
        VisualToggle("Организации и значки",v.poi){save(v.copy(poi=it))}
        VisualToggle("Дорожная разметка",v.markings){save(v.copy(markings=it))}
        VisualToggle("Значки дорожных объектов",v.roadSigns){save(v.copy(roadSigns=it))}
        if(driver) {
            VisualToggle("Здания 3D",v.buildings3d){save(v.copy(buildings3d=it))}
            Text("Скрытие значков не отключает дорожные предупреждения.",style=MaterialTheme.typography.bodySmall)
        }
        OutlinedButton(onClick={save(MapVisualSettings())},modifier=Modifier.fillMaxWidth()){Text("Сбросить оформление карты")}
    }
}
@Composable private fun VisualToggle(label:String,checked:Boolean,change:(Boolean)->Unit) {
    Row(Modifier.fillMaxWidth().then(if (LocalVexaCompactSettings.current) Modifier.heightIn(min = 48.dp) else Modifier),verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){Text(label,Modifier.weight(1f));Switch(checked=checked,onCheckedChange=change)}
}

@Composable private fun VisualFontSlider(label:String,value:Int,change:(Int)->Unit) {
    var draft by remember(value) { mutableStateOf(value.toFloat()) }
    Text("$label: ${draft.roundToInt()}%")
    VexaSettingsSlider(value=draft,onValueChange={draft=it},onValueChangeFinished={change((draft/5).roundToInt()*5)},valueRange=75f..250f,steps=34)
}
