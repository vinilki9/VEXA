package ru.vexa.driver

import android.content.Context
import android.content.Intent
import android.net.Uri

internal enum class DriverNavigator(val title: String, val packageId: String?) {
    BUILTIN("Встроенная · VEXA MAP", null), YANDEX("Яндекс Навигатор", "ru.yandex.yandexnavi"),
    GOOGLE("Google Maps", "com.google.android.apps.maps"), GIS("2ГИС", "ru.dublgis.dgismobile"), NAVITEL("NAVITEL", "com.navitel");
    companion object {
        fun load(context: Context): DriverNavigator = values().firstOrNull { it.name == context.getSharedPreferences("vexa_navigator", Context.MODE_PRIVATE).getString("choice", null) } ?: BUILTIN
        fun save(context: Context, choice: DriverNavigator) { context.getSharedPreferences("vexa_navigator", Context.MODE_PRIVATE).edit().putString("choice", choice.name).apply() }
    }
    fun launch(context: Context, lat: Double, lon: Double): Boolean {
        if (!lat.isFinite() || !lon.isFinite() || lat !in -90.0..90.0 || lon !in -180.0..180.0) return false
        val uri = when (this) {
            BUILTIN -> return false
            YANDEX -> "yandexnavi://build_route_on_map?lat_to=$lat&lon_to=$lon"
            GOOGLE -> "google.navigation:q=$lat,$lon&mode=d"
            GIS -> "dgis://2gis.ru/routeSearch/rsType/car/to/$lon,$lat"
            NAVITEL -> "google.navigation:ll=$lat,$lon"
        }
        return runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage(packageId).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true }.getOrDefault(false)
    }
    fun install(context: Context): Boolean {
        val id = packageId ?: return false
        return runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$id")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true }.getOrDefault(false)
    }
}
