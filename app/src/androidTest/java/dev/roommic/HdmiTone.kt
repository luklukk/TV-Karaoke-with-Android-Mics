package dev.roommic

import android.media.AudioDeviceInfo
import android.media.AudioManager
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*
import java.util.concurrent.locks.LockSupport
import kotlin.math.*

/** No mic or network. Three tapered tones through the same shared receiver output. */
class HdmiTone {
    @Test fun checkOutput(){
        Assume.assumeTrue(InstrumentationRegistry.getArguments().getString("hdmiTone")=="once")
        val ctx=InstrumentationRegistry.getInstrumentation().targetContext
        val am=ctx.getSystemService(AudioManager::class.java)
        val tones=listOf(523.25,659.25,783.99).mapIndexed{index,hz->
            ShortArray(24000){i->
                val taper=minOf(1.0,i/1200.0,(23999-i)/1200.0)
                ((7500+3000*index)*taper*sin(2*PI*hz*i/48000)).toInt().toShort()
            }
        }
        try{
            check(Audio.start(2,0,0,10,1,1152,false)==0)
            Thread.sleep(900)
            check(am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any{
                it.id==Audio.outputId() && it.type==AudioDeviceInfo.TYPE_HDMI
            })
            Audio.control(0.25f,1f,1f,0f,1152)
            val block=ShortArray(480)
            val start=System.nanoTime()
            repeat(520){n->
                val slot=n/140
                val offset=(n%140)*480
                if(slot<3 && offset<24000)tones[slot].copyInto(block,0,offset,offset+480)
                else block.fill(0)
                Audio.push(0,block)
                LockSupport.parkNanos(start+(n+1)*10000000L-System.nanoTime())
            }
            android.util.Log.i("RoomMicTone",Audio.stats(IntArray(2)))
            check(Audio.error()==0)
        }finally{ Audio.stop() }
    }
}
