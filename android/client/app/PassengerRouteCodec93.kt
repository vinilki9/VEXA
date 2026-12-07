package ru.vexa.client

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.util.Base64

internal data class PassengerSavedRoute(val owner: String, val orderId: String?,
    val from: AddressResult, val to: AddressResult, val route: VexaRoute)
internal data class PassengerSavedTrip(val id: String, val from: AddressResult?, val to: AddressResult?,
    val entrance: String)

/** Compact, bounded, versioned device-cache format. Independent of Android UI and storage. */
internal object PassengerRouteCodec93 {
    private const val ROUTE_MAGIC = 0x56585201
    private const val TRIP_MAGIC = 0x56585401
    private const val MAX_ENCODED = 2_200_000
    private fun encode(write: (DataOutputStream) -> Unit): String {
        val bytes = ByteArrayOutputStream()
        DataOutputStream(bytes).use(write)
        return Base64.getEncoder().encodeToString(bytes.toByteArray())
    }
    private fun <T> decode(value: String?, read: (DataInputStream) -> T): T? = runCatching {
        require(value != null && value.length <= MAX_ENCODED)
        DataInputStream(ByteArrayInputStream(Base64.getDecoder().decode(value))).use {
            val result = read(it)
            require(it.read() == -1)
            result
        }
    }.getOrNull()
    private fun DataOutputStream.point(p: AddressResult?) {
        writeBoolean(p != null)
        if (p != null) {
            require(p.name.isNotBlank() && PassengerRouteRules93.validPoint(p.latitude, p.longitude))
            writeUTF(p.name.take(500)); writeDouble(p.latitude); writeDouble(p.longitude)
        }
    }
    private fun DataInputStream.point(): AddressResult? {
        if (!readBoolean()) return null
        val name = readUTF(); val lat = readDouble(); val lon = readDouble()
        require(name.isNotBlank() && name.length <= 500 && PassengerRouteRules93.validPoint(lat, lon))
        return AddressResult(name, lat, lon)
    }
    fun encodeRoute(value: PassengerSavedRoute): String {
        require(PassengerRouteRules93.validRoute(value.route))
        require(value.orderId == null || PassengerRouteRules93.validOrderId(value.orderId))
        return encode { out ->
            out.writeInt(ROUTE_MAGIC)
            out.writeUTF(value.orderId.orEmpty())
            out.point(value.from); out.point(value.to)
            out.writeDouble(value.route.meters); out.writeDouble(value.route.seconds); out.writeBoolean(value.route.offline)
            out.writeInt(value.route.line.size)
            value.route.line.forEach { out.writeDouble(it.latitude); out.writeDouble(it.longitude) }
        }
    }
    fun decodeRoute(value: String?, owner: String): PassengerSavedRoute? = decode(value) { input ->
        require(input.readInt() == ROUTE_MAGIC)
        val id = input.readUTF().ifBlank { null }
        require(id == null || PassengerRouteRules93.validOrderId(id))
        val from = requireNotNull(input.point()); val to = requireNotNull(input.point())
        val meters = input.readDouble(); val seconds = input.readDouble(); val offline = input.readBoolean()
        val size = input.readInt(); require(size in 2..PassengerRouteRules93.MAX_POINTS)
        val route = VexaRoute(List(size) { MapPoint(input.readDouble(), input.readDouble()) }, meters, seconds, offline)
        require(PassengerRouteRules93.validRoute(route))
        PassengerSavedRoute(owner, id, from, to, route)
    }
    fun encodeTrip(value: PassengerSavedTrip): String {
        require(PassengerRouteRules93.validOrderId(value.id))
        return encode { out ->
            out.writeInt(TRIP_MAGIC); out.writeUTF(value.id); out.point(value.from); out.point(value.to)
            out.writeUTF(value.entrance.take(12))
        }
    }
    fun decodeTrip(value: String?): PassengerSavedTrip? = decode(value) { input ->
        require(input.readInt() == TRIP_MAGIC)
        val id = input.readUTF(); require(PassengerRouteRules93.validOrderId(id))
        val from = input.point(); val to = input.point(); val entrance = input.readUTF()
        require(entrance.length <= 12)
        PassengerSavedTrip(id, from, to, entrance)
    }
}
