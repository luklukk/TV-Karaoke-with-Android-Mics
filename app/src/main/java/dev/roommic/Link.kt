package dev.roommic

import android.os.Process
import java.net.*
import java.nio.*
import java.security.SecureRandom
import java.util.concurrent.locks.LockSupport
import javax.crypto.Cipher
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.*

internal const val PORT=41748
private const val HEADER=20
private val sizes=setOf(48,96,120,240,480)

fun localAddresses()=runCatching {
    NetworkInterface.getNetworkInterfaces().toList().flatMap { it.inetAddresses.toList() }
        .filterIsInstance<Inet4Address>().filter{it.isSiteLocalAddress}.mapNotNull{it.hostAddress}
}.getOrDefault(emptyList())

fun privateAddress(host:String):InetAddress {
    val octets=host.split('.')
    require(octets.size==4 && octets.all{it.toIntOrNull() in 0..255}){"Use a private IPv4 address"}
    return InetAddress.getByAddress(ByteArray(4){octets[it].toInt().toByte()})
        .also{require(it.isSiteLocalAddress && octets.last().toInt() !in listOf(0,255)){"Use a private LAN host"}}
}

private const val CODE_ALPHABET="23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
private val KEY_SALT="roommic-v1".toByteArray(Charsets.UTF_8)
private const val KEY_ITERATIONS=10000

fun roomKey()=ByteArray(16).also{SecureRandom().nextBytes(it)}.joinToString(""){"%02x".format(it)}

fun roomCode():String {
    val rnd=ByteArray(6).also{SecureRandom().nextBytes(it)}
    val chars=CharArray(6){CODE_ALPHABET[rnd[it].toInt() and 31]}
    return "${chars[0]}${chars[1]}${chars[2]}-${chars[3]}${chars[4]}${chars[5]}"
}

fun normalizeRoomSecret(raw:String)=raw.replace(Regex("[\\s\\-:]+"),"").uppercase()

fun isValidRoomSecret(secret:String):Boolean {
    val clean=normalizeRoomSecret(secret)
    if(clean.length==32 && clean.all{it in '0'..'9' || it in 'A'..'F'}) return true
    return clean.length in 4..20 && clean.all{it in '0'..'9' || it in 'A'..'Z'}
}

fun deriveRoomKey(secret:String):ByteArray {
    val clean=normalizeRoomSecret(secret)
    if(clean.length==32 && clean.all{it in '0'..'9' || it in 'A'..'F'}){
        return clean.chunked(2).map{it.toInt(16).toByte()}.toByteArray()
    }
    require(clean.length in 4..20 && clean.all{it in '0'..'9' || it in 'A'..'Z'}){"Enter the room code (e.g. K7P-4M9)"}
    val spec=PBEKeySpec(clean.toCharArray(),KEY_SALT,KEY_ITERATIONS,128)
    return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).encoded
}

// All header integers are big endian. Only the PCM body is little endian.
class Link(private val cfg:Config, private val capture:(ShortArray)->Int=Audio::pull):Thread("RoomMic-UDP") {
    private val key=SecretKeySpec(deriveRoomKey(cfg.key),"AES")
    private val transport=java.nio.channels.DatagramChannel.open()
    private val socket=transport.socket()
    private val cipher=Cipher.getInstance("AES/GCM/NoPadding")
    private val bytes=ByteArray(1024)
    private val buf=ByteBuffer.wrap(bytes)
    private val packet=DatagramPacket(bytes,bytes.size)
    @Volatile private var lastAck = 0L
    @Volatile var receiptMs = 0
        private set
    fun hasReceipt(): Boolean {
        val time = lastAck
        return time != 0L && System.nanoTime() - time < 2_500_000_000L
    }

    @Volatile var status="Waiting for packets"
    @Volatile var failure:String?=null
    @Volatile private var done=false
    private val channels=arrayOfNulls<Channel>(2)
    private val retired=mutableSetOf<Long>()

