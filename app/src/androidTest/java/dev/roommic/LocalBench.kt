package dev.roommic

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*

/** Physical-device test. Never grants permission, unmutes, stores PCM or starts networking. */
class LocalBench {
    private external fun arm(silent:Boolean):Boolean
    private external fun result():String
    private val inst=InstrumentationRegistry.getInstrumentation()
    private val context=inst.targetContext
    private val args=InstrumentationRegistry.getArguments()
    private fun await(check:()->Boolean) {
        repeat(50){if(check())return;Thread.sleep(60)}
        error(Session.message)
    }
    @Test fun mutedSweep(){
        Assume.assumeTrue(args.getString("localBench")=="yes")
        check(context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)
        val am=context.getSystemService(AudioManager::class.java)
        val activity=inst.startActivitySync(Intent(context,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val tag="RoomMicBench"
        try{
            val routes=am.getDevices(AudioManager.GET_DEVICES_ALL).joinToString{"${it.id}=${it.type}"}
            Log.i(tag,"routes $routes raw="+am.getProperty(AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED))
            val plan=args.getString("plan")?:"6:0:2:4,6:1:2:4,9:0:2:4,9:1:2:4,1:0:2:4,1:1:2:4"
            for(entry in plan.split(",")){
                val (preset,exclusive,bursts,depth)=entry.split(":").map{it.toInt()}
                inst.runOnMainSync{
                    Session.pending=Config(0,0,preset,bursts,depth*48,120,exclusive==1,"","")
                    context.startForegroundService(Intent(context,Session::class.java))
                }
                await{Session.active!=null}
                Thread.sleep(1000)
                val probes=args.getString("probes","0").toInt()
                if(probes>0)for(i in 0..probes){
                    inst.runOnMainSync{
                        check(Session.active?.muted==true)
                        check(am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any{
                            it.id==Audio.outputId() && it.type==android.media.AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
                        })
                        check(am.getStreamVolume(AudioManager.STREAM_MUSIC)<=am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)/3)
                        check(arm(i==0))
                    }
                    Thread.sleep(310)
                    inst.runOnMainSync{Log.i(tag,"probe $entry $i "+result())}
                }
                repeat(args.getString("samples","40").toInt()){
                    inst.runOnMainSync{
                        check(Session.active?.muted==true){Session.message}
                        Log.i(tag,"$entry $it "+Audio.stats(IntArray(2)).trim().replace("\n"," | "))
                    }
                    Thread.sleep(97)
                }
                inst.runOnMainSync{Session.active?.finishSession("Stopped")}
                await{Session.active==null}
            }
        }finally{inst.runOnMainSync{Session.active?.finishSession("Stopped");activity.finish()}}
    }
}
