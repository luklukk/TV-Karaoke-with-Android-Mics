# RoomMic · Android audio prototype

One debug APK for Android 10+ phones and TV devices. Kotlin controls an AAudio C++20 engine. Local monitor, send and two-input receive modes work without a cloud account or internet access. The TV launcher defaults to receive. S25 Ultra built-in speaker acoustic loopback measured around 35 ms in short exclusive-mode tests. Encrypted S25 to onn packet delivery is verified. Background stalls and acoustic latency still need investigation. See [development log](DEVELOPMENT.md).

## Install and run

The generated APK is [app-debug.apk](app/build/outputs/apk/debug/app-debug.apk). Install the same file on both devices. Use Android Studio or enable USB debugging, accept the computer prompt and run these from the project root. Substitute the displayed serial. For supported wireless debugging use the device's developer settings and the distinct pairing and connection ports on a trusted LAN.

```sh
export ANDROID_HOME="$HOME/Library/Android/sdk"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
adb devices -l
# Optional for wireless debugging
adb pair TV_IP:PAIR_PORT
adb connect TV_IP:DEBUG_PORT
tools/device.sh SERIAL inspect
tools/device.sh SERIAL install
tools/device.sh SERIAL log
```

Inspection is best effort. Android may restrict interface and mixer dumps. Debug logs can include device details. Keep them private. Disable debugging after testing. No receiver port forwarding.

1. Turn Bluetooth off along the entire chain, including the Fosi source. Turn hardware volume down. Start with wired or USB headphones away from the phone mic. Attach the device before opening RoomMic. Close and reopen setup after plugging in a new route.
2. **Local monitor** requests the built-in mic. Choose the wired output and Balanced, then Start. Grant mic and notification permissions and press Start again. Check device IDs in Engine diagnostics, then unmute at low volume. The master starts at 20%. Stop before changing hardware. Feedback is possible, even with limiting.
3. **Receive & mix** starts muted. Display the private IPv4 and fresh room key. Use the same LAN with client isolation off. **Send microphone** can find a receiver or accept manual IPv4. Verify the address, enter the 32 hex characters (spaces allowed), start muted and look for receipts. A second phone uses the same room key. Unmute one singer first, then the receiver. Increase volume slowly. Use channel controls to balance. The sender gain and mute affect only its own signal.
4. **Mute** silences the signal while capture continues. The sender sends silence while muted. Previously buffered audio may still play. Stop in the app or notification releases capture. Back while live in RoomMic mutes. Home leaves the foreground service running. When KaraFun is on top, mute at the phone or amplifier. No global remote interception. Stop and restart after route failure or a call. Restarting the receiver rotates the key.
5. Use the TV D-pad to focus actions and sliders. If capture fails, verify the Android mic privacy switch, app permissions and available input. Try shared mode. If playback fails, check the system route. Some HDMI devices may reject mono float output.

## Build and test

Use Android Studio with JDK 21. Install SDK platform 36, build tools 35.0.0, NDK 27.0.12077973 and CMake 3.22.1. local.properties can set sdk.dir. The Gradle wrapper verifies the pinned Gradle distribution. First build needs online dependency downloads. Debug signing keys are machine-local.

```sh
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"
./gradlew clean assembleDebug assembleDebugAndroidTest lintDebug
clang++ -std=c++20 -O2 tools/queue_test.cpp -o /tmp/roommic-test && /tmp/roommic-test
python3 tools/acoustic.py selftest
# On a disposable Android emulator with an RFC1918 address and host audio disabled
adb -s SERIAL install -r app/build/outputs/apk/debug/app-debug.apk
adb -s SERIAL install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb -s SERIAL shell am instrument -w dev.roommic.test/androidx.test.runner.AndroidJUnitRunner
```

SmokeTest grants emulator mic permission and skips non-SDK products. LocalBench is opt-in for physical testing with microphone permission granted by the user. See [acoustic tests](MEASURE.md). Remove the test package after benchmarking.

## Signal path and diagnostics

