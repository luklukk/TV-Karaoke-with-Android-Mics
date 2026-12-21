package dev.roommic

import android.Manifest.permission.*
import android.app.Activity
import android.content.*
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.*
import android.os.*
import android.text.InputType
import android.view.*
import android.widget.*
import kotlin.math.*

class MainActivity : Activity() {
    private val tv by lazy {
        resources.configuration.uiMode and Configuration.UI_MODE_TYPE_MASK == Configuration.UI_MODE_TYPE_TELEVISION
    }
    private val modes = listOf("Local monitor", "Send microphone", "Receive & mix")
    private val discovery by lazy { Discovery(this) }
    private val handler = Handler(Looper.getMainLooper())
    private lateinit var panel: LinearLayout
    private lateinit var statusView: TextView
    private var shown: Session? = null
    private var update: () -> Unit = {}

    // Singer state
    private var mode = 1
    private var host = ""
    private var secret = ""
    private var themeIndex = 0
    private var activeIpInput: EditText? = null
    private var activeKeyInput: EditText? = null

    // Hidden developer controls state (defaults tuned to verified low-latency NUC karaoke config)
    private var devUnlocked = false
    private var devTapCount = 0
    private var devLastTapMs = 0L
    private var profileIndex = 0        // 0 = Minimum (1 burst)
    private var presetIndex = 3         // 3 = Voice performance (10)
    private var exclusiveAudio = true
    private var packetIndex = 1         // 1 = 2 ms (96 frames)
    private var customBursts = 2
    private var customDepthMs = 10

    // Palette
    private val bgTop = Color.rgb(9, 13, 24)
    private val bgMid = Color.rgb(19, 16, 38)
    private val bgBot = Color.rgb(10, 20, 30)
    private val cardBg = Color.rgb(20, 27, 43)
    private val cardBorder = Color.rgb(44, 57, 84)
    private val inputBg = Color.rgb(12, 17, 29)
    private val textPrimary = Color.rgb(238, 244, 255)
    private val textMuted = Color.rgb(154, 169, 194)
    private val coral = Color.rgb(255, 112, 112)
    private val amber = Color.rgb(255, 204, 102)

