package dev.roommic

import android.content.Context
import android.net.nsd.*
import android.os.Handler
import android.os.Looper
import java.net.*

private const val DISCOVERY_PORT = 41747
private val DISCOVERY_PROBE = "ROOMMIC?".toByteArray(Charsets.US_ASCII)
private const val DISCOVERY_PREFIX = "ROOMMIC!$PORT "

// Discovery advertises only the service endpoint. Trust comes from the displayed room code.
@Suppress("DEPRECATION")
class Discovery(context: Context) {
    private val nsd = context.getSystemService(NsdManager::class.java)
    private val type = "_roommic._udp."
    private val handler = Handler(Looper.getMainLooper())
    private var scan: NsdManager.DiscoveryListener? = null
    private var ad: NsdManager.RegistrationListener? = null
    @Volatile private var searchToken = 0L
    @Volatile private var probeSocket: DatagramSocket? = null
    @Volatile private var beaconSocket: DatagramSocket? = null

    fun advertise() {
        close()
        val info = NsdServiceInfo().apply {
            serviceName = "RoomMic"
            serviceType = type
            port = PORT
        }
        val listener = object : NsdManager.RegistrationListener {
            override fun onRegistrationFailed(info: NsdServiceInfo, code: Int) {}
            override fun onUnregistrationFailed(info: NsdServiceInfo, code: Int) {}
            override fun onServiceRegistered(info: NsdServiceInfo) {}
            override fun onServiceUnregistered(info: NsdServiceInfo) {}
        }
        ad = listener
        runCatching { nsd.registerService(info, NsdManager.PROTOCOL_DNS_SD, listener) }
        startUdpBeacon()
    }

    fun find(result: (String?) -> Unit) {
        close()
        val token = ++searchToken
        fun deliver(ip: String?) {
            handler.post {
                if (searchToken == token) {
                    close()
                    result(ip)
                }
            }
        }

        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(t: String) {}
            override fun onDiscoveryStopped(t: String) {}
            override fun onServiceLost(info: NsdServiceInfo) {}
            override fun onStartDiscoveryFailed(t: String, c: Int) {}
            override fun onStopDiscoveryFailed(t: String, c: Int) {}
            override fun onServiceFound(info: NsdServiceInfo) {
                runCatching {
                    nsd.resolveService(info, object : NsdManager.ResolveListener {
                        override fun onResolveFailed(i: NsdServiceInfo, c: Int) {}
                        override fun onServiceResolved(i: NsdServiceInfo) {
                            val ip = i.host
                            if (i.port == PORT && ip is Inet4Address && ip.isSiteLocalAddress) {
                                deliver(ip.hostAddress)
                            }
                        }
                    })
                }
            }
        }
        scan = listener
        runCatching { nsd.discoverServices(type, NsdManager.PROTOCOL_DNS_SD, listener) }
        startUdpProbe(token, ::deliver)
        handler.postDelayed({ deliver(null) }, 4000)
    }

    private fun startUdpProbe(token: Long, deliver: (String?) -> Unit) {
        Thread({
            var sock: DatagramSocket? = null
            try {
                sock = DatagramSocket().apply {
                    broadcast = true
                    soTimeout = 350
                }
                probeSocket = sock
                val targets = broadcastTargets()
                val buf = ByteArray(128)
                val rx = DatagramPacket(buf, buf.size)
                for (attempt in 0 until 4) {
                    if (searchToken != token) break
                    for (dst in targets) {
                        runCatching {
                            sock.send(DatagramPacket(DISCOVERY_PROBE, DISCOVERY_PROBE.size, dst, DISCOVERY_PORT))
                        }
                    }
                    val deadline = System.nanoTime() + 650_000_000L
                    while (searchToken == token && System.nanoTime() < deadline) {
                        rx.length = buf.size
                        try {
                            sock.receive(rx)
                        } catch (_: SocketTimeoutException) {
                            continue
                        }
                        val from = rx.address
                        if (from !is Inet4Address || !from.isSiteLocalAddress) continue
                        val text = String(rx.data, rx.offset, rx.length, Charsets.US_ASCII).trim()
                        if (text.startsWith(DISCOVERY_PREFIX)) {
                            val announced = text.removePrefix(DISCOVERY_PREFIX).trim()
                            if (announced == from.hostAddress) {
                                deliver(announced)
                                return@Thread
                            }
                        }
                    }
                }
            } catch (_: Exception) {
                // Socket closed or network unavailable; NSD / timeout handles completion.
            } finally {
                if (probeSocket === sock) probeSocket = null
                runCatching { sock?.close() }
            }
        }, "RoomMic-Discovery").start()
    }

    private fun startUdpBeacon() {
        Thread({
            var sock: DatagramSocket? = null
            try {
                sock = DatagramSocket(null).apply {
                    reuseAddress = true
                    bind(InetSocketAddress(DISCOVERY_PORT))
                }
                beaconSocket = sock
                val buf = ByteArray(64)
                val rx = DatagramPacket(buf, buf.size)
                while (beaconSocket === sock && !sock.isClosed) {
                    rx.length = buf.size
                    sock.receive(rx)
                    val from = rx.address
                    if (from !is Inet4Address || !from.isSiteLocalAddress) continue
                    if (rx.length != DISCOVERY_PROBE.size) continue
                    if (!rx.data.copyOfRange(rx.offset, rx.offset + rx.length).contentEquals(DISCOVERY_PROBE)) continue
                    val localIp = localAddresses().firstOrNull() ?: continue
                    val reply = "$DISCOVERY_PREFIX$localIp".toByteArray(Charsets.US_ASCII)
                    runCatching {
                        sock.send(DatagramPacket(reply, reply.size, rx.socketAddress))
                    }
                }
            } catch (_: Exception) {
                // Non-fatal if port is already bound or closed on shutdown.
            } finally {
                if (beaconSocket === sock) beaconSocket = null
                runCatching { sock?.close() }
            }
        }, "RoomMic-Beacon").start()
    }

    private fun broadcastTargets(): List<InetAddress> {
        val out = linkedSetOf<InetAddress>()
        runCatching {
            for (iface in NetworkInterface.getNetworkInterfaces().toList()) {
                if (!iface.isUp || iface.isLoopback) continue
                for (ia in iface.interfaceAddresses) {
                    val addr = ia.address
                    val bcast = ia.broadcast
                    if (addr is Inet4Address && addr.isSiteLocalAddress && bcast is Inet4Address) {
                        out += bcast
                    }
                }
            }
        }
        runCatching { out += InetAddress.getByName("255.255.255.255") }
        return out.toList()
    }

    fun close() {
        searchToken++
        scan?.let { runCatching { nsd.stopServiceDiscovery(it) } }
        ad?.let { runCatching { nsd.unregisterService(it) } }
        scan = null
        ad = null
        probeSocket?.let { runCatching { it.close() } }
        probeSocket = null
        beaconSocket?.let { runCatching { it.close() } }
        beaconSocket = null
        handler.removeCallbacksAndMessages(null)
    }
}
