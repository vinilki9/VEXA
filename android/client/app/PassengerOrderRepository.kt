
package ru.vexa.client

import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

internal data class PassengerTariff(val id: String, val name: String, val cargo: Boolean,
    val minimum: Long?, val freeWait: Int?, val seatFee: Long?, val petFee: Long?)

object PassengerOrderRepository {

    private val CITY_CODE = BuildConfig.VEXA_CITY_CODE

    private val activeStatuses = setOf(
        "new",
        "accepted",
        "assigned",
        "arrived",
        "in_progress"
    )

    /**
     * Предварительно рассчитать стоимость поездки.
     *
     * Заказ не создаётся.
     * Сервер возвращает стоимость и расшифровку
     * динамического коэффициента.
     */
    suspend fun previewOrderPrice(
        requestedTariffId: String,
        customerName: String,
        pickupAddress: String,
        destinationAddress: String,
        pickupLatitude: Double,
        pickupLongitude: Double,
        destinationLatitude: Double,
        destinationLongitude: Double,
        paymentLabel: String,
        childSeat: Boolean,
        animalTransport: Boolean,
        cargoVehicle: String,
        cargoDescription: String,
        cargoLoaders: Int,
        pickupComment: String = ""
    ): JSONObject {
        val payload = buildOrderPayload(
            requestedTariffId = requestedTariffId,
            customerName = customerName,
            pickupAddress = pickupAddress,
            destinationAddress = destinationAddress,
            pickupLatitude = pickupLatitude,
            pickupLongitude = pickupLongitude,
            destinationLatitude = destinationLatitude,
            destinationLongitude = destinationLongitude,
            paymentLabel = paymentLabel,
            childSeat = childSeat,
            animalTransport = animalTransport,
            cargoVehicle = cargoVehicle,
            cargoDescription = cargoDescription,
            cargoLoaders = cargoLoaders,
            pickupComment = pickupComment
        )

        val response = ApiClient.previewOrderPrice(
            json = payload.toString()
        )

        return JSONObject(response)
    }

    /**
     * Создать заказ пассажира через API VEXA.
     *
     * Для создания заказа передаётся токен
     * предварительного расчёта стоимости.
     * Сервер проверяет токен и использует
     * подтверждённую стоимость.
     */
    suspend fun createOrder(
        requestedTariffId: String,
        customerName: String,
        pickupAddress: String,
        destinationAddress: String,
        pickupLatitude: Double,
        pickupLongitude: Double,
        destinationLatitude: Double,
        destinationLongitude: Double,
        paymentLabel: String,
        childSeat: Boolean,
        animalTransport: Boolean,
        cargoVehicle: String,
        cargoDescription: String,
        cargoLoaders: Int,
        priceQuoteToken: String,
        idempotencyKey: String = UUID.randomUUID().toString(),
        pickupComment: String = ""
    ): JSONObject {

        require(priceQuoteToken.isNotBlank()) {
            "Необходимо заново рассчитать стоимость заказа."
        }

        val payload = buildOrderPayload(
            requestedTariffId = requestedTariffId,
            customerName = customerName,
            pickupAddress = pickupAddress,
            destinationAddress = destinationAddress,
            pickupLatitude = pickupLatitude,
            pickupLongitude = pickupLongitude,
            destinationLatitude = destinationLatitude,
            destinationLongitude = destinationLongitude,
            paymentLabel = paymentLabel,
            childSeat = childSeat,
            animalTransport = animalTransport,
            cargoVehicle = cargoVehicle,
            cargoDescription = cargoDescription,
            cargoLoaders = cargoLoaders,
            pickupComment = pickupComment
        )

        payload.put("price_quote_token", priceQuoteToken)

        try {
            return JSONObject(ApiClient.sendOrder(json = payload.toString(), idempotencyKey = idempotencyKey))
        } catch (error: kotlinx.coroutines.CancellationException) {
            throw error
        } catch (error: Exception) {
            // Recover only uncertain transport / server outcomes, using this exact request key.
            if (error is ApiHttpException && error.statusCode < 500) throw error
            try {
                return JSONObject(ApiClient.getOrderByRequestKey(idempotencyKey))
            } catch (cancel: kotlinx.coroutines.CancellationException) {
                throw cancel
            } catch (_: Exception) {
                throw error
            }
        }
    }

