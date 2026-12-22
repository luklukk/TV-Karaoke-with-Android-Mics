# Development log

Use the [current setup guide](README.md) for installation. Older entries describe specific revisions and hardware trials. They may mention superseded settings and tools.

## 2026-12-22 · 0.9.1 adds an update button

The desktop window has an **Updates** button that looks up the newest `roommic-v` release with a `.deb` and opens its page. It includes unsigned pre-releases, because GitHub's own "latest" still points to 0.7.1. It contacts GitHub only when pressed and installs nothing. The boss's mixer uses the same lookup, except on the background service, which can install only signed stable releases. The signed updater is unchanged.

The desktop app is 0.9.1 and the LAN package is 0.8.1. Both include the new voices below.

## 2026-12-22 · Silly voices replace the studio effects

Luke wanted funny and cool effects, so Room, Hall, Echo and Double made way for Chipmunk, Monster, Robot, Alien, Megaphone, Stadium, Clone choir and Tipsy. The amount slider now starts at 100% and blends toward the plain voice.

Pitch shifting reads recent audio faster or slower and jumps by whole pitch periods. `tools/vocal_test.cpp` measured synthetic notes arriving 4–9 ms late through the pitch-shifted voices. Monster and Stadium read about 17 ms because their ringing counts too, and Robot 10 ms. A 220 Hz tone through Chipmunk came out at 374 Hz. Every effect stayed within 3 dB of the plain voice, and four clone choirs used about 10% of one core in the test container. Clips were made from a generated singing voice. No real singer, phone or speaker was tested.

## 2026-12-22 · 0.9.0 combines vocals, joining and themes

The desktop app is 0.9.0 and the LAN package is 0.8.0. The boss's tab bar covered the stage buttons once the mic filled 75% of the screen, so the mic now takes 75% of the space above that bar. Its artwork stops drawing while the mixer tab is open.

## 2026-12-22 · Louder vocals and effects

Mics clipped before they were loud. Phone boost was cut off hard at full scale, while the receiver lowered the default voice by about 14.5 dB and then ran it through `x/(1+|x|)`, which bends every level and never reaches full output. Raising boost to compensate only clipped the phone. Senders now limit instead of cutting. The receiver levels each voice with 12 dB of makeup and uses a limiter that is linear below −1 dBFS.

`tools/vocal_test.cpp` runs synthetic signals through the real mixer. A −1 dBFS 500 Hz tone at full faders went from −8.7 dB with 10.4% distortion to −4.4 dB with 0.04%. A synthetic voice at the starting faders rose 9.1 dB. The browser sender at 200% boost went from 13.1% to 0.1% distortion. Room, Hall, Echo and Double run per mic and leave the dry voice undelayed. No phone, speaker or feedback measurement was made. More gain also brings feedback closer.

## 2026-12-22 · Room code joining and the boss

The long control token left the URL. Guests join with the room code, and the first browser guest is the boss with the mixer in a second tab of the mic page. The tab stays inside one page because phones can stop capture when its page is hidden. The role returns to a boss who reconnects within two minutes. Audio encryption never used the token, so it is unchanged.

Browser mics used to reach the receiver from the bridge's address, which hid the phone's own. The bridge now names the phone behind each port, so the mixer shows real addresses and a returning phone gets its previous number.

## 2026-12-22 · Desktop app replaces Docker

Docker was meant to make the receiver a portable part of a homelab that is wiped now and then. It needed the signed-in user's PipeWire socket and UID, matching mounts, published ports and boot ordering, so it was harder to restore than a package. On the media PC the container used the SSH account's PipeWire and reached only Dummy Output. The Docker receiver, its exclusive ALSA backend and their tests were removed. Their source remains in Git at `601bb18`.

The desktop app now starts the LAN server itself, so a standalone window offers the guest mic QR, discovery, a control link and the output check. It warns when only a dummy output exists. The link and certificate persist between runs. A settings file replaces the container's configuration. Adaptive queues are on by default in every Linux receiver. Unified builds move to 0.8.0 and LAN builds to 0.7.0. Neither is signed or released.

The shared playback test now drives the packaged app. A 1 kHz encrypted test mic and a 400 Hz player reached one virtual stereo sink. Muting Master removed the mic and left the player unchanged. No physical output or latency was measured.

## 2026-12-21 · Independent review and scope cleanup

