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
        // Native queue one acts as synthetic capture, queue zero receives.
        // Keep output and input closed for this test.
        assertEquals(0,Audio.start(3,0,0,6,2,384,false))
        val host=localAddresses().first()
        val rx=Link(cfg)
        val bad=Link(cfg.copy(mode=1,host=host,key=roomKey()))
        val tx=Link(cfg.copy(mode=1,host=host))
        try{
            rx.start()
            bad.start()
            Thread.sleep(200)
            repeat(120){Audio.push(1,ShortArray(120){8000});Thread.sleep(3)}
            assertFalse(rx.status.contains("PCM"))
            bad.shutdown()
            tx.start()
            repeat(220){Audio.push(1,ShortArray(120){8000});Thread.sleep(3)}
            assertNull(tx.failure)
            assertNull(rx.failure)
            assertTrue(rx.status,rx.status.contains("PCM"))
            assertTrue(tx.status,tx.status.contains("RTT"))
            val levels=IntArray(2)
            Audio.stats(levels)
            assertTrue(levels[0] in 7998..8000)
        }finally{
            tx.shutdown()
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
