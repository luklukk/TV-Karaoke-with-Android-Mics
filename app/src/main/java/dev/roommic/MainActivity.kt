package dev.roommic

import android.Manifest.permission.*
import android.app.Activity
import android.content.*
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Color
import android.media.*
import android.os.*
import android.text.InputType
import android.view.*
import android.widget.*
import kotlin.math.*

class MainActivity:Activity(){
    private val tv by lazy { resources.configuration.uiMode and Configuration.UI_MODE_TYPE_MASK == Configuration.UI_MODE_TYPE_TELEVISION }
    private val modes=listOf("Local monitor","Send microphone","Receive & mix")
    private val discovery by lazy { Discovery(this) }
    private val handler=Handler(Looper.getMainLooper())
    private lateinit var panel:LinearLayout
    private lateinit var status:TextView
    private var shown:Session?=null
    private var update:()->Unit={}
    private var mode=0
    private var host=""
    private var secret=""
    private val mint=Color.rgb(97,239,198)
    private val tick=object:Runnable {
        override fun run(){
            if(Session.active!==shown) draw()
            if(shown==null)status.text=Session.message
            update()
            handler.postDelayed(this,150)
        }
    }
    override fun onCreate(state:Bundle?){
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        if(Build.VERSION.SDK_INT>=33){
            onBackInvokedDispatcher.registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT){
                val s=shown
                if(s!=null && !s.muted){s.muted=true;s.applyLevels()}
                else finish()
            }
        }
        mode=if(tv)2 else 1
        draw()
    }
    override fun onResume(){super.onResume();handler.post(tick)}
    override fun onPause(){discovery.close();handler.removeCallbacks(tick);super.onPause()}
    private fun dp(v:Int)=(v*resources.displayMetrics.density).toInt()
    private fun <T:View> add(v:T,height:Int=-2):T {
        panel.addView(v,LinearLayout.LayoutParams(-1,height).apply{bottomMargin=dp(6)})
        return v
    }
    private fun label(s:String,size:Int=16)=add(TextView(this).apply{
        text=s
        textSize=size.toFloat()
        setTextColor(if(size>19)mint else Color.rgb(213,224,239))
    })
    private fun button(s:String,action:()->Unit)=add(Button(this).apply{
        text=s
        isAllCaps=false
        textSize=18f
        setOnClickListener{action()}
    },dp(54))
    private fun select(name:String,items:List<String>,initial:Int=0):Spinner{
        label(name)
        return add(Spinner(this).apply{
            adapter=ArrayAdapter(context,android.R.layout.simple_spinner_dropdown_item,items)
            setSelection(initial)
        },dp(48))
    }
    private fun field(h:String,value:String)=add(EditText(this).apply{
        hint=h
        setText(value)
        inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        isSingleLine=true
        isSaveEnabled=false
    })
    private fun slider(title:String,value:Int,limit:Int=100,minValue:Int=0,change:(Int)->Unit):SeekBar {
        val l=label("$title  $value")
        return add(SeekBar(this).apply{
            max=limit
            min=minValue
            progress=value
            setOnSeekBarChangeListener(object:SeekBar.OnSeekBarChangeListener{
                override fun onStartTrackingTouch(s:SeekBar){}
                override fun onStopTrackingTouch(s:SeekBar){}
                override fun onProgressChanged(s:SeekBar,v:Int,user:Boolean){
                    l.text="$title  $v"
                    change(v)
                }
            })
        },dp(42))
    }
    private fun draw(){
        discovery.close()
        shown=Session.active
        if(tv && Build.VERSION.SDK_INT>=30)
            window.setPreferMinimalPostProcessing(shown?.config?.mode==2)
        update={}
        panel=LinearLayout(this).apply{
            orientation=LinearLayout.VERTICAL
            val x=dp(if(tv)48 else 20)
            setPadding(x,dp(38),x,dp(60))
        }
        setContentView(ScrollView(this).apply{
            setBackgroundColor(Color.rgb(12,18,29))
            addView(panel)
        })
        label("RoomMic   /   "+modes[shown?.config?.mode?:mode],23)
        status=label(Session.message)
        shown?.let{ live(it) } ?: setup()
    }
    private fun setup(){
        button("Switch mode  ›"){
            android.app.AlertDialog.Builder(this).setItems(modes.toTypedArray()){_,i->
                mode=i
                draw()
            }.show()
        }
        val am=getSystemService(AudioManager::class.java)
        val devices=am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).filter{
            it.type in setOf(AudioDeviceInfo.TYPE_WIRED_HEADPHONES,AudioDeviceInfo.TYPE_WIRED_HEADSET,
                AudioDeviceInfo.TYPE_USB_DEVICE,AudioDeviceInfo.TYPE_USB_HEADSET,AudioDeviceInfo.TYPE_USB_ACCESSORY,
                AudioDeviceInfo.TYPE_HDMI,AudioDeviceInfo.TYPE_HDMI_ARC,AudioDeviceInfo.TYPE_BUILTIN_SPEAKER)
        }
        val sink=if(mode!=1) select("Output · check route before unmuting",listOf("System media route")+
            devices.map{"${it.productName} · type ${it.type} · #${it.id}"}) else null
        val ip=if(mode==1)field("Receiver IPv4",host)else null
        if(ip!=null)button("Find receiver on LAN"){
            Session.message="Searching…"
            discovery.find{found->
                if(found!=null)ip.setText(found)
                Session.message=if(found==null)"Enter receiver IP manually" else "Verify address on receiver"
            }
        }
        val key=if(mode==1)field("Room code (e.g. K7P-4M9)",secret).apply{
            inputType=InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        } else null
        val profiles=listOf("Minimum","Balanced","Maximum stability","Custom")
        val profile=if(mode==0)select("Latency profile",profiles,1)
            else select("Latency profile",profiles+"S25 + onn · one burst",4)
        val start=button(if(mode==2)"Start receiver muted" else "Start mic capture · signal muted"){}
        label(if(mode==2)"Use a private LAN. Open KaraFun after starting." else
            "Capture continues with the screen off. Stop releases the mic. Use wired headphones for monitoring.")
        val preset=if(mode!=2)select("Input preset",listOf("Voice recognition","Unprocessed","Mic","Voice performance"),if(mode==1)3 else 0)else null
        val exclusive=if(mode!=2)add(CheckBox(this).apply{text="Request exclusive audio";isChecked=mode==1})else null
        val packet=if(mode==1)select("Packet duration (ms)",listOf("1","2","2.5","5","10"),3)else null
        val bursts=slider("Custom · bursts",2,8,1){}
        val depth=if(mode!=1)slider("Custom · queue target (ms)",8,80,1){}else null
        start.setOnClickListener{
            discovery.close()
            try{
                if(Session.pending!=null || Session.active!=null)return@setOnClickListener
                val permissions=mutableListOf<String>()
                if(mode!=2 && checkSelfPermission(RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED)
                    permissions.add(RECORD_AUDIO)
                if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED &&
                    !getPreferences(0).getBoolean("asked",false)){
                    permissions.add(POST_NOTIFICATIONS)
                    getPreferences(0).edit().putBoolean("asked",true).apply()
                }
                if(permissions.isNotEmpty()){
                    requestPermissions(permissions.toTypedArray(),1)
                    Session.message="After permissions, tap Start again"
                    return@setOnClickListener
                }
                if(mode==1){
                    host=ip!!.text.toString().trim()
                    privateAddress(host)
                    secret=normalizeRoomSecret(key!!.text.toString())
                    require(isValidRoomSecret(secret)){"Enter the room code (e.g. K7P-4M9)"}
                }
                val profileIndex=profile.selectedItemPosition
                val device=devices.getOrNull((sink?.selectedItemPosition?:0)-1)?.id?:0
                Session.pending=Config(mode,device,listOf(6,9,1,10)[preset?.selectedItemPosition?:0],
                    listOf(1,2,4,bursts.progress,1)[profileIndex],
                    48*listOf(1,if(mode==0)4 else 8,32,depth?.progress?:8,16)[profileIndex],
                    listOf(48,96,120,240,480)[packet?.selectedItemPosition?:2],
                    exclusive?.isChecked==true,host,if(mode==2)roomCode()else secret)
                Session.message="Starting…"
                startForegroundService(Intent(this,Session::class.java))
            }catch(e:Exception){
                Session.pending=null
                Session.message=e.message?:"Cannot start"
                Toast.makeText(this,Session.message,Toast.LENGTH_LONG).show()
            }
        }
    }
    private fun live(s:Session){
        val m=s.config.mode
        val toggle=button("Unmute"){
            s.muted=!s.muted
            s.applyLevels()
        }
        toggle.layoutParams.height=dp(80)
        toggle.textSize=23f
        toggle.requestFocus()
        button("Stop session"){s.finishSession("Stopped")}
        val net=label("")
        if(m==2){
            val addresses=localAddresses().joinToString()
            val formatted=if(s.config.key.length==32)s.config.key.chunked(4).joinToString(" ") else s.config.key
            val code=label("IPv4  $addresses\nRoom code  $formatted",20)
            button("Show / hide room code"){code.visibility=if(code.visibility==View.VISIBLE)View.GONE else View.VISIBLE}
        }
        val peaks=IntArray(2)
        val levels=mutableListOf<TextView>()
        val bars=mutableListOf<ProgressBar>()
        repeat(if(m==2)2 else 1){i->
            levels+=label("")
            bars+=add(ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal).apply{max=60},dp(12))
            if(m==2){
                slider("Channel ${i+1} %",s.volume[i]){s.volume[i]=it;s.applyLevels()}
                val b=button(""){}
                fun refresh(){b.text=if(s.silenced[i])"Enable channel ${i+1}" else "Mute channel ${i+1}"}
                b.setOnClickListener{s.silenced[i]=!s.silenced[i];s.applyLevels();refresh()}
                refresh()
            }
        }
        if(m!=2)slider("Input gain %",s.gain,250){s.gain=it;s.applyLevels()}
        if(m!=1)slider("Master %",s.master){s.master=it;s.applyLevels()}
        val details=button("Engine diagnostics"){}
        val info=label("",15).apply{visibility=View.GONE}
        details.setOnClickListener{info.visibility=if(info.visibility==View.VISIBLE)View.GONE else View.VISIBLE}
        slider("Requested audio bursts",s.bursts,8,1){s.bursts=it;Audio.resize(it)}
        if(m!=1)slider("Live target (ms)",s.depth/48,80,1){s.depth=it*48;s.applyLevels()}
        update={
            status.text=(if(m==2)"Receiver" else "Mic capturing") + if(s.muted)"  •  MUTED" else "  •  LIVE"
            toggle.text=if(s.muted)"Unmute" else "MUTE NOW"
            toggle.setTextColor(if(s.muted)mint else Color.rgb(255,118,111))
            net.text=s.link?.status?:"Direct · no network"
            val stats=Audio.stats(peaks)
            if(info.visibility==View.VISIBLE)info.text=stats+"Acoustic delay unknown · external test required"
            bars.indices.forEach{i->
                val db=(20*log10(max(1,peaks[i])/32768.0)).roundToInt()
                levels[i].text="#${i+1}   "+when{
                    peaks[i]>=32767->"CLIP"
                    db < -60 ->"—"
                    else->"$db dBFS"
                }
                bars[i].progress=60+db
            }
        }
    }
    override fun onKeyDown(code:Int,event:KeyEvent):Boolean{
        if(code==KeyEvent.KEYCODE_MEDIA_STOP || code==KeyEvent.KEYCODE_BUTTON_B || code==KeyEvent.KEYCODE_BACK && shown?.muted==false){
            shown?.let{it.muted=true;it.applyLevels();return true}
        }
        return super.onKeyDown(code,event)
    }
}