Shared PipeWire in Docker is the primary karaoke path. Native Linux desktop and CLI, the lightweight headless package, Android phone and TV modes and the browser guest remain supported. The Qt prototype, earlier package builder, Mac comparison receiver and outdated screenshots were retired. Their source remains in Git at `f7b7799`. Historical measurement data stays in the repository.

Android 0.2 now exposes audio modes directly, gates unmute on a receiver reply and mutes on sustained loss. Linux builds 0.7.2 (unified) and 0.6.2 (LAN) reset channel state on singer replacement. Browser sessions prevent duplicate capture requests and release tracks on leave or lost connectivity. The host validates saved credentials and gives end-room commands priority. Version changes identify the source builds and do not publish a signed update.

Local checks built the APK and instrumentation package, ran lint, exercised the C++ queue, probe, jitter and receiver tests, and verified browser lifecycle in Chrome with a fake mic. A new test covers a partial queue crossing a singer change. CI checks asynchronous ALSA startup across multiple reports while requiring muted output, zero xruns and positive callbacks. No new acoustic or physical-device measurements were taken.

## 2026-12-21 · Shared Docker playback (retired)

Direct ALSA occupied the analog device and prevented concurrent browser audio. Docker now defaults to a native PipeWire playback stream through the host user's socket. The receiver runs as the socket owner. A separate one-shot job migrates the identity volume without access to the socket. Direct ALSA remains opt-in. The mixer checks direct active links on request, including split outputs and Dummy Output. The host retains routing control.

On Ubuntu 24.04 Actions run 50869385908 the container had no sound device mapping. A 1 kHz encrypted UDP test mic and 400 Hz host player reached one virtual stereo sink. Monitor amplitudes in PCM units before and after RoomMic mute were 1003 to 0 for the mic and 5500 to 5499 for the backing tone. This checks simultaneous playback and mute isolation. Physical analog output, Chromium with KaraFun, CPU load and acoustic latency remain unmeasured on the NUC. Keep phone placement and queue fixed for comparisons with direct ALSA.

## 2026-12-20 · Live ALSA changes and per-mic jitter reserve

Added bounded 2–4 period changes through the authenticated mixer. To keep ALSA access serialized the packet loop mutes, joins the writer and reconfigures the same open PCM before resuming. It tries the last configuration on failure. Any manual change ends muted. Report requested and negotiated geometry independently.

On Docker the queue starts at its base target and reacts to starvation per singer. Added a fixed mode for A/B testing and per-session counter offsets to avoid confusing old queue events with a new stream. In tools/jitter_test.cpp a synthetic train with four delayed 2 ms packets every 50 ms and 128-frame output produced 160 empty events at a fixed 5 ms target and four with adaptation, ending at 11 ms. This trades delay for fewer interruptions. The test also verifies the reserve cap, stable decay and channel reuse. Physical NUC results remain to be measured.

## 2026-12-20 · Dedicated Docker ALSA receiver (retired)

The headless mixer could stream to PipeWire Dummy Output while a host speaker test worked. Kept PipeWire for desktop builds and added a separate direct ALSA build of the same receiver. The Compose container uses host networking for the private LAN, maps only control and playback devices, and runs without root or a host session. It starts muted and owns the PCM while running. A requested 128-frame period with three periods per buffer provides an initial configuration for measurement. No physical latency claim follows from those settings.

GitHub Actions 50722756993 passed ALSA file and null plugin checks (128-frame period, 384-frame buffer), verified mute, stereo gain and missing-device handling, and exercised the HTTPS mixer through a container restart. The LAN regression suite passed in 50722756987. Actual HDA negotiation, stability and acoustic performance still require the NUC and speakers.

## 2026-12-20 · first engineering build

Apple Silicon Mac, Android Studio with JBR 21, SDK platform 36.1, ADB 37 and Git were present. Added Gradle 8.14.3 wrapper, SDK 36, build tools 35, NDK r27 and CMake 3.22.1 using existing SDK licences. No physical devices reported by ADB. Hardware model, routes, capture quality, network performance and acoustic latency remain unknown.

### Decisions and references

