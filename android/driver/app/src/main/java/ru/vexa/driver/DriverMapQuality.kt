package ru.vexa.driver

import android.content.Context

internal object DriverMapQuality {
    fun isEconomy(context: Context): Boolean = context.getSharedPreferences("vexa_map_quality", Context.MODE_PRIVATE).getBoolean("economy", false)
    fun save(context: Context, economy: Boolean) {
        context.getSharedPreferences("vexa_map_quality", Context.MODE_PRIVATE).edit().putBoolean("economy", economy).apply()
    }
}
