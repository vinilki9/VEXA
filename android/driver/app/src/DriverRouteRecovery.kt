package ru.vexa.driver

import java.io.IOException
import kotlinx.coroutines.CancellationException
import ru.vexa.offline.OfflineRoute

/** Prefer the normal route; try a closer reachable road if the endpoint is far from the pin. */
internal object DriverRouteRecovery {
    private fun usable(route: OfflineRoute): Boolean =
        route.points.size >= 2 || (route.points.size == 1 && route.startSnapMeters <= 30.0 && route.endSnapMeters <= 15.0)

    suspend fun calculate(calculateMode: suspend (Boolean) -> OfflineRoute): OfflineRoute {
        var normal: OfflineRoute? = null
        val firstError = try {
            val route = calculateMode(false)
            if (usable(route)) {
                if (route.endSnapMeters <= 15.0) return route
                normal = route
            }
            IOException("Обычный маршрут не содержит близкого подъезда")
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (error: Exception) {
            error
        }
        try {
            val route = calculateMode(true)
            if (usable(route)) {
                val previous = normal
                return if (previous == null || route.endSnapMeters + 0.001 < previous.endSnapMeters) route else previous
            }
            throw IOException("Нет проезда до выбранной точки")
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (error: Exception) {
            normal?.let { return it }
            throw IOException("Обычный: ${firstError.message ?: firstError.javaClass.simpleName}; ближайшая дорога: ${error.message ?: error.javaClass.simpleName}", error)
        }
    }
}
