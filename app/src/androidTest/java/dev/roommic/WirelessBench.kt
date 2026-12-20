package dev.roommic

import android.content.Intent
import android.media.AudioManager
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*

/** Opt-in two-device test. Live mode requires an explicit, time-limited invocation. */
class WirelessBench {
    private val inst=InstrumentationRegistry.getInstrumentation()
    private val ctx=inst.targetContext
    private val args=InstrumentationRegistry.getArguments()
    @Test fun stream(){
        val role=args.getString("wireless")
        Assume.assumeTrue(role in listOf("receiver","synthetic","muted"))
        val host=args.getString("host")!!
        privateAddress(host)
        val probe=role=="muted" && args.getString("chirps")=="yes"
        val live=args.getString("audible")=="once"
        require(!probe || !live)
        val duration=args.getString("seconds","15").toInt()
        val key=if(live && role=="receiver"){
            // Only ciphertext crosses the legacy TV ADB link.
            val pub=android.util.Base64.decode(args.getString("pub"),android.util.Base64.DEFAULT)
            val rsa=java.security.KeyFactory.getInstance("RSA").generatePublic(java.security.spec.X509EncodedKeySpec(pub))
            val cipher=javax.crypto.Cipher.getInstance("RSA/ECB/OAEPWithSHA-256AndMGF1Padding")
            cipher.init(javax.crypto.Cipher.ENCRYPT_MODE,rsa,javax.crypto.spec.OAEPParameterSpec(
                "SHA-256","MGF1",java.security.spec.MGF1ParameterSpec.SHA256,javax.crypto.spec.PSource.PSpecified.DEFAULT))
            roomKey().also{
                val sealed=android.util.Base64.encodeToString(cipher.doFinal(it.toByteArray()),android.util.Base64.NO_WRAP)
                ctx.openFileOutput("sealed.bench",0).use{file->file.write(sealed.toByteArray())}
            }
        }else args.getString("room")!!
        if(live)require(duration in 1..45 && role!="synthetic")
        require(key.matches(Regex("[a-f0-9]{32}")))
        val mode=if(role=="receiver")2 else 1
        val frames=args.getString("frames","120").toInt()
        require(frames in listOf(48,96,120,240,480))
        val depth=args.getString("depth","8").toInt()
        val cfg=Config(mode,0,10,args.getString("bursts","2").toInt(),depth*48,frames,mode==1,host,key,probe)
        val activity=inst.startActivitySync(Intent(ctx,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        var source:Link?=null
        val tag="RoomMicWiFi"
        try{
            Log.i(tag,"begin $role $frames $depth")
            if(role=="synthetic"){
                var due=0L
                source=Link(cfg){samples->
                    val now=System.nanoTime()
                    if(now<due)0 else{
                        due=maxOf(now-5000000,due)+frames*1000000000L/48000
                        samples.fill(512)
                        samples.size
                    }
                }.also{it.start()}
            }else{
                inst.runOnMainSync{
                    Session.pending=cfg
                    ctx.startForegroundService(Intent(ctx,Session::class.java))
                }
                Thread.sleep(1200)
            }
            val am=ctx.getSystemService(AudioManager::class.java)
            Log.i(tag,"sinks "+am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).joinToString{"${it.id}=${it.type}"})
            val deadline=android.os.SystemClock.elapsedRealtime()+duration*1000L
            val analyzer=if(probe)LocalBench() else null
            var trial=-1
            var activated=false
            for(i in 0 until duration*4){
                if(android.os.SystemClock.elapsedRealtime()>=deadline)break
                inst.runOnMainSync{
                    val session=Session.active
                    if(source==null)check(session!=null){Session.message}
                    if(!live && session!=null)check(session.muted)
                    if(live && session!=null){
                        if(mode==2)check(am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any{
                            it.id==Audio.outputId() && it.type==android.media.AudioDeviceInfo.TYPE_HDMI
                        })
                        if(activated && session.muted)error("User muted")
                        if(!activated && (mode==2 || session.link?.status?.contains("RTT")==true)){
                            session.master=42
                            session.gain=args.getString("inputPercent","150").toInt().coerceIn(1,250)
                            session.muted=false
                            session.applyLevels()
                            activated=true
                            Log.i(tag,"live $role")
                        }
                    }
                    val link=checkNotNull(source?:session?.link)
                    check(link.failure==null){link.failure.orEmpty()}
                    if(analyzer!=null && i%3==0){
                        if(trial>=0)Log.i(tag,"chirp $trial "+analyzer.result())
                        if(i+3<duration*4){
                            trial++
                            check(analyzer.arm(trial==0))
                        }
                    }
                    val meters=IntArray(2)
                    val stats=if(session==null)"" else Audio.stats(meters).trim().replace("\n"," | ")
                    Log.i(tag,"$i "+link.status.replace("\n"," ")+" peak "+meters[0]+" "+stats)
                }
                Thread.sleep(250)
            }
        }finally{
            if(live && mode==2)ctx.deleteFile("sealed.bench")
            source?.shutdown()
            inst.runOnMainSync{Session.active?.finishSession("Stopped");activity.finish()}
            Thread.sleep(400)
        }
    }
}