    /**
     * Общая подготовка данных заказа.
     *
     * Используется как для предварительного расчёта,
     * так и для фактического оформления поездки.
     */
    private suspend fun buildOrderPayload(
        requestedTariffId: String,
        customerName: String,
        pickupAddress: String,
        destinationAddress: String,
        pickupLatitude: Double,
        pickupLongitude: Double,
        destinationLatitude: Double,
        destinationLongitude: Double,
        paymentLabel: String,
        childSeat: Boolean,
        animalTransport: Boolean,
        cargoVehicle: String,
        cargoDescription: String,
        cargoLoaders: Int,
        pickupComment: String = ""
    ): JSONObject {

        val phone = ApiClient.getPassengerPhone()
            ?: throw IllegalStateException(
                "Не найден подтверждённый номер телефона. Войдите в профиль."
            )

        if (ApiClient.getAccessToken().isNullOrBlank()) {
            throw IllegalStateException(
                "Необходимо войти в профиль VEXA."
            )
        }

        val normalizedName = customerName.trim()

        require(normalizedName.isNotBlank()) {
            "Укажите ваше имя."
        }

        require(pickupAddress.isNotBlank()) {
            "Укажите адрес подачи."
        }

        require(destinationAddress.isNotBlank()) {
            "Укажите адрес назначения."
        }

        val tariffsResponse = ApiClient.getTariffs(CITY_CODE)
        val tariffsJson = JSONObject(tariffsResponse)
        val tariffs = tariffsJson.optJSONArray("tariffs")
            ?: JSONArray()

        if (tariffs.length() == 0) {
            throw IllegalStateException(
                "В выбранном городе пока не настроены активные тарифы."
            )
        }

        val selectedTariff = findTariff(
            tariffs = tariffs,
            requestedTariffId = requestedTariffId
        )

        val tariffId = selectedTariff.optString("id")

        if (tariffId.isBlank()) {
            throw IllegalStateException(
                "У выбранного тарифа отсутствует идентификатор."
            )
        }

        val paymentMethod = when (paymentLabel.trim()) {
            "Наличные" -> "cash"
            "Перевод водителю" -> "driver_transfer"
            "Банковская карта" -> "card"
            "СБП" -> "sbp"
            else -> throw IllegalArgumentException(
                "Неизвестный способ оплаты: $paymentLabel"
            )
        }

        require(pickupComment.length <= 500) {
            "Комментарий к точке подачи слишком длинный (не более 500 символов)."
        }

        val cargoOrder = isCargoTariff(selectedTariff)

        return JSONObject().apply {
            put("city_code", CITY_CODE)
            put("tariff_id", tariffId)

            put("customer_name", normalizedName)
            put("customer_phone", phone)

            put("pickup_address", pickupAddress.trim())
            put("destination_address", destinationAddress.trim())

            put("pickup_latitude", pickupLatitude)
            put("pickup_longitude", pickupLongitude)
            put("destination_latitude", destinationLatitude)
            put("destination_longitude", destinationLongitude)

            put("payment_method", paymentMethod)
            put("comment", pickupComment.trim().takeIf { it.isNotBlank() } ?: JSONObject.NULL)

            put("child_seat", if (cargoOrder) false else childSeat)
            put(
                "animal_transport",
                if (cargoOrder) false else animalTransport
            )

            if (cargoOrder) {
                put("cargo_vehicle", cargoVehicle)
                put(
                    "cargo_description",
                    cargoDescription.trim().ifBlank {
                        JSONObject.NULL
                    }
                )
                put("cargo_loaders", cargoLoaders)
            } else {
                put("cargo_vehicle", JSONObject.NULL)
                put("cargo_description", JSONObject.NULL)
                put("cargo_loaders", 0)
            }
        }
    }

    /**
     * Получить последний заказ пассажира с сервера.
     *
     * Сервер возвращает заказы в порядке от новых к старым.
     * Поэтому первый элемент — последний созданный заказ.
     */
    suspend fun getLatestOrder(): JSONObject? {
        val response = ApiClient.getPassengerOrders()
        val orders = JSONArray(response)

        if (orders.length() == 0) {
            return null
        }

        return orders.optJSONObject(0)
    }

    /**
     * Получить последний активный заказ пассажира.
     *
     * Если активного заказа нет, возвращается null.
     */
    suspend fun getActiveOrder(): JSONObject? {
        val orders = JSONArray(ApiClient.getPassengerOrders(limit = 1, activeOnly = true))
        return orders.optJSONObject(0)?.takeIf { it.optString("status") in activeStatuses }
    }

    internal suspend fun cityTariffs(): List<PassengerTariff> {
        val rows = JSONObject(ApiClient.getTariffs(CITY_CODE)).getJSONArray("tariffs")
        return buildList {
            for (i in 0 until rows.length()) {
                val row = rows.optJSONObject(i) ?: continue
                val id = row.optString("id").trim()
                val title = row.optString("name").ifBlank { row.optString("code") }
                if (id.isNotBlank() && id != "null" && title.isNotBlank()) {
                    add(PassengerTariff(id, title, isCargoTariff(row),
                        row.optString("minimum_fare_kopecks").toLongOrNull(),
                        row.optString("free_wait_minutes").toIntOrNull(),
                        row.optString("child_seat_surcharge_kopecks").toLongOrNull(),
                        row.optString("animal_transport_surcharge_kopecks").toLongOrNull()))
                }
            }
        }.distinctBy { it.id }
    }

    private fun findTariff(
        tariffs: JSONArray,
        requestedTariffId: String
    ): JSONObject {

        for (i in 0 until tariffs.length()) {
            val row = tariffs.optJSONObject(i) ?: continue
            if (row.optString("id") == requestedTariffId) return row
        }

        val available = buildList {
            for (index in 0 until tariffs.length()) {
                val item = tariffs.optJSONObject(index)
                    ?: continue

                add(
                    item.optString("name").ifBlank {
                        item.optString("code")
                    }
                )
            }
        }

        throw IllegalArgumentException(
            "Выбранный тариф больше недоступен. " +
                "Доступные тарифы: ${available.joinToString(", ")}"
        )
    }

    private fun isCargoTariff(
        tariff: JSONObject
    ): Boolean {
        val values = listOf(
            tariff.optString("code"),
            tariff.optString("name"),
            tariff.optString("vehicle_class")
        )

        return values.any {
            val value = normalize(it)
            value.contains("груз") ||
                value.contains("cargo")
        }
    }

    private fun normalize(value: String): String {
        return value.trim()
            .lowercase()
            .replace(" ", "")
            .replace("+", "plus")
            .replace("-", "")
            .replace("_", "")
    }
}