* The service owns streams, wake locks and the UDP thread. It starts only from the visible app, uses microphone and/or mediaPlayback foreground types and does not automatically restart. The receiver opens shared media output without requesting audio focus to experiment with coexistence. Android and KaraFun can still duck, stop or reroute audio. Screen-off Wi-Fi behavior varies.
* AAudio requests 48 kHz mono PCM16 capture and float playback. Exclusive capture and local output are optional with shared fallback. Compare voice recognition, unprocessed and mic at identical distance and loudness. Unprocessed may fall back. No explicit AGC, echo cancellation or noise suppression. Lower digital gain cannot repair capsule or ADC clipping.
* Real-time callbacks use preallocated single-producer/single-consumer queues, atomics, gain ramps and a bounded soft clipper. Independent queue fill controllers vary linear interpolation within ±1500 ppm. The trim is a control signal, not a measurement of crystal drift. Extreme backlog is skipped. Empty queues fade and refill. The target is a startup threshold and control setpoint, at least one output callback. Dynamic changes may take time.
* UDP 41748 uses a random 64-bit stream ID and 32-bit increasing sequence as the AES-GCM nonce, plus a 64-bit nominal frame offset. This 20-byte big-endian header is authenticated. Payload is little-endian PCM16 with a 16-byte tag. Packets contain 48, 96, 120, 240 or 480 frames (1, 2, 2.5, 5 or 10 ms). No retransmits. Receiver holds one reordered packet, inserts up to two silent packets per gap, ignores late packets and allows channel replacement after three seconds idle. Channel settings follow the slot. The Kotlin network thread allocates and may incur GC jitter.
* A fresh random 128-bit room key is shared manually. Anyone with the key and packet access can decrypt or inject. Discovery exposes an address, no key. Private IPv4 only. Use a trusted, isolated LAN. No individual identity, hardened replay window, key exchange, QR or security audit. Sender receipts echo a packet tag every 100 packets. They indicate a round trip including scheduling, can be spoofed by an observer and do not prove playback.
* Minimum, Balanced and Maximum stability request 1/2/4 audio bursts and 1/8/32 ms receive depth (Balanced local 4 ms). Custom exposes both. Packet size is independent. Check actual negotiated sizes. Frame count divided by 48 yields milliseconds of audio capacity at 48 kHz. Capacity does not measure latency.
* UI samples callback gap, peak since last refresh, instantaneous queue depth, stream xruns, empty/full events, and skipped frames. Receiver jitter is smoothed absolute interarrival deviation from nominal. Gap percentage counts unresolved sequence holes since first reception. Endpoint estimates project frame counters onto AAudio monotonic timestamps when available. They exclude external processing. Do not add RTT or arbitrary buffer capacities to infer acoustic latency.

## Hardware benchmark

Use [the acoustic procedure](MEASURE.md). Log a fresh row for each change. Verify 10 minutes per promising configuration, then a longer two-singer run. Record dropouts even if no counters move.

Remaining work includes adaptive jitter target tuning, longer drift and disconnect tests, route and capture interruption testing, 4 channels, QR pairing, device-specific tuning, and polished UI. Vocal EQ, gate, compressor, reverb, echo and feedback suppression await a measured dry baseline. No latency or feedback guarantee.

## Optional Mac receiver for a direct wired microphone path

Use the Mac as the microphone receiver and leave KaraFun on the TV. Start with wired headphones. Alternatively, with the amplifier turned down, connect the Mac headphone output to one Fosi RCA input using a stereo 3.5 mm to dual RCA cable. Keep Bluetooth disconnected from the amplifier. This sends vocals to wired speakers while the backing track remains on the TV. It does not mix both sources into the same RCA input.

The prototype needs Apple command line tools and OpenSSL 3 (installed here via Homebrew). Set OPENSSL_PREFIX on other installations. Select a built-in or USB output at 48 kHz before launch. Replace MAC_PRIVATE_IP with the LAN address of the Mac. The receiver binds only that IPv4 address. Use a trusted network. The optional 128-frame request temporarily changes the selected audio device's system-wide buffer while running. Omit ROOMMIC_FRAMES to leave it unchanged. Normal exit, Ctrl-C and termination request restoration. A forced kill or crash can prevent that.

```sh
mac/build.sh
ROOMMIC_FRAMES=128 .tools/roommic-mac MAC_PRIVATE_IP 16 300
```

