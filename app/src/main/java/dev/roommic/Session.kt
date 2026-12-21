package dev.roommic

import android.app.*
import android.content.*
import android.content.pm.ServiceInfo.*
import android.media.*
import android.net.wifi.WifiManager
import android.os.*

object Audio {
    init { System.loadLibrary("roommic") }
    external fun start(mode:Int, mic:Int, sink:Int, preset:Int, bursts:Int, target:Int, exclusive:Boolean):Int
    external fun stop()
    external fun control(master:Float, gain:Float, a:Float, b:Float, target:Int)
    external fun stats(meters:IntArray):String
    external fun resize(bursts:Int)
    external fun outputId():Int
    external fun error():Int
    external fun pull(samples:ShortArray):Int
    external fun push(channel:Int, samples:ShortArray)
}

data class Config(val mode:Int, val sink:Int, val preset:Int, val bursts:Int,
                  val target:Int, val packet:Int, val exclusive:Boolean,
                  val host:String, val key:String, val probeOnly:Boolean=false)

class Session : Service() {
    companion object {
        var pending:Config?=null
        @Volatile var active:Session?=null
        var message="Stopped · microphone off"
    }
    lateinit var config:Config
    var muted=true
    var gain=100
    var master=20
    var volume=intArrayOf(75,75)
    val silenced=BooleanArray(2)
    var depth=0
    var bursts=2
    var link:Link?=null
    private val discovery by lazy { Discovery(this) }
    private var wake:PowerManager.WakeLock?=null
    private var wifi:WifiManager.WifiLock?=null
    private val handler=Handler(Looper.getMainLooper())
    private val monitor=object:Runnable {
        override fun run(){
            // Keep sending silence so a recovered receiver can acknowledge the link.
            // Recovery never re-enables a live microphone automatically.
            if (!muted && !canTransmit()) applyLevels()
            val error=Audio.error()
            val am=getSystemService(AudioManager::class.java)
            val output=Audio.outputId()
            val route=am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).find{it.id==output}
            val reason=when {
                output>0 && config.sink!=0 && output!=config.sink -> "Selected output unavailable"
                route?.type in listOf(7,8,23,26,27,30) -> "Disconnect Bluetooth audio"
                error!=0 -> "Audio disconnected ($error)"
                link?.failure!=null -> link?.failure
                config.mode!=2 && (am.isMicrophoneMute || am.mode==AudioManager.MODE_IN_CALL ||
                    am.mode==AudioManager.MODE_IN_COMMUNICATION) -> "Capture interrupted"
                else -> null
            }
            if(reason!=null) finishSession(reason) else handler.postDelayed(this,250)
        }
    }
    private val routes=object:AudioDeviceCallback(){
        override fun onAudioDevicesRemoved(devices:Array<out AudioDeviceInfo>){
            if(active===this@Session && devices.any{it.id==config.sink || (config.sink==0 && it.isSink && config.mode!=1)})
                finishSession("Output removed")
        }
    }
    override fun onBind(intent:Intent?)=null
    override fun onStartCommand(intent:Intent?,flags:Int,startId:Int):Int {
        if(intent?.action=="STOP"){
            finishSession("Stopped")
            return START_NOT_STICKY
        }
        if(active!=null)return START_NOT_STICKY
        config=pending ?: run { stopSelf(); return START_NOT_STICKY }
        pending=null
        try {
            val nm=getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(NotificationChannel("studio","Live session",NotificationManager.IMPORTANCE_LOW))
            val stop=PendingIntent.getService(this,0,Intent(this,Session::class.java).setAction("STOP"),PendingIntent.FLAG_IMMUTABLE)
            val open=PendingIntent.getActivity(this,0,Intent(this,MainActivity::class.java),PendingIntent.FLAG_IMMUTABLE)
            val note=Notification.Builder(this,"studio").setSmallIcon(R.drawable.mic)
                .setContentTitle(if(config.mode==2)"RoomMic · receiving" else "RoomMic · microphone capturing")
                .setContentText("Open controls or tap Stop to end session")
                .setContentIntent(open).setOngoing(true)
                .addAction(Notification.Action.Builder(null,"Stop",stop).build()).build()
            val captureType=if(Build.VERSION.SDK_INT>=30) FOREGROUND_SERVICE_TYPE_MICROPHONE else 0
            startForeground(1,note,when(config.mode){
                1->captureType
                2->FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
                else->captureType or FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
            })
            val am=getSystemService(AudioManager::class.java)
            val mic=if(config.mode==2)0 else am.getDevices(AudioManager.GET_DEVICES_INPUTS)
                .firstOrNull{it.type==AudioDeviceInfo.TYPE_BUILTIN_MIC}?.id ?: error("Built-in mic unavailable")
            bursts=config.bursts
            depth=config.target
            val code=Audio.start(if(config.mode==1 && config.probeOnly)4 else config.mode,mic,config.sink,config.preset,config.bursts,depth,config.exclusive)
            check(code>=0){"AAudio error $code · try shared or system output"}
            applyLevels()
            if(config.mode!=0){
                link=Link(config).also{it.start()}
                wifi=getSystemService(WifiManager::class.java)?.createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY,"RoomMic:link")?.apply{acquire()}
            }
            if(config.mode==2)discovery.advertise()
            wake=getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"RoomMic:audio").apply{acquire()}
            am.registerAudioDeviceCallback(routes,handler)
            active=this
            handler.post(monitor)
        }catch(e:Exception){ finishSession(e.message?:"Start failed") }
        return START_NOT_STICKY
    }
    private fun canTransmit() = config.mode != 1 || config.probeOnly || link?.hasReceipt() == true

    fun applyLevels(){
        if (!canTransmit()) muted = true
        fun channel(i:Int)=if(silenced[i])0f else volume[i]/100f
        Audio.control(if(muted)0f else if(config.mode==1)1f else master/100f,
            gain/100f,channel(0),channel(1),depth)
    }
    fun finishSession(reason:String){
        muted=true
        if(::config.isInitialized)applyLevels()
        message="$reason · stopping"
        stopSelf()
    }
    override fun onDestroy(){
        handler.removeCallbacksAndMessages(null)
        getSystemService(AudioManager::class.java).unregisterAudioDeviceCallback(routes)
        discovery.close()
        link?.shutdown()
        Audio.stop()
        if(wake?.isHeld==true)wake?.release()
        if(wifi?.isHeld==true)wifi?.release()
        active=null
        message=message.substringBefore(" · ")+" · microphone off"
        super.onDestroy()
    }
}