    override fun run(){
        try {
            // Hint voice priority when the LAN honors DSCP. Delivery remains best effort.
            runCatching { socket.trafficClass=46 shl 2 }
            runCatching { Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_DISPLAY) }
            if(cfg.mode==1) sendAudio() else receiveAudio()
        }catch(e:Exception){
            if(!done)failure="Link stopped · "+(e.message?:e.javaClass.simpleName)
        }finally{socket.close()}
    }
    fun shutdown(){
        done=true
        socket.close()
        interrupt()
        join()
    }
    private fun sendAudio(){
        val peer=InetSocketAddress(privateAddress(cfg.host),PORT)
        socket.bind(InetSocketAddress(0))
        transport.configureBlocking(false)
        val id=SecureRandom().nextLong()
        val samples=ShortArray(cfg.packet)
        val pcm=ByteArray(samples.size*2)
        val view=ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        var seq=0
        var previous=0L
        val ack=ByteBuffer.allocate(40)
        val receipt=ByteArray(16)
        var sent=0L
        var gap=0L
        while(!done){
            ack.clear()
            if(sent!=0L && transport.receive(ack)==peer && ack.position()==16 && (0..15).all{ack.get(it)==receipt[it]}){
                val received = System.nanoTime()
                receiptMs = ((received - sent + 500_000L) / 1_000_000L).toInt()
                lastAck = received
                status="Receipt RTT "+ms(lastAck-sent)+" ms · send gap "+ms(gap)+" ms"
                sent=0
            }
            if(capture(samples)==0){ LockSupport.parkNanos(200000); continue }
            val now=System.nanoTime()
            buf.clear()
            buf.putLong(id).putInt(seq).putLong(seq.toLong()*samples.size)
            view.clear()
            view.put(samples)
            cipher.init(Cipher.ENCRYPT_MODE,key,GCMParameterSpec(128,bytes,0,12))
            cipher.updateAAD(bytes,0,HEADER)
            packet.length=HEADER+cipher.doFinal(pcm,0,pcm.size,bytes,HEADER)
            buf.position(0)
            buf.limit(packet.length)
            transport.send(buf,peer)
            if(seq%100==0){
                bytes.copyInto(receipt,0,packet.length-16,packet.length)
                sent=now
                gap=if(previous==0L)0 else now-previous
                if(now-lastAck>1500000000L || lastAck==0L)status="Sending · no recent receipt"
            }
            previous=now
            check(++seq>0){"Restart session"}
        }
    }
    private fun ms(ns:Long)="%.2f".format(ns/1e6)
    private inner class Channel(val id:Long,val source:SocketAddress,val frames:Int,var expected:Int){
        var received=0L
        var missing=0L
        var late=0L
        var last=0L
        var jitter=0.0
        val silence=ShortArray(frames)
        // Decode into the same storage on every packet. Queue.push copies synchronously.
        val decoded=ShortArray(frames)
        val reorder=ShortArray(frames)
        var held:ShortArray?=null
        var heldAt=0L
        fun flush(index:Int){
            held?.let {
                Audio.push(index,silence)
                missing++
                Audio.push(index,it)
                expected+=2
                held=null
            }
        }
        fun accept(index:Int,seq:Int,samples:ShortArray,now:Long):Boolean {
            if(seq<expected || (held!=null && seq==expected+1)){late++;return false}
            if(last!=0L)jitter+=(kotlin.math.abs((now-last)/1e6-frames/48.0)-jitter)/16
            last=now
            received++
            if(held!=null && seq>expected)flush(index)
            if(seq==expected+1){
                samples.copyInto(reorder)
                held=reorder
                heldAt=now
                return true
            }
            if(seq>expected){
                missing+=seq-expected
                repeat(minOf(2,seq-expected)){Audio.push(index,silence)}
            }
            Audio.push(index,samples)
            expected=seq+1
            held?.let{Audio.push(index,it); expected++; held=null}
            return true
        }
    }
    private fun receiveAudio(){
        socket.bind(InetSocketAddress(PORT))
        socket.soTimeout=3
        var report=0L
        val plain=ByteArray(960)
        val pcm=ByteBuffer.wrap(plain).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        while(!done){
            val now=System.nanoTime()
            channels.forEachIndexed{i,c->
                if(c!=null && c.held!=null && now-c.heldAt>c.frames*21000L)c.flush(i)
            }
            if(now-report>250000000L){
                report=now
                status=channels.mapIndexed{i,c->
                    if(c==null || now-c.last>1500000000L)"#${i+1} waiting"
                    else "#${i+1} ${c.source}  ${c.frames/48.0} ms PCM\n"+
                        "%.2f ms jitter · %.2f%% gaps · %d late".format(c.jitter,100.0*c.missing/(c.received+c.missing),c.late)
                }.joinToString("\n")
            }
            packet.length=bytes.size
            try{socket.receive(packet)}catch(_:SocketTimeoutException){continue}
            val frames=(packet.length-HEADER-16)/2
            if(!packet.address.isSiteLocalAddress || frames !in sizes || packet.length%2!=0)continue
            val id=buf.getLong(0)
            val seq=buf.getInt(8)
            if(seq<0 || id in retired || buf.getLong(12)!=seq.toLong()*frames)continue
            try{
                cipher.init(Cipher.DECRYPT_MODE,key,GCMParameterSpec(128,bytes,0,12))
                cipher.updateAAD(bytes,0,HEADER)
                cipher.doFinal(bytes,HEADER,packet.length-HEADER,plain,0)
            }catch(_:java.security.GeneralSecurityException){continue}
            val arrival=System.nanoTime()
            var index=channels.indexOfFirst{it?.id==id}
            if(index<0){
                index=channels.indexOfFirst{it==null || arrival-it.last>3000000000L}
                if(index<0 || retired.size>=1024)continue
                channels[index]?.let{retired+=it.id}
                channels[index]=Channel(id,packet.socketAddress,frames,seq)
            }
            val c=channels[index]!!
            if(c.frames!=frames || c.source!=packet.socketAddress)continue
            val samples=c.decoded
            pcm.position(0)
            pcm.get(samples)
            if(c.accept(index,seq,samples,arrival) && seq%100==0)
                socket.send(DatagramPacket(bytes,packet.length-16,16,packet.socketAddress))
        }
    }
}