1. Enter the Mac IP and fresh displayed key manually on the phone. Choose Voice Performance, exclusive, 5 ms packets and Custom with one burst. Start capture muted. Watch for receipts. The Mac accepts one sender for the lifetime of the process.
2. Turn down hardware volume first. Keep the phone away from the speakers. Unmute the phone and enter **u** then Return on the Mac to enable 10% master playback. **m** then Return mutes. **q** then Return ends the receiver. Stop capture on the phone separately. Stop before unplugging headphones. If the sender restarts, restart the receiver to issue a fresh key.
3. This is a single-input bench receiver with no discovery, reordering or vocal effects. The final argument is a run timeout in seconds. The CLI reports the callback's scheduled lead in microseconds, queue depth, peak and frame loss indicators. Neither scheduled lead nor network RTT establishes acoustic latency. See [tests](MEASURE.md).

### First usable listening baseline

The singer found this configuration probably usable during a short voice test. To reproduce it, use the 128-frame Mac command above with a 16 ms queue target and built-in speakers. Use one S25 Ultra in Send microphone mode with Voice Performance, exclusive capture, one burst, 5 ms packets and 150% input gain. The Mac master is 10%. Start with low speaker volume. Reduce input gain if louder vocals clip. Test a full song with KaraFun on the TV before changing any buffers. Actual acoustic latency is still unknown.

## Linux PipeWire receiver (Ubuntu 24.04 NUC / mini-PC)

Use a Linux PC on wired Ethernet with direct analog 3.5 mm or USB DAC output into the amplifier (bypassing TV HDMI audio latency). PipeWire mixes RoomMic's low-latency stream alongside browser audio (such as KaraFun Web in Chromium/Chrome) on the same output without audio-focus conflicts. Supports up to 4 simultaneous singers with reordering, per-channel gain/mute, live queue target tuning, and optional Avahi DNS-SD discovery (`_roommic._udp`).

### Desktop mixer

![RoomMic mixer showing simulated input levels](docs/linux-mixer.png)

*Preview with simulated singers. The sample code and measurements are illustrative.*

The window runs the same PipeWire receiver as the terminal. It starts a new muted room at 48 kHz, requesting a 128-frame quantum, 12 ms queue target and 25% master volume. No SSH access from the development Mac is needed. Use the NUC's logged-in graphical desktop for the window. You can install the package through your existing SSH session.

**Install the Ubuntu 24.04 x86-64 package**

1. Stop any existing terminal receiver with `q` and Return. Place `roommic_0.2.0_amd64.deb` on the NUC.
2. In the directory containing the package, run `sudo apt install ./roommic_0.2.0_amd64.deb`. Apt may need network access for missing dependencies.
3. Open **RoomMic** in the NUC's Applications menu. Alternatively run `roommic-gui --fullscreen` from a terminal in the desktop session. Run as the desktop user. PipeWire should already be running in that session.

**Build the GUI from this repository instead**

Install the receiver build dependencies below and `sudo apt install python3-pyqt6`. From the project root, run `linux/build.sh` and then `/usr/bin/python3 linux/gui.py`. On x86-64 Ubuntu 24.04, `python3 linux/package.py` packages the built receiver and window into `build/roommic_0.2.0_amd64.deb`. The terminal-only receiver still works without Qt.

**First sound check**

1. Select the wired output in Ubuntu Sound settings and start with the amplifier turned down. Check that the mixer shows PipeWire and **Master muted**. Use the displayed receiver IP and code in the phone app. **Hide** conceals the code on shared screens. Stop and restart the receiver to generate a new one.
2. Unmute the phone. Its input meter should move as you speak. Mic meters are before the channel faders, so a muted channel can still show input. **CLIP** means reduce the phone gain. A connected phone sending silence can still count as active.
3. Click **Unmute master**. Confirm that the master meter responds and the selected speakers play. Master shows the signal after the limiter, before the operating system and amplifier. **Esc** mutes all RoomMic output while the window has focus. **F11** toggles full screen. These are local shortcuts. Use the phone's mute when KaraFun has focus.
4. Open **Show details** for callback gap, requested output, packet duration, jitter, late packets, queue empties, overflows, skipped frames and resampling trim. Queue depth is shown in ms on each channel. Orange warnings flag recent queue interruptions. Adjust the target in the top bar while running. A smaller target can increase dropouts. Confirm stability before lowering it. PipeWire's reported delay is an estimate for one part of the path. It cannot measure sound leaving a speaker.
5. **Stop receiver** or close the window to stop the receiver. Stop capture separately on the phones. Faders and mute follow the channel slot if a phone is replaced. After restart, every channel starts at 75%, the master is muted, and the current queue target is retained while the window stays open.