    private val tick = object : Runnable {
        override fun run() {
            if (Session.active !== shown) draw()
            if (shown == null && ::statusView.isInitialized) {
                val msg = Session.message
                val quiet = msg.startsWith("Stopped")
                statusView.text = if (quiet) "" else msg
                statusView.visibility = if (quiet) View.GONE else View.VISIBLE
            }
            update()
            handler.postDelayed(this, if (shown != null) 50L else 150L)
        }
    }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        @Suppress("DEPRECATION")
        run {
            window.statusBarColor = bgTop
            window.navigationBarColor = bgBot
        }
        val prefs = getPreferences(0)
        host = prefs.getString("last_host", "") ?: ""
        themeIndex = prefs.getInt("mic_theme", 0).coerceIn(0, MIC_THEMES.lastIndex)
        devUnlocked = prefs.getBoolean("dev_unlocked", false)

        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT
            ) {
                val s = shown
                if (s != null && !s.muted) {
                    s.muted = true
                    s.applyLevels()
                } else {
                    finish()
                }
            }
        }
        mode = if (tv) 2 else 1
        draw()
    }

    override fun onResume() {
        super.onResume()
        handler.post(tick)
    }

    override fun onPause() {
        discovery.close()
        handler.removeCallbacks(tick)
        super.onPause()
    }

    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    private fun theme() = MIC_THEMES[themeIndex]

    private fun roundedBox(fill: Int, strokeColor: Int = Color.TRANSPARENT, strokeDp: Int = 1, radiusDp: Int = 16) =
        GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
            setColor(fill)
            if (strokeColor != Color.TRANSPARENT) setStroke(dp(strokeDp), strokeColor)
        }

    private fun gradientPill(c1: Int, c2: Int, radiusDp: Int = 28) =
        GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, intArrayOf(c1, c2)).apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = dp(radiusDp).toFloat()
        }

    private fun stageBackdrop() =
        GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(bgTop, bgMid, bgBot))

    private fun handleDevSecretTap() {
        val now = SystemClock.uptimeMillis()
        if (now - devLastTapMs > 2500L) devTapCount = 0
        devLastTapMs = now
        devTapCount++
        if (devUnlocked) {
            if (devTapCount >= 3) {
                devTapCount = 0
                setDevUnlocked(false)
            }
            return
        }
        when {
            devTapCount >= 5 -> {
                devTapCount = 0
                setDevUnlocked(true)
            }
            devTapCount >= 3 -> {
                val left = 5 - devTapCount
                Toast.makeText(this, "$left more tap${if (left == 1) "" else "s"} for dev settings", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun setDevUnlocked(unlocked: Boolean) {
        devUnlocked = unlocked
        getPreferences(0).edit().putBoolean("dev_unlocked", unlocked).apply()
        if (!unlocked && !tv) {
            // Restore singer defaults cleanly when locking dev mode
            mode = 1
            profileIndex = 0
            presetIndex = 3
            exclusiveAudio = true
            packetIndex = 1
        }
        Toast.makeText(
            this,
            if (unlocked) "Developer settings unlocked" else "Developer settings hidden",
            Toast.LENGTH_SHORT
        ).show()
        draw()
    }

    private fun setThemeIndex(index: Int) {
        themeIndex = index.coerceIn(0, MIC_THEMES.lastIndex)
        getPreferences(0).edit().putInt("mic_theme", themeIndex).apply()
    }

    private fun buildHeader(subtitle: String): LinearLayout {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(8), dp(4), dp(8), dp(8))
            isClickable = true
            setOnClickListener { handleDevSecretTap() }
        }
        val titleRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        titleRow.addView(TextView(this).apply {
            text = "RoomMic"
            textSize = 28f
            typeface = Typeface.create("sans-serif-black", Typeface.BOLD)
            setTextColor(textPrimary)
            letterSpacing = -0.03f
        })
        if (devUnlocked) {
            titleRow.addView(TextView(this).apply {
                text = "DEV"
                textSize = 11f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(Color.rgb(12, 18, 29))
                background = roundedBox(amber, radiusDp = 8)
                setPadding(dp(7), dp(2), dp(7), dp(2))
            }, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dp(8) })
        }
        box.addView(titleRow)
        box.addView(TextView(this).apply {
            text = subtitle
            textSize = 12f
            typeface = Typeface.DEFAULT_BOLD
            letterSpacing = 0.18f
            setTextColor(theme().primary)
        }, LinearLayout.LayoutParams(-2, -2).apply { topMargin = dp(2) })
        return box
    }

    private fun buildThemeDots(onPicked: (Int) -> Unit): LinearLayout {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        val dots = mutableListOf<View>()
        fun refreshDots() {
            dots.forEachIndexed { i, v ->
                val t = MIC_THEMES[i]
                v.background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(t.primary)
                    if (i == themeIndex) setStroke(dp(3), Color.WHITE)
                    else setStroke(dp(1), Color.argb(90, 255, 255, 255))
                }
                v.alpha = if (i == themeIndex) 1f else 0.55f
            }
        }
        MIC_THEMES.forEachIndexed { idx, t ->
            val dot = View(this).apply {
                contentDescription = "${t.name} mic color"
                isClickable = true
                isFocusable = true
                setOnClickListener {
                    setThemeIndex(idx)
                    refreshDots()
                    onPicked(idx)
                }
            }
            dots += dot
            row.addView(dot, LinearLayout.LayoutParams(dp(26), dp(26)).apply {
                marginStart = dp(7)
                marginEnd = dp(7)
            })
        }
        refreshDots()
        return row
    }

    private fun makeCard(container: LinearLayout, strokeColor: Int = cardBorder): LinearLayout {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = roundedBox(cardBg, strokeColor, 1, 20)
            setPadding(dp(18), dp(16), dp(18), dp(16))
        }
        container.addView(card, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
        return card
    }

    private fun fieldLabel(parent: LinearLayout, text: String) {
        parent.addView(TextView(this).apply {
            this.text = text
            textSize = 11f
            typeface = Typeface.DEFAULT_BOLD
            letterSpacing = 0.14f
            setTextColor(textMuted)
        }, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(6) })
    }

    private fun styledInput(hintText: String, initial: String): EditText = EditText(this).apply {
        hint = hintText
        setText(initial)
        setTextColor(textPrimary)
        setHintTextColor(Color.rgb(92, 108, 134))
        background = roundedBox(inputBg, cardBorder, 1, 14)
        setPadding(dp(14), dp(12), dp(14), dp(12))
        textSize = 17f
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        isSingleLine = true
        isSaveEnabled = false
    }

    private fun styledButton(
        parent: LinearLayout,
        labelText: String,
        bg: GradientDrawable,
        fg: Int,
        heightDp: Int = 52,
        action: () -> Unit
    ): Button = Button(this).apply {
        text = labelText
        isAllCaps = false
        textSize = 17f
        typeface = Typeface.DEFAULT_BOLD
        setTextColor(fg)
        background = bg
        stateListAnimator = null
        setPadding(dp(16), 0, dp(16), 0)
        setOnClickListener { action() }
    }.also {
        parent.addView(it, LinearLayout.LayoutParams(-1, dp(heightDp)).apply { bottomMargin = dp(8) })
    }

    private fun devSelect(parent: LinearLayout, title: String, items: List<String>, initial: Int, onChange: (Int) -> Unit): Spinner {
        fieldLabel(parent, title.uppercase())
        return Spinner(this).apply {
            adapter = ArrayAdapter(context, android.R.layout.simple_spinner_dropdown_item, items)
            setSelection(initial.coerceIn(0, items.lastIndex))
            background = roundedBox(inputBg, cardBorder, 1, 12)
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) = onChange(pos)
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        }.also {
            parent.addView(it, LinearLayout.LayoutParams(-1, dp(46)).apply { bottomMargin = dp(10) })
        }
    }

    private fun devSlider(
        parent: LinearLayout,
        title: String,
        value: Int,
        maxVal: Int = 100,
        minVal: Int = 0,
        suffix: String = "",
        change: (Int) -> Unit
    ): SeekBar {
        val lbl = TextView(this).apply {
            text = "$title  $value$suffix"
            textSize = 14f
            setTextColor(textPrimary)
        }
        parent.addView(lbl, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(4) })
        return SeekBar(this).apply {
            max = maxVal
            min = minVal
            progress = value.coerceIn(minVal, maxVal)
            progressTintList = ColorStateList.valueOf(theme().primary)
            thumbTintList = ColorStateList.valueOf(theme().primary)
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onStartTrackingTouch(s: SeekBar) {}
                override fun onStopTrackingTouch(s: SeekBar) {}
                override fun onProgressChanged(s: SeekBar, v: Int, user: Boolean) {
                    lbl.text = "$title  $v$suffix"
                    change(v)
                }
            })
        }.also {
            parent.addView(it, LinearLayout.LayoutParams(-1, dp(36)).apply { bottomMargin = dp(10) })
        }
    }

    private fun captureDraftInputs() {
        activeIpInput?.let { host = it.text.toString().trim() }
        activeKeyInput?.let { secret = it.text.toString().trim() }
    }

    private fun draw() {
        captureDraftInputs()
        activeIpInput = null
        activeKeyInput = null
        discovery.close()
        shown = Session.active
        if (shown != null) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        if (tv && Build.VERSION.SDK_INT >= 30) {
            window.setPreferMinimalPostProcessing(shown?.config?.mode == 2)
        }
        update = {}
        panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val x = dp(if (tv) 48 else 20)
            setPadding(x, dp(24), x, dp(36))
        }
        val scroll = ScrollView(this).apply {
            background = stageBackdrop()
            isFillViewport = true
            addView(panel)
        }
        val baseX = dp(if (tv) 48 else 20)
        val baseTop = dp(18)
        val baseBot = dp(28)
        scroll.setOnApplyWindowInsetsListener { _, insets ->
            if (Build.VERSION.SDK_INT >= 30) {
                val bars = insets.getInsets(
                    WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime()
                )
                panel.setPadding(baseX + bars.left, baseTop + bars.top, baseX + bars.right, baseBot + bars.bottom)
            }
            insets
        }
        setContentView(scroll)
        scroll.requestApplyInsets()

        shown?.let { s ->
            if (s.config.mode == 1) drawSingerStage(s) else drawLegacyLive(s)
        } ?: drawSetup()
    }

    private fun drawSetup() {
        val subtitle = when {
            tv || mode == 2 -> "RECEIVE & MIX"
            mode == 0 -> "LOCAL MONITOR"
            else -> "KARAOKE STAGE MIC"
        }
        panel.addView(buildHeader(subtitle), LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(6) })

        // Fun karaoke mic hero preview for singers (compact so join card stays above the fold)
        var previewMic: KaraokeMicView? = null
        if (!tv && mode == 1) {
            previewMic = KaraokeMicView(this).apply {
                this.themeIndex = this@MainActivity.themeIndex
                setStagePreview(true)
                contentDescription = "RoomMic karaoke microphone preview"
                setOnClickListener { handleDevSecretTap() }
            }
            panel.addView(previewMic, LinearLayout.LayoutParams(dp(140), dp(156)).apply {
                gravity = Gravity.CENTER_HORIZONTAL
                bottomMargin = dp(6)
            })
            panel.addView(buildThemeDots { idx ->
                previewMic?.themeIndex = idx
                draw()
            }, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })
        }

        statusView = TextView(this).apply {
            textSize = 14f
            gravity = Gravity.CENTER
            setTextColor(amber)
            background = roundedBox(Color.rgb(42, 33, 24), Color.rgb(122, 92, 46), 1, 12)
            setPadding(dp(12), dp(8), dp(12), dp(8))
            val quiet = Session.message.startsWith("Stopped")
            text = if (quiet) "" else Session.message
            visibility = if (quiet) View.GONE else View.VISIBLE
        }
        panel.addView(statusView, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })

        val am = getSystemService(AudioManager::class.java)
        val devices = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).filter {
            it.type in setOf(
                AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_WIRED_HEADSET,
                AudioDeviceInfo.TYPE_USB_DEVICE, AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_USB_ACCESSORY,
                AudioDeviceInfo.TYPE_HDMI, AudioDeviceInfo.TYPE_HDMI_ARC, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER
            )
        }

        // Primary Singer / Join Card
        val joinCard = makeCard(panel, Color.argb(120, Color.red(theme().primary), Color.green(theme().primary), Color.blue(theme().primary)))

        var sinkSpinner: Spinner? = null
        if (mode != 1) {
            sinkSpinner = devSelect(
                joinCard,
                "Audio output",
                listOf("System media route") + devices.map { "${it.productName} · #${it.id}" },
                0
            ) {}
        }

        var ipInput: EditText? = null
        var keyInput: EditText? = null
        if (mode == 1) {
            fieldLabel(joinCard, "STAGE / RECEIVER IP")
            val ipRow = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            val ipField = styledInput("192.168.x.x", host)
            ipInput = ipField
            activeIpInput = ipField
            ipRow.addView(ipField, LinearLayout.LayoutParams(0, -2, 1f))
            val findBtn = Button(this).apply {
                text = "Find"
                isAllCaps = false
                textSize = 15f
                typeface = Typeface.DEFAULT_BOLD
                setTextColor(theme().primary)
                background = roundedBox(Color.rgb(24, 36, 54), theme().primary, 1, 14)
                stateListAnimator = null
                setPadding(dp(16), 0, dp(16), 0)
                setOnClickListener {
                    Session.message = "Searching Wi-Fi for stage…"
                    statusView.text = Session.message
                    statusView.visibility = View.VISIBLE
                    discovery.find { found ->
                        if (found != null) ipField.setText(found)
                        Session.message = if (found == null) "Enter receiver IP manually" else "Stage found ($found)"
                        statusView.text = Session.message
                        statusView.visibility = View.VISIBLE
                    }
                }
            }
            ipRow.addView(findBtn, LinearLayout.LayoutParams(-2, dp(48)).apply { leftMargin = dp(8) })
            joinCard.addView(ipRow, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(14) })

            fieldLabel(joinCard, "ROOM CODE")
            keyInput = styledInput("K7P-4M9", secret).apply {
                gravity = Gravity.CENTER
                textSize = 23f
                typeface = Typeface.MONOSPACE
                letterSpacing = 0.16f
                setTextColor(theme().primary)
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            }
            activeKeyInput = keyInput
            joinCard.addView(keyInput, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(18) })
        }

        val ctaText = when (mode) {
            1 -> "Grab the Mic"
            2 -> "Start Receiver (Muted)"
            else -> "Start Local Monitor"
        }
        styledButton(
            joinCard,
            ctaText,
            gradientPill(theme().primary, theme().secondary, 28),
            Color.rgb(9, 15, 24),
            56
        ) {
            discovery.close()
            try {
                if (Session.pending != null || Session.active != null) return@styledButton
                val permissions = mutableListOf<String>()
                if (mode != 2 && checkSelfPermission(RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                    permissions.add(RECORD_AUDIO)
                }
                if (Build.VERSION.SDK_INT >= 33 &&
                    checkSelfPermission(POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED &&
                    !getPreferences(0).getBoolean("asked", false)
                ) {
                    permissions.add(POST_NOTIFICATIONS)
                    getPreferences(0).edit().putBoolean("asked", true).apply()
                }
                if (permissions.isNotEmpty()) {
                    requestPermissions(permissions.toTypedArray(), 1)
                    Session.message = "Allow microphone access, then tap Grab the Mic again"
                    return@styledButton
                }
                if (mode == 1) {
                    host = ipInput!!.text.toString().trim()
                    privateAddress(host)
                    secret = normalizeRoomSecret(keyInput!!.text.toString())
                    require(isValidRoomSecret(secret)) { "Enter the 6-character room code" }
                    getPreferences(0).edit().putString("last_host", host).apply()
                }
                val device = devices.getOrNull((sinkSpinner?.selectedItemPosition ?: 0) - 1)?.id ?: 0
                val chosenBursts = listOf(1, 2, 4, customBursts, 1)[profileIndex]
                val chosenTarget = 48 * listOf(1, if (mode == 0) 4 else 8, 32, customDepthMs, 16)[profileIndex]
                val chosenPreset = listOf(6, 9, 1, 10)[presetIndex]
                val chosenPacket = listOf(48, 96, 120, 240, 480)[packetIndex]
                Session.pending = Config(
                    mode, device, chosenPreset, chosenBursts, chosenTarget, chosenPacket,
                    exclusiveAudio, host, if (mode == 2) roomCode() else secret
                )
                Session.message = "Connecting to stage…"
                startForegroundService(Intent(this, Session::class.java))
            } catch (e: Exception) {
                Session.pending = null
                Session.message = e.message ?: "Cannot start"
                Toast.makeText(this, Session.message, Toast.LENGTH_LONG).show()
            }
        }

        joinCard.addView(TextView(this).apply {
            text = if (mode == 1) "Starts muted · tap the mic on stage when you're ready to sing"
            else "Use a private Wi-Fi LAN · starts muted for speaker safety"
            textSize = 12f
            gravity = Gravity.CENTER
            setTextColor(textMuted)
        }, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(4) })

        // Hidden Developer Settings (only shown after 5 taps on RoomMic title, or on TV)
        if (devUnlocked || tv) {
            val devCard = makeCard(panel, Color.rgb(92, 76, 48))
            val devHeader = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            devHeader.addView(TextView(this).apply {
                text = "DEVELOPER SETTINGS"
                textSize = 12f
                typeface = Typeface.DEFAULT_BOLD
                letterSpacing = 0.14f
                setTextColor(amber)
            }, LinearLayout.LayoutParams(0, -2, 1f))
            if (!tv) {
                devHeader.addView(Button(this).apply {
                    text = "Hide dev"
                    isAllCaps = false
                    textSize = 12f
                    setTextColor(amber)
                    background = roundedBox(Color.rgb(38, 32, 22), Color.rgb(122, 92, 46), 1, 10)
                    stateListAnimator = null
                    setPadding(dp(12), 0, dp(12), 0)
                    setOnClickListener { setDevUnlocked(false) }
                }, LinearLayout.LayoutParams(-2, dp(32)))
            }
            devCard.addView(devHeader, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })

            devSelect(devCard, "Mode", modes, mode) { pos ->
                if (pos != mode) {
                    mode = pos
                    draw()
                }
            }
            val profiles = listOf("Minimum (1 burst)", "Balanced", "Maximum stability", "Custom", "S25 + onn · one burst")
            devSelect(devCard, "Latency profile", profiles, profileIndex) { profileIndex = it }

            if (mode != 2) {
                devSelect(
                    devCard,
                    "Input preset",
                    listOf("Voice recognition", "Unprocessed", "Mic", "Voice performance"),
                    presetIndex
                ) { presetIndex = it }
                devCard.addView(CheckBox(this).apply {
                    text = "Request exclusive AAudio"
                    setTextColor(textPrimary)
                    isChecked = exclusiveAudio
                    buttonTintList = ColorStateList.valueOf(theme().primary)
                    setOnCheckedChangeListener { _, checked -> exclusiveAudio = checked }
                }, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })
            }
            if (mode == 1) {
                devSelect(
                    devCard,
                    "Packet duration (ms)",
                    listOf("1 ms (48f)", "2 ms (96f)", "2.5 ms (120f)", "5 ms (240f)", "10 ms (480f)"),
                    packetIndex
                ) { packetIndex = it }
            }
            devSlider(devCard, "Custom · bursts", customBursts, 8, 1) { customBursts = it }
            if (mode != 1) {
                devSlider(devCard, "Custom · queue target", customDepthMs, 80, 1, " ms") { customDepthMs = it }
            }
        }
    }

    private fun drawSingerStage(s: Session) {
        panel.addView(buildHeader("KARAOKE STAGE MIC"), LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(6) })

        // Compact live connection + state pills
        val pillRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        statusView = TextView(this).apply {
            textSize = 13f
            typeface = Typeface.DEFAULT_BOLD
            letterSpacing = 0.08f
            setPadding(dp(14), dp(6), dp(14), dp(6))
        }
        val linkBadge = TextView(this).apply {
            textSize = 13f
            typeface = Typeface.DEFAULT_BOLD
            setPadding(dp(12), dp(6), dp(12), dp(6))
            setTextColor(amber)
            background = roundedBox(Color.rgb(26, 33, 48), cardBorder, 1, 20)
            text = "Connecting…"
        }
        pillRow.addView(statusView, LinearLayout.LayoutParams(-2, -2).apply { rightMargin = dp(8) })
        pillRow.addView(linkBadge, LinearLayout.LayoutParams(-2, -2))
        panel.addView(pillRow, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) })

        // Centerpiece interactive handheld karaoke microphone
        val micView = KaraokeMicView(this).apply {
            this.themeIndex = this@MainActivity.themeIndex
        }
        fun toggleMute() {
            s.muted = !s.muted
            s.applyLevels()
            micView.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP)
            micView.animate().scaleX(0.94f).scaleY(0.94f).setDuration(70).withEndAction {
                micView.animate().scaleX(1f).scaleY(1f).setDuration(120).start()
            }.start()
        }
        micView.setOnClickListener { toggleMute() }
        panel.addView(micView, LinearLayout.LayoutParams(dp(250), dp(285)).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            bottomMargin = dp(4)
        })

        // Singer neon glow theme picker
        panel.addView(buildThemeDots { idx ->
            micView.themeIndex = idx
            draw()
        }, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })

        // Subtle clip hint (hidden unless clipping)
        val clipNotice = TextView(this).apply {
            text = "Too loud · hold mic slightly farther"
            textSize = 13f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setTextColor(coral)
            visibility = View.INVISIBLE
        }
        panel.addView(clipNotice, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })

        // Big unmistakable Sing / Mute toggle button
        val mainToggle = styledButton(
            panel,
            "TAP TO SING",
            gradientPill(theme().primary, theme().secondary, 30),
            Color.rgb(9, 15, 24),
            64
        ) { toggleMute() }
        mainToggle.textSize = 20f

        // Compact action row: Mic settings toggle (keeps Mic boost safe from accidental bumps) + Leave Stage
        val actionRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        lateinit var settingsBtn: Button
        lateinit var settingsCard: LinearLayout
        settingsBtn = Button(this).apply {
            text = "Mic settings"
            isAllCaps = false
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(textMuted)
            background = roundedBox(cardBg, cardBorder, 1, 16)
            stateListAnimator = null
            setOnClickListener {
                val show = settingsCard.visibility != View.VISIBLE
                settingsCard.visibility = if (show) View.VISIBLE else View.GONE
                setTextColor(if (show) theme().primary else textMuted)
                background = roundedBox(cardBg, if (show) theme().primary else cardBorder, 1, 16)
            }
        }
        val leaveBtn = Button(this).apply {
            text = "Leave Stage"
            isAllCaps = false
            textSize = 15f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(coral)
            background = roundedBox(Color.rgb(34, 22, 30), Color.rgb(122, 62, 68), 1, 16)
            stateListAnimator = null
            setOnClickListener { s.finishSession("Stopped") }
        }
        actionRow.addView(settingsBtn, LinearLayout.LayoutParams(0, dp(46), 1f).apply { rightMargin = dp(8) })
        actionRow.addView(leaveBtn, LinearLayout.LayoutParams(0, dp(46), 1f))
        panel.addView(actionRow, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })

        settingsCard = makeCard(panel)
        settingsCard.visibility = View.GONE
        devSlider(settingsCard, "Mic boost", s.gain, 200, 50, "%") {
            s.gain = it
            s.applyLevels()
        }

        // Hidden Developer Diagnostics card (only visible if Dev Mode unlocked)
        var devDiagText: TextView? = null
        if (devUnlocked) {
            val devCard = makeCard(panel, Color.rgb(92, 76, 48))
            val devHeader = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            devHeader.addView(TextView(this).apply {
                text = "DEVELOPER DIAGNOSTICS"
                textSize = 12f
                typeface = Typeface.DEFAULT_BOLD
                letterSpacing = 0.14f
                setTextColor(amber)
            }, LinearLayout.LayoutParams(0, -2, 1f))
            devHeader.addView(Button(this).apply {
                text = "Hide dev"
                isAllCaps = false
                textSize = 12f
                setTextColor(amber)
                background = roundedBox(Color.rgb(38, 32, 22), Color.rgb(122, 92, 46), 1, 10)
                stateListAnimator = null
                setPadding(dp(12), 0, dp(12), 0)
                setOnClickListener { setDevUnlocked(false) }
            }, LinearLayout.LayoutParams(-2, dp(32)))
            devCard.addView(devHeader, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })

            devSlider(devCard, "Requested bursts", s.bursts, 8, 1) {
                s.bursts = it
                Audio.resize(it)
            }
            devDiagText = TextView(this).apply {
                textSize = 13f
                typeface = Typeface.MONOSPACE
                setTextColor(textMuted)
            }
            devCard.addView(devDiagText, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6) })
        }

        val peaks = IntArray(2)
        var lastMuted: Boolean? = null
        var clipHoldUntil = 0L
        val rttRegex = Regex("RTT ([0-9.]+) ms")

        update = {
            val muted = s.muted
            if (muted != lastMuted) {
                lastMuted = muted
                if (muted) {
                    statusView.text = "● MUTED"
                    statusView.setTextColor(coral)
                    statusView.background = roundedBox(Color.rgb(46, 22, 28), Color.rgb(138, 66, 72), 1, 20)
                    mainToggle.text = "TAP TO SING"
                    mainToggle.setTextColor(Color.rgb(9, 15, 24))
                    mainToggle.background = gradientPill(theme().primary, theme().secondary, 30)
                } else {
                    statusView.text = "● ON AIR"
                    statusView.setTextColor(Color.rgb(9, 15, 24))
                    statusView.background = gradientPill(theme().primary, theme().secondary, 20)
                    mainToggle.text = "MUTE MIC"
                    mainToggle.setTextColor(Color.WHITE)
                    mainToggle.background = roundedBox(Color.rgb(176, 48, 60), coral, 1, 30)
                }
            }

            val rawNet = s.link?.status ?: ""
            val rttMatch = rttRegex.find(rawNet)
            if (rttMatch != null) {
                val rttMs = rttMatch.groupValues[1].toDoubleOrNull()?.roundToInt() ?: 0
                linkBadge.text = "Stage · ${rttMs} ms"
                linkBadge.setTextColor(theme().primary)
            } else {
                linkBadge.text = "Connecting…"
                linkBadge.setTextColor(amber)
            }

            val stats = Audio.stats(peaks)
            val peak = peaks[0]
            val db = 20.0 * log10(max(1, peak) / 32768.0)
            val norm = ((db + 54.0) / 54.0).toFloat().coerceIn(0f, 1f)
            val clipping = !muted && peak >= 32767
            micView.updateAudio(!muted, norm, clipping)

            val now = SystemClock.uptimeMillis()
            if (clipping) clipHoldUntil = now + 900L
            clipNotice.visibility = if (now < clipHoldUntil) View.VISIBLE else View.INVISIBLE

            devDiagText?.text = "$rawNet\n$stats"
        }
    }

    /** Receive & mix (TV) and Local monitor live screen. */
    private fun drawLegacyLive(s: Session) {
        val m = s.config.mode
        panel.addView(
            buildHeader(if (m == 2) "RECEIVE & MIX" else "LOCAL MONITOR"),
            LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) }
        )
        statusView = TextView(this).apply {
            textSize = 15f
            gravity = Gravity.CENTER
            setTextColor(textPrimary)
        }
        panel.addView(statusView, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(10) })

        val card = makeCard(panel)
        val toggle = styledButton(
            card,
            "Unmute",
            gradientPill(theme().primary, theme().secondary, 24),
            Color.rgb(9, 15, 24),
            68
        ) {
            s.muted = !s.muted
            s.applyLevels()
        }
        toggle.textSize = 21f
        toggle.requestFocus()

        styledButton(
            card,
            "Stop session",
            roundedBox(Color.rgb(34, 22, 30), Color.rgb(122, 62, 68), 1, 16),
            coral,
            48
        ) { s.finishSession("Stopped") }

        val net = TextView(this).apply {
            textSize = 14f
            setTextColor(textMuted)
        }
        card.addView(net, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) })

        if (m == 2) {
            val addresses = localAddresses().joinToString()
            val formatted = if (s.config.key.length == 32) s.config.key.chunked(4).joinToString(" ") else s.config.key
            val code = TextView(this).apply {
                text = "IPv4  $addresses\nRoom code  $formatted"
                textSize = 20f
                typeface = Typeface.MONOSPACE
                setTextColor(theme().primary)
            }
            card.addView(code, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) })
            styledButton(card, "Show / hide room code", roundedBox(inputBg, cardBorder, 1, 14), textPrimary, 44) {
                code.visibility = if (code.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            }
        }

        val peaks = IntArray(2)
        val levels = mutableListOf<TextView>()
        val bars = mutableListOf<ProgressBar>()
        repeat(if (m == 2) 2 else 1) { i ->
            val lvl = TextView(this).apply {
                textSize = 15f
                setTextColor(textPrimary)
            }
            card.addView(lvl, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(4) })
            levels += lvl
            val bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 60 }
            card.addView(bar, LinearLayout.LayoutParams(-1, dp(12)).apply { bottomMargin = dp(8) })
            bars += bar
            if (m == 2) {
                devSlider(card, "Channel ${i + 1}", s.volume[i], 100, 0, "%") {
                    s.volume[i] = it
                    s.applyLevels()
                }
                lateinit var chBtn: Button
                chBtn = styledButton(card, "", roundedBox(inputBg, cardBorder, 1, 14), textPrimary, 44) {
                    s.silenced[i] = !s.silenced[i]
                    s.applyLevels()
                    chBtn.text = if (s.silenced[i]) "Enable channel ${i + 1}" else "Mute channel ${i + 1}"
                }
                chBtn.text = if (s.silenced[i]) "Enable channel ${i + 1}" else "Mute channel ${i + 1}"
            }
        }

        if (m != 2) devSlider(card, "Input gain", s.gain, 250, 0, "%") { s.gain = it; s.applyLevels() }
        if (m != 1) devSlider(card, "Master", s.master, 100, 0, "%") { s.master = it; s.applyLevels() }

        val info = TextView(this).apply {
            textSize = 13f
            typeface = Typeface.MONOSPACE
            setTextColor(textMuted)
            visibility = View.GONE
        }
        styledButton(card, "Engine diagnostics", roundedBox(inputBg, cardBorder, 1, 14), textPrimary, 44) {
            info.visibility = if (info.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        }
        card.addView(info, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) })
        devSlider(card, "Requested bursts", s.bursts, 8, 1) { s.bursts = it; Audio.resize(it) }
        if (m != 1) devSlider(card, "Live target", s.depth / 48, 80, 1, " ms") { s.depth = it * 48; s.applyLevels() }

        update = {
            statusView.text = (if (m == 2) "Receiver" else "Local monitor") + if (s.muted) "  •  MUTED" else "  •  LIVE"
            toggle.text = if (s.muted) "Unmute" else "MUTE NOW"
            toggle.setTextColor(if (s.muted) Color.rgb(9, 15, 24) else Color.WHITE)
            toggle.background = if (s.muted) gradientPill(theme().primary, theme().secondary, 24)
            else roundedBox(Color.rgb(176, 48, 60), coral, 1, 24)
            net.text = s.link?.status ?: "Direct · no network"
            val stats = Audio.stats(peaks)
            if (info.visibility == View.VISIBLE) info.text = stats
            bars.indices.forEach { i ->
                val db = (20 * log10(max(1, peaks[i]) / 32768.0)).roundToInt()
                levels[i].text = "#${i + 1}   " + when {
                    peaks[i] >= 32767 -> "CLIP"
                    db < -60 -> "—"
                    else -> "$db dBFS"
                }
                bars[i].progress = 60 + db
            }
        }
    }

    override fun onKeyDown(code: Int, event: KeyEvent): Boolean {
        if (code == KeyEvent.KEYCODE_MEDIA_STOP || code == KeyEvent.KEYCODE_BUTTON_B ||
            (code == KeyEvent.KEYCODE_BACK && shown?.muted == false)
        ) {
            shown?.let {
                it.muted = true
                it.applyLevels()
                return true
            }
        }
        return super.onKeyDown(code, event)
    }
}
