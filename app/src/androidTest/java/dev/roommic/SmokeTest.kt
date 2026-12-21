package dev.roommic

import android.Manifest
import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*
import org.junit.Assert.*
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SmokeTest {
    private val inst=InstrumentationRegistry.getInstrumentation()
    private val context=inst.targetContext
    private val cfg=Config(2,0,6,2,384,120,false,"",roomKey())

    private fun waitUntil(check:()->Boolean){
        repeat(60){
            if(check())return
            Thread.sleep(100)
        }
        fail("Timeout: "+Session.message)
    }
    @Test fun loopback(){
        assumeVirtual()
        // Mode 3 allocates the native mixer queues with no device streams.
        assertEquals(0,Audio.start(3,0,0,6,2,384,false))
        val host=localAddresses().first()
        fun sender(level:Short, key:String=cfg.key)=Link(cfg.copy(mode=1,host=host,key=key)){
            java.util.concurrent.locks.LockSupport.parkNanos(2500000L)
            it.fill(level)
            it.size
        }
        val rx=Link(cfg)
        val bad=sender(24000,roomKey())
        val tx=sender(8000)
        val second=sender(16000)
        try{
            rx.start()
            bad.start()
            Thread.sleep(600)
            assertFalse(rx.status.contains("PCM"))
            assertNull(bad.failure)
            assertFalse(bad.hasReceipt())
            bad.shutdown()
            tx.start()
            waitUntil{tx.status.contains("RTT")}
            second.start()
            waitUntil{second.status.contains("RTT") && !rx.status.contains("waiting")}
            assertNull(tx.failure)
            assertNull(rx.failure)
            assertTrue(rx.status,rx.status.contains("PCM"))
            val levels=IntArray(2)
            Audio.stats(levels)
            assertEquals(8000,levels[0])
            assertEquals(16000,levels[1])
            assertTrue(tx.hasReceipt())
            tx.shutdown()
            waitUntil { !tx.hasReceipt() }
        }finally{
            tx.shutdown()
            second.shutdown()
            bad.shutdown()
            rx.shutdown()
            Audio.stop()
        }
    }
    @Test fun serviceModes(){
        assumeVirtual()
        inst.uiAutomation.grantRuntimePermission(context.packageName,Manifest.permission.RECORD_AUDIO)
        val activity=inst.startActivitySync(Intent(context,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        try{
            for(m in listOf(0,2,1)){
                inst.runOnMainSync{
                    Session.pending=cfg.copy(mode=m,host="10.0.2.15")
                    context.startForegroundService(Intent(context,Session::class.java))
                }
                waitUntil{Session.active!=null}
                Thread.sleep(600)
                inst.runOnMainSync{
                    val s=checkNotNull(Session.active){Session.message}
                    assertTrue(s.muted)
                    Audio.resize(3)
                    val stats=Audio.stats(IntArray(2))
                    assertTrue(stats,stats.contains("48000 Hz"))
                    assertEquals(0,Audio.error())
                    s.finishSession("Stopped")
                }
                waitUntil{Session.active==null}
            }
        }finally{inst.runOnMainSync{activity.finish()}}
    }
    private fun assumeVirtual()=Assume.assumeTrue(android.os.Build.PRODUCT.contains("sdk"))
}
