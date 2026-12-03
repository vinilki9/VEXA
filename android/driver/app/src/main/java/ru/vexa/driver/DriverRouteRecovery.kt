package ru.vexa.driver

import java.io.IOException
import kotlinx.coroutines.CancellationException
import ru.vexa.offline.OfflineRoute

/** Same normal route mode as Client first. Nearest-road recovery never disables turn restrictions. */
internal object DriverRouteRecovery {
    private fun usable(route: OfflineRoute): Boolean =
        route.points.size >= 2 || (route.points.size == 1 && route.startSnapMeters <= 30.0 && route.endSnapMeters <= 15.0)

    suspend fun calculate(calculateMode: suspend (Boolean) -> OfflineRoute): OfflineRoute {
        val firstError = try {
            val route = calculateMode(false)
            if (usable(route)) return route
            IOException("Обычный маршрут не содержит проезда")
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (error: Exception) {
            error
        }
        try {
            val route = calculateMode(true)
            if (usable(route)) return route
            throw IOException("Нет проезда до выбранной точки")
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (error: Exception) {
            throw IOException("Обычный: ${firstError.message ?: firstError.javaClass.simpleName}; ближайшая дорога: ${error.message ?: error.javaClass.simpleName}", error)
        }
    }
}