* [AAudio](https://developer.android.com/ndk/guides/audio/aaudio/aaudio.html) exposes negotiated stream properties and callbacks on the chosen API range. [Oboe LiveEffect](https://github.com/google/oboe/tree/main/samples/LiveEffect) illustrates startup skew in duplex operation. We used separate input/output callbacks with a bounded queue to reuse the same mixer on local and network paths. This may cost a burst. Compare Oboe's device workarounds and a nonblocking full-duplex read if the baseline indicates trouble.
* [SonoBus](https://github.com/sonosaurus/sonobus) ships [Android support](https://sonobus.net/) and GPLv3 code with a licensing exception. Its documented lack of stream encryption rules out using the stock transport here. [JackTrip](https://github.com/jacktrip/jacktrip) supports uncompressed network performance. Its [license](https://github.com/jacktrip/jacktrip/blob/main/LICENSE.md) distinguishes MIT core/classic components and GPL GUI components. Android TV port and integration cost remain uncertain. [quiniouben/vban](https://github.com/quiniouben/vban) is GPLv3 with desktop audio backends. Its buffer controls are useful references. No source imported from these projects. A small dedicated encrypted UDP format gave direct control over framing, diagnostics and permissions, at the expense of interoperability.
* [Input presets](https://developer.android.com/media/platform/mediarecorder) need device comparisons. Voice recognition is the initial request, with unprocessed and ordinary mic selectable. [Audio focus](https://developer.android.com/media/optimize/audio-focus) and [TV route capabilities](https://developer.android.com/training/tv/playback/audio-capabilities) require physical tests. The no-focus experiment is for sideload testing. Reassess platform behavior before release.
* [Foreground service types](https://developer.android.com/develop/background-work/services/fgs/service-types), [Wi-Fi power modes](https://developer.android.com/reference/android/net/wifi/WifiManager), [NSD](https://developer.android.com/reference/android/net/nsd/NsdManager) and [Android LAN permissions](https://developer.android.com/privacy-and-security/local-network-permission) informed the lifecycle. Target SDK 36. Add the LAN runtime permission flow before targeting 37. A Wi-Fi low-latency lock may cease to apply with the screen off.
* Removed a blocking receipt wait that could delay the next packet. Added route guards, adjustable bursts, timestamp estimates and discovery. Fixed a one-channel diagnostic loop in the device-free engine after a second-stream assertion failed.

### Checks

Debug APK verified with apksigner v2 for arm64-v8a, armeabi-v7a and x86_64. Lint completed with 0 errors and 16 warnings. Host C++ queue tests covered packet sizes, wraparound, startup, synthetic drift and overflow recovery. Python chirp self-test recovered a known synthetic offset.

Android 13 ARM64 read-only Pixel 6a emulator with host audio disabled. Final instrumentation suite passed twice. Tests started and stopped all three modes muted, requested buffer resizing, checked stream reporting, rejected an incorrect key and verified distinct PCM levels and receipts for two synthetic senders on the emulator's own private address. This does not validate physical audio, two-device Wi-Fi, NSD discovery, prolonged operation, TV navigation or actual speaker mixing. No emulator timing entered as physical performance.

### Physical measurement log

Append a row per condition. See [procedure](MEASURE.md).

| Date / device builds | Route / KaraFun | Preset / actual mode / bursts | Packet / target / singers | RTT / gaps / xruns | Acoustic median / p95 / range / n | Changes and listening notes |
|---|---|---|---|---|---|---|
| Pending | S25 wired local | Balanced | Local | — | Unmeasured | First baseline |

## 2026-12-20 · Galaxy S25 Ultra physical test

SM-S938U1, Android 17 API 37 arm64. The phone advertises low-latency and pro audio plus USB host. Android reports no guaranteed unprocessed source support. Device 22 built-in mic and device 3 speaker negotiated 48 kHz low latency with 96-frame bursts. Both shared and exclusive requests succeeded. No wired or USB audio output was connected.

Initial silent sweep sampled each of six configurations 40 times after startup. For voice recognition, two bursts and a 4 ms target, median endpoint estimates for shared input/output were 5.7/14.35 ms. Exclusive estimates were 3.0/9.4 ms. Queue medians were roughly 2.5 ms. Acoustic results below show why those estimates alone cannot establish actual latency.

[Acoustic method](MEASURE.md) · [comparison](measurements/s25/compare.txt) · [4 ms queue](measurements/s25/performance.txt) · [repeat](measurements/s25/confirm.txt). All times in ms. Targets below one callback are floored to one callback. Empty counts include startup. All rows recorded zero AAudio xruns, queue overflows and skipped frames.

| Input | Access | Bursts / target | Valid / sent | Median | p95 | Range | Empty |
|---|---|---|---|---|---|---|---|
| Voice recognition | Shared | 2 / 4 | 19/22 | 46.42 | 46.42 | 46.42–46.42 | 1 |
| Voice recognition | Exclusive | 2 / 4 | 22/22 | 36.96 | 36.96 | 36.96–36.96 | 0 |
| Voice recognition | Exclusive | 1 / 1 | 21/22 | 34.38 | 35.02 | 33.90–35.08 | 5 |
| Unprocessed request | Exclusive | 1 / 1 | 18/22 | 33.73 | 33.73 | 33.73–33.73 | 1 |
| Mic | Exclusive | 1 / 1 | 19/22 | 34.31 | 34.31 | 34.19–34.31 | 0 |
| Voice performance | Exclusive | 1 / 4 | 25/25 | 35.10 | 35.48 | 34.38–35.52 | 0 |
| Voice recognition | Exclusive | 1 / 4 | 25/25 | 35.38 | 35.77 | 34.65–35.79 | 0 |
| Mic | Exclusive | 1 / 4 | 25/25 | 35.48 | 35.88 | 34.75–35.90 | 0 |
| Voice performance repeat | Exclusive | 1 / 4 | 23/25 | 34.85 | 35.19 | 34.06–35.21 | 0 |

Added Voice performance to the app. For further testing start with Custom, exclusive, one burst and a 4 ms target. No change to shared defaults. The fastest short run had fewer than 20 accepted chirps and a queue starvation. Differences below 1 ms among presets need longer repeated trials and singing tests. No specific hardware stage can yet be assigned the difference between timestamps and acoustic results. Compare external wired output next. No live mic audio was played, stored on disk or transmitted. Removed instrumentation package and verified the main app had no active service.

## 2026-12-20 · first S25 to onn Wi-Fi runs

The authorized legacy ADB endpoint on TCP 5555 worked after the TV trust prompt. TLS pairing was not completed. Installed the same debug APK on the onn 4K Streaming Device (wayne), Android 14 API 34, build UKRB.260113.075.A1, Realtek RTD1325, 32-bit armeabi-v7a runtime, about 1.84 GiB visible RAM. USB host declared, no USB DAC or Ethernet interface observed. Both endpoints on wlan0. KaraFun 5.24.4 installed.

[Sample summaries](measurements/onn/summary.txt) from the [wireless harness](MEASURE.md). Receiver negotiated shared low-latency HDMI 48 kHz with 384-frame bursts (8 ms). The separate primary mixer reported 201.33 ms. An active MMAP HDMI output had 384-frame periods. Use the actual stream's endpoint estimate for diagnostics. Neither number measures sound leaving the S90D.

| Trial | Packet / target ms | Output bursts | Sampled median RTT ms | Median output estimate ms | Sequence gaps | Empty events | Skipped frames |
|---|---|---|---|---|---|---|---|
| Synthetic, 13 s | 2.5 / 8 | 2 | 8.47 | 48.7 | 1.30% | 62 | 19173 |
| Muted S25, KaraFun cold launch, 21 s | 5 / 24 | 1 | 9.68 | 41.25 | 0.00% | 29 | 79772 |
| Muted S25, KaraFun warm launch, 23 s | 5 / 24 | 1 | 13.35 | 41.0 | 0.02% | 89 | 118737 |
| Muted S25, RoomMic foreground, 23 s | 5 / 24 | 1 | 7.43 | 40.8 | 0.00% | 2 | 0 |

Synthetic PCM peak 512 arrived at the expected level before master mute. S25 capture in the remaining runs used exclusive Voice Performance and transmitted silence. No AAudio xruns reported. The receiver service and packet processing continued under KaraFun, but both launches coincided with severe queue starvation and backlog drops. The foreground control omitted the concurrent mixer dump. More runs with matched instrumentation and a Home-only control are needed to isolate scheduling, network and app effects. No song played. Actual concurrent mixing, intelligibility and acoustic end-to-end latency remain untested. Temporary tests removed from both devices and service shutdown verified.

## Live S25 to onn listening test

30 seconds, Voice Performance exclusive capture, 5 ms packets, 24 ms receive target, 1 burst, receiver channel 75%, master 15%. The listener reported no clear sound. Both installations showed live activity and input reached the HDMI mixer. Highest sampled pre-fader peak was only 821/32768 (−32 dBFS). At 0.75 × 0.15 this corresponds to approximately −51 dBFS before the TV. UI and test code both read and reset meters, so these are sampled peaks, not guaranteed maxima. No system volume adjustment. No audio saved.

Sampled median receipt RTT 6.99 ms, queue 22.67 ms, endpoint estimate 41.2 ms, no reported sequence gaps, 4 queue empty events including final drain, 10846 frames skipped. These numbers do not establish acoustic latency. Phone and receiver stopped automatically. Added an isolated three-note HDMI test with no mic or network. Its output callback ran with zero xruns or queue starvation.

Listener confirmed the three ascending notes were audible. Repeated the 30-second live test at 250% input, 75% channel and 42% master (about 17 dB higher before limiting at the same source level). No change to installed startup defaults. Peak sampled at receiver 20476/32768 (−4.1 dBFS before channel/master). Median sampled RTT 8.4 ms, queue 24.36 ms and endpoint estimate 41.45 ms. Sequence gap display 0.00%, 20 empty events including the final drain, 26681 skipped frames. Stalls were concentrated near startup. Both services verified stopped and temporary tests removed. Live bench uses a one-time public key to wrap the room key across the legacy TV link. Acoustic end-to-end delay still requires an external recording.

Listening update: the listener heard the voice in the second live test while KaraFun was playing, though the backing track masked it too much to judge delay. The TV subsequently showed KaraFun as the active playing media session. Paused KaraFun through the TV media control and verified PAUSED during the voice-only repeat. The earlier test did not intentionally start a track. Background music status on that first quiet run was not verified.

Voice-only repeat, same gain: 8.48 ms sampled median RTT, 21.01 ms median queue, 41.45 ms HDMI endpoint estimate. Seven empty events including drain, 11457 frames skipped and 0.00% displayed gaps. Post-gain phone peaks reached 41332 before PCM16 saturation. Reduce input gain for singing and adjust the backing track level independently. These readings do not measure speaker latency.

## Latency investigation after listening test

The singer confirmed clear voice with KaraFun paused but judged the delay excessive for singing. The tested HDMI path fails the listening criterion.

[Silent HDMI sweep](measurements/onn/output-summary.txt) on the onn with KaraFun paused. All 16 requests negotiated shared 384-frame bursts at 48 kHz, even when requesting exclusive. Median endpoint estimates across 24 readings each were 38.92–52.36 ms. Current mono float media baseline 40.90 ms. Game usage, stereo, integer format and exclusive requests produced no compelling improvement. The settings stayed unchanged. The earlier 201 ms mixer dump does not identify this stream's acoustic latency.

A synthetic 5 ms sender and 16 ms receiver target on onn produced a 16.69 ms median queue and a 39.9 ms median output estimate. Six empty events including drain, 3648 skipped frames and no displayed packet gaps. Comparing with the earlier live 21 ms median queue suggests limited room for improvement through buffer reduction alone. These are separate runs with different sources.

Built the single-channel Mac Core Audio receiver in mac/. Using generated 5 ms packets, muted built-in Mac output and no phone microphone, the default 512-frame device reported 12.13 ms median callback lead. The temporary 128-frame request yielded 4.21 ms in two trials. With a [16 ms target](measurements/mac/128-16.txt) it accepted 3617 packets, no sequence gaps, 17.31 ms median queue, four empty events including final drain and 3440 frames skipped. A [12 ms target](measurements/mac/128-12.txt) did worse on queue depth and empties. The 512-frame buffer was verified restored after both trials. No speaker latency claim or direct subtraction across platforms. Next compare Mac wired headphones or RCA output against HDMI with actual vocals, then address wireless stalls.

## S25 to MacBook Pro live speaker test

30-second phone run, 150% digital input gain, Voice Performance, exclusive capture, 5 ms packets. Mac built-in speakers, temporary 128-frame buffer, 16 ms queue target. Reduced receiver gain to 10% because Mac system volume was 100%. System volume unchanged. 6262 packets received including startup silence, no sequence holes or late packets. Median queue 18.73 ms and scheduled callback lead 4.209 ms over nonzero samples. Two queue empty events including drain and 4864 frames skipped during muted startup. Highest sampled peak 655/32768 (about −34 dBFS before master gain). Acoustic latency unknown. Verified sender stopped, temporary test package removed and previous 512-frame buffer restored.

Repeat at the same settings with the listener speaking. Peak 10159/32768 (about −10.2 dBFS before master), 6261 packets with no sequence gaps or late arrivals. Median queue 17.96 ms and scheduled lead 4.210 ms across nonzero snapshots. Four queue empty events including drain, 5952 frames skipped during startup. Confirmed mic service stopped and Mac buffer restored to 512 frames. Acoustic delay unmeasured.

### First usable listening baseline

The singer judged the S25 Ultra → MacBook Pro built-in speakers path probably usable, with roughly half the perceived delay of the onn → HDMI → S90D path. This is a subjective comparison from a short voice test. Keep the settings from commit 190dda9 as the reference for future trials. Validate with a full song before reducing buffers. Wired amplifier output and a second singer remain untested.

## USB expansion identification

ADB product wayne, Realtek RTD1325, Android 14, build UKRB.260113.075.A1 match the [2026 onn 4K stick, DV6137 / WS137K4](https://www.androidtv-guide.com/streaming-gaming/onn-walmart-stick-2026/). [Published connector description](https://androidpctv.com/walmart-onn-4k-streaming-device-2026/) lists one USB-C power port and HDMI. Two Linux root hubs do not imply two physical connectors. ADB confirmed android.hardware.usb.host and USB Device Out / USB Headset Out policy routes. No USB device, DAC or Ethernet interface present during inspection. The model code and connector count are inferred from published hardware information. Verify a powered USB-C host hub and class-compliant DAC before assuming dual-app audio routing or latency improvement. No device settings changed.

## 2026-12-20 · Ubuntu NUC desktop mixer 0.2.0

The user reports the initial terminal receiver runs on the NUC. The existing SSH session stays on the other laptop. No connection to the NUC was made from this workspace.

Added a PyQt6 desktop window with a private pipe to the C++ receiver. It starts muted, displays the pairing code, four channels and post-limiter master peak, and provides gain, channel mute, emergency master mute, live queue target, status and detailed timing/counter readouts. The packet loop sends compact snapshots at approximately 15 Hz with nonblocking writes. Only peak tracking was added to the PipeWire callback. No GUI code runs there. A second receiver cannot silently share the same bind address. Closing the parent pipe or losing the GUI heartbeat shuts down the child. The terminal interface still works independently.

Local validation included the Linux core tests, a real Qt offscreen window connected to a simulated receiver using the same control functions, mouse and keyboard faders, room code visibility, stop/restart, Escape mute, errors and teardown. Cross-compiled x86-64 ELF using Ubuntu Noble PipeWire 1.0.5 and OpenSSL 3 libraries with Zig 0.13. Inspected shared library dependencies and checked Debian package contents. The preview uses synthetic data. Package installation, PipeWire session behavior, hardware playback, simultaneous KaraFun and acoustic latency remain unverified on the NUC.

## 2026-12-20 · RoomMic web mixer 0.3.0

To minimize NUC installs, the default Linux panel now runs in an existing browser. The Python standard library bridges a private, loopback-only streaming request to the native panel protocol. Controls require the launcher token and current room ID. The receiver continues to run its own PCM and PipeWire path. The browser transports no audio. Qt remains an optional source frontend. A portable tarball and the Debian package include the same engine and web assets.

Ran local loopback tests with the C++ fixture covering invalid origins, host and token checks, command validation, conflicting tabs, stale sessions, master mute, target changes and child teardown. Headless Chrome passed simulated input display, code hiding, Escape, gain and mute, queue target, restart, second-tab rejection, narrow layout and close/reopen checks. The native Linux engine is the same cross-compiled executable used in the 0.2.0 release. No access to the NUC, real playback or new acoustic measurements. Test in the NUC desktop browser with a low amplifier setting before latency trials.

## 2026-12-20 · Tauri standalone receiver 0.4.0

The user chose a dedicated Linux desktop window. Tauri 2 embeds the same local UI as the optional browser panel. The Rust host starts the adjacent native receiver with `--panel`, forwards snapshots through a Tauri channel and accepts only validated mixer commands. The application does not start the HTTP bridge or require Python or Node. WebKitGTK and GTK are shared OS runtimes. The C++ audio path is unchanged. Preserve its muted startup and four-second heartbeat guard while allowing F11 fullscreen and Esc master mute in the focused window.

GitHub Actions built both Ubuntu 24.04 amd64 packages with Cargo.lock. In a private PipeWire instance the packaged Tauri app launched its own receiver and retained the roommic-receiver playback node past the heartbeat deadline. This checks registration only. No hardware output, NUC behavior, KaraFun coexistence or acoustic timing can be inferred. The virtual display tests use a silent fixture with simulated phone data. A screenshot exposed a WebKitGTK slider at the midpoint despite a 25% label. Switched to a rotated horizontal range input, then confirmed the displayed fader position. The web panel also passed the local loopback and Chrome checks after moving shared assets to linux/ui.

After an initial automated click failed to register, the UI now avoids replacing unchanged button text during interaction. The Xvfb test explicitly focuses the window and uses press/release events. GitHub Actions run 50688600562 passed the Rust tests, packaged receiver startup, simulated unmute, Escape mute, fader click (85% in the fixture) and receiver stop. Both package formats contained byte-identical copies of the two executables.

## 2026-12-20 · LAN CLI receiver 0.5.0

Added a separate roommic-lan command and packages so the NUC can host the receiver while multiple trusted laptops share the browser mixer. The CLI binds a private IPv4 interface, generates an HTTPS certificate and per-launch private link, and starts one muted native receiver. Each authenticated stream gets its own control session. Last detected disconnect mutes the master. The audio path and Tauri application remain unchanged. Local-only web mode still defaults to loopback.

Two local Chrome sessions using a silent native fixture passed link rejection, live control synchronization, emergency mute, last disconnect mute and restart. Ubuntu Actions run 50689370647 passed local and LAN integration tests and compared the installed files of both packages. The packaged CLI served assets and accepted commands on two private addresses inside one isolated network namespace. It registered its playback node on a private PipeWire instance and responded to terminal mute and quit through a pseudo-terminal. No home LAN connection, NUC hardware, actual laptop-to-NUC audio test or new latency measurement was involved.

## 2026-12-20 · Boot service and signed LAN updates 0.6.0

Packaged an opt-in systemd user service for the existing PipeWire user. User lingering is a separate explicit setup step. Persistent service credentials stay in owner-only state, and the journal only reports readiness. The foreground launcher retains its transient identity. The monitor checks for changed IP bindings, abnormal receiver exits and persistent PipeWire errors. New rooms still start muted.

An optional user timer checks GitHub for newer stable LAN tarballs and detached signatures. The updater rejects invalid signatures and mismatched versions, stages the runtime under user-owned state, checks idle state, excludes browser streams during activation, and restores the prior runtime on startup failure. OS packages, systemd definitions, manager and public signing key remain controlled by apt. The signing helper uses a local Ed25519 private key outside version control. Keep an encrypted backup of that key for later releases. For a future LAN release, bump linux/VERSION, test the packages, download them into build/, run linux/service/sign.sh and publish both packages and .sig files under a matching stable lan-vX.Y.Z tag. Use ROOMMIC_SIGNING_KEY for an alternate protected location.

The initial Ubuntu restart test caught a certificate regeneration bug. OpenSSL expiry and IP checks now run separately. Verified locally that certificate reuse and renewal on IP change work. Ubuntu Actions run 50691369649 installed the package with systemd user lingering enabled, verified units, startup, restart, private link recovery, token rotation, timer enable/disable, signature rejection, busy deferral, signed test upgrade, explicit rollback and automatic startup rollback using a temporary test key and virtual audio output. The portable CLI and existing mixer tests also passed. No direct NUC access, physical boot, physical logout or acoustic benchmark. Check PipeWire access before desktop login on the NUC.

## 2026-12-20 · NUC streaming confirmation and unified RoomMic 0.7.0

The user verified connection, session creation and audio delivery from the Android phone app to the NUC on the existing receiver. The speakers were still to be connected. This confirms the wireless input path. It supplies no acoustic timing or speaker playback measurement.

The unified Ubuntu executable links the C++ PipeWire receiver into the Rust Tauri host. The same file starts the audio process and embeds the LAN and service Python modules and static website in an importable ZIP. CLI and service control use the system Python runtime. GTK and WebKitGTK are shared dependencies even for CLI launches. This keeps one distributable executable and preserves process isolation for audio. Users who need a minimal headless install can keep the prior 0.6.0 package.

The desktop first checks the current user's private Unix socket for a LAN room. An attached window owns one control session and shares the master, channels and pairing code. Without a server the desktop launches a local-only receiver as before. No extra network port was added. The Debian package keeps the roommic-lan name and installs roommic-lan and roommic-service as symlinks to roommic. The original user service, credentials and timer paths are unchanged. An explicit apt upgrade is needed once to install the graphical libraries and desktop entry. The signed updater uses the separate roommic-vX.Y.Z channel to update the per-user service binary. The system package still owns the desktop executable and units. The old LAN updater cannot introduce the GUI dependencies on an existing minimal NUC.

For a unified release, update the Tauri Cargo manifest, lockfile and configuration version together. Build with linux/unified.sh, verify the Ubuntu checks and compare both files. Run linux/sign-unified.sh using the protected existing signing key. Publish roommic-X.Y.Z-linux-amd64 and roommic_X.Y.Z_amd64.deb with detached .sig files. Keep linux/VERSION for the separate LAN package.

Ubuntu Actions runs 50695271409 and 50695271388 passed. CI checked the assembled file's native terminal help, CLI TLS controls with isolated private addresses and PipeWire, standalone Tauri playback node registration, desktop command validation and fixture controls, an in-place 0.6.0 service upgrade, persistence of the HTTPS link, live Tauri unmute and Escape reflected in the LAN stream, browser control after desktop closure, and unchanged pairing code on that closure. The new updater rejected a mismatched signature and staged a valid test executable with a disposable key. Local Chrome simulations passed, and the standalone file and installed ELF were byte-identical. The actual NUC and speakers were not accessed during this work.

## 2026-12-20 · Browser service controls for LAN 0.6.1 and unified 0.7.1

The authenticated HTTPS mixer shows the running receiver version and checks the matching stable release feed. The check is read-only, skips prereleases, requires the matching artifact and signature, and caches successful results for 60 seconds. Network errors are separate from a successful up-to-date result. The scheduled updater remains responsible for signature verification and activation. No installation action is exposed over HTTP.

A managed service can be restarted after confirmation. The server validates the existing link, origin, host, instance and explicit confirmation, mutes, notifies browser streams and exits gracefully. The user unit's existing Restart=always setting brings it back. Controllers wait for a different instance and reload using the existing private link. Phones must join using the new room code. A foreground launch exposes only the update check. No general shell command or arbitrary service name is accepted.

The LAN Ubuntu run 50718307965 verified the service PID and room code changed, the link survived, the new room was muted, and stale and unconfirmed restart requests failed. Loopback tests covered update available, current, offline, stale instance and concurrent controller behavior. Two Chrome sessions with a simulated service passed cancellation, restart, automatic reconnect and a narrow screen check. No connection to the physical NUC was made or needed.

Ubuntu unified run 50718307862 also passed, including the managed restart test after upgrade. Downloaded both published runtime assets via their release feeds, including discovery through the 0.7.0 unified updater. Both files matched the tested artifacts and their detached signatures verified.

## Shared Linux hosts · On-demand Docker rooms and portable Compose

Previously Docker opened a direct ALSA handle at boot and kept rendering silence after the host left. The HTTPS launcher now waits for an explicit host request. Closing the last host connection mutes the room and allows ten seconds for reconnection before closing audio and discovery. End room stops the receiver immediately. Discovery, browser mic access and UDP playback belong to the room. Direct ALSA is still exclusive during a session. No desktop login, display access, Home Assistant integration or Docker socket is needed.

The root build extends the standalone linux/docker/compose.yaml. The amd64 workflow now bundles that definition and a launcher with the image and offline instructions. Local loopback tests covered an unavailable engine, simultaneous host tabs, reattachment, stale controls and final audio process exit. The NUC has not been changed or tested by this update.

## Mic themes

`linux/ui/themes/mic-themes.json` holds the artwork for every mic theme. The browser page draws it with `linux/ui/mic-art.js`, so a change to the artwork needs no code. Each theme is its own scene. To add one, give it an entry in `themes` and draw in a 360 by 600 box. Let ground and sky run past the sides, because wide screens show more.

- `f` and `s` are fill and stroke. `m` mirrors a part, `on` limits it to `live` or `muted`, `g` groups parts and `use` reuses one from `defs`.
- `a` moves a part around pivot `p`: property, swing, speed, phase, push per voice level, extra swing per voice level. `drawPart` in `mic-art.js` lists the special moves, such as `loop`, `lit` and `voice`.
- Paths take absolute `M L Q C Z` commands only.
