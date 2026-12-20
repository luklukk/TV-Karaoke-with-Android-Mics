package dev.roommic

import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.*

class OutputTest {
    private external fun measure(exclusive:Boolean,game:Boolean,channels:Int,integer:Boolean):String
    @Test fun sweep(){
        Assume.assumeTrue(InstrumentationRegistry.getArguments().getString("outputs")=="silent")
        System.loadLibrary("roommic")
        Log.i("RoomMicOut","begin")
        for(ex in listOf(false,true))for(game in listOf(false,true))
            for(ch in 1..2)for(i16 in listOf(false,true)){
                Log.i("RoomMicOut","ex=$ex game=$game ch=$ch i16=$i16 "+measure(ex,game,ch,i16))
            }
    }
}
