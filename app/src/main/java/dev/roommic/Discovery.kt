package dev.roommic

import android.content.Context
import android.net.nsd.*
import android.os.Handler
import android.os.Looper
import java.net.Inet4Address

// DNS-SD advertises only the service endpoint. Trust comes from the displayed key.
@Suppress("DEPRECATION")
class Discovery(context:Context) {
    private val nsd=context.getSystemService(NsdManager::class.java)
    private val type="_roommic._udp."
    private val handler=Handler(Looper.getMainLooper())
    private var scan:NsdManager.DiscoveryListener?=null
    private var ad:NsdManager.RegistrationListener?=null

    fun advertise(){
        val info=NsdServiceInfo().apply{
            serviceName="RoomMic"
            serviceType=type
            port=PORT
        }
        val listener=object:NsdManager.RegistrationListener{
            override fun onRegistrationFailed(info:NsdServiceInfo,code:Int){}
            override fun onUnregistrationFailed(info:NsdServiceInfo,code:Int){}
            override fun onServiceRegistered(info:NsdServiceInfo){}
            override fun onServiceUnregistered(info:NsdServiceInfo){}
        }
        ad=listener
        runCatching{nsd.registerService(info,NsdManager.PROTOCOL_DNS_SD,listener)}
    }
    fun find(result:(String?)->Unit){
        close()
        val listener=object:NsdManager.DiscoveryListener{
            override fun onDiscoveryStarted(t:String){}
            override fun onDiscoveryStopped(t:String){}
            override fun onServiceLost(info:NsdServiceInfo){}
            override fun onStartDiscoveryFailed(t:String,c:Int){}
            override fun onStopDiscoveryFailed(t:String,c:Int){}
            override fun onServiceFound(info:NsdServiceInfo){
                val token=this
                runCatching{
                    nsd.resolveService(info,object:NsdManager.ResolveListener{
                        override fun onResolveFailed(i:NsdServiceInfo,c:Int){}
                        override fun onServiceResolved(i:NsdServiceInfo){
                            val ip=i.host
                            if(i.port==PORT && ip is Inet4Address && ip.isSiteLocalAddress){
                                handler.post{if(scan===token){close();result(ip.hostAddress)}}
                            }
                        }
                    })
                }
            }
        }
        scan=listener
        runCatching{nsd.discoverServices(type,NsdManager.PROTOCOL_DNS_SD,listener)}
        handler.postDelayed({if(scan===listener){close();result(null)}},5000)
    }
    fun close(){
        scan?.let{runCatching{nsd.stopServiceDiscovery(it)}}
        ad?.let{runCatching{nsd.unregisterService(it)}}
        scan=null
        ad=null
        handler.removeCallbacksAndMessages(null)
    }
}
