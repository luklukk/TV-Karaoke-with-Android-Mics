package dev.roommic

import android.content.Intent
import android.media.AudioManager
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*

/** Opt-in, two-device test. The receiver master and the phone microphone stay muted. */
class WirelessBench {
    private val inst=InstrumentationRegistry.getInstrumentation()
    private val ctx=inst.targetContext
    private val args=InstrumentationRegistry.getArguments()
    @Test fun stream(){
        val role=args.getString("wireless")
        Assume.assumeTrue(role in listOf("receiver","synthetic","muted"))
        val host=args.getString("host")!!
        privateAddress(host)
        val key=args.getString("room")!!
        require(key.matches(Regex("[a-f0-9]{32}")))
        val mode=if(role=="receiver")2 else 1
        val frames=args.getString("frames","120").toInt()
        require(frames in listOf(48,96,120,240,480))
        val depth=args.getString("depth","8").toInt()
        val cfg=Config(mode,0,10,args.getString("bursts","2").toInt(),depth*48,frames,mode==1,host,key)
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
            repeat(args.getString("seconds","15").toInt()*4){i->
                inst.runOnMainSync{
                    val session=Session.active
                    if(source==null)check(session?.muted==true){Session.message}
                    val link=checkNotNull(source?:session?.link)
                    check(link.failure==null){link.failure.orEmpty()}
                    val meters=IntArray(2)
                    val stats=if(session==null)"" else Audio.stats(meters).trim().replace("\n"," | ")
                    Log.i(tag,"$i "+link.status.replace("\n"," ")+" peak "+meters[0]+" "+stats)
                }
                Thread.sleep(250)
            }
        }finally{
            source?.shutdown()
            inst.runOnMainSync{Session.active?.finishSession("Stopped");activity.finish()}
            Thread.sleep(400)
        }
    }
}