Optional launch flags include `--quantum 128 --target 12 --master 25 --sink NODE_NAME --bind PRIVATE_IP --no-mdns --fullscreen`. Omit `--sink` for the system default. For a large TV with small text try `QT_SCALE_FACTOR=1.5 roommic-gui --fullscreen`.

**Troubleshooting and testing**

If the receiver port is busy, quit any other receiver on that host before starting. If the output is idle, check `wpctl status`, desktop session and sink selection. If discovery fails, enter the displayed private IP manually. The GUI communicates with its child over private pipes. It does not open an HTTP control port. The child exits on control-pipe closure or four seconds without a GUI heartbeat.

Run the following from the project root to exercise commands, output metering, stop/restart and errors without a sound device. This fixture simulates input and PipeWire status, and uses the real receiver core and panel message format.

```sh
mkdir -p .tools
g++ -std=c++20 -O2 -Wall -Wextra tools/panel_fixture.cpp -lcrypto -o .tools/panel-fixture
QT_QPA_PLATFORM=offscreen /usr/bin/python3 tools/panel_test.py
```

### Terminal receiver

Install build dependencies on Ubuntu 24.04 and build:

```sh
sudo apt update
sudo apt install -y g++ pkg-config libpipewire-0.3-dev libssl-dev avahi-utils
linux/build.sh
```

If Ubuntu's firewall (`ufw`) is active, allow RoomMic's UDP port on your LAN. Replace YOUR_LAN_CIDR with the local network range:

```sh
sudo ufw allow from YOUR_LAN_CIDR to any port 41748 proto udp
```

Select your analog 3.5 mm or USB DAC output in Ubuntu Sound settings (or list PipeWire sinks with `pactl list short sinks` and pass `--sink <node.name>`), then run:

```sh
.tools/roommic-linux --quantum 128 --target 12 --master 25
```

1. By default the receiver auto-detects the private LAN IPv4 (preferring Ethernet over Wi-Fi), binds UDP `41748`, generates a fresh 6-character room code (e.g. `K7P-4M9`, stretched via PBKDF2-HMAC-SHA256 to a 128-bit AES-GCM key; legacy 32-hex keys also work via `--key`), advertises `_roommic._udp` via Avahi, and starts **muted**. Pass `--bind <LAN_IP>` to choose a specific interface, or `--quantum 64` once 128 frames is verified glitch-free.
2. On the phone, RoomMic opens directly to **Send microphone**. Tap **Find receiver on LAN** (or enter the displayed LAN IP), type the 6-character room code (dashes/case ignored), choose `Voice performance`, exclusive capture, 1 burst, and 5 ms packets (or try 2.5 ms on Ethernet), then start muted and confirm receipts appear.
3. Turn amplifier volume down, unmute the phone, then enter `u` + Return on the NUC to unmute master output. Interactive commands: `u`/`m` (master unmute/mute), `v <0-100>` (master %), `c <1-4> <0-150|m|u>` (singer channel gain/mute), `t <2-80>` (live queue target ms), `s` (status), `k` (reprint key), `q` (quit).
4. Host unit tests for the shared multi-channel receiver core:

```sh
clang++ -std=c++20 -O2 -Wall -Wextra -I/opt/homebrew/opt/openssl@3/include tools/linux_core_test.cpp -L/opt/homebrew/opt/openssl@3/lib -lcrypto -o /tmp/roommic-linux-core-test && /tmp/roommic-linux-core-test
# On Ubuntu/Linux:
g++ -std=c++20 -O2 -Wall -Wextra tools/linux_core_test.cpp -lcrypto -o /tmp/roommic-linux-core-test && /tmp/roommic-linux-core-test
```
