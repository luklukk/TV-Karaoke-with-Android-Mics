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

## Linux Docker receiver with direct ALSA

Use this on a Linux host with Docker Engine and Compose v2. A lightweight HTTPS launcher waits for **Start room**. Only an active room opens the ALSA playback device exclusively. **End room** releases the audio hardware, stops discovery and disconnects guests. Losing the last host tab mutes on disconnect and ends the room after a 10-second grace period. The browser mixer, encrypted audio, four channels and timed mute on browser loss are shared with the desktop receiver. The container needs no desktop, PipeWire, WirePlumber, SSH session or Docker socket. Building needs internet access. Playback works offline.

### Start on the NUC

Run from the repository root as the regular Docker user. Verify `aplay -l` shows analog output at card 0 (PCH), device 0. Stop speaker-test first and keep the amp low. Build before stopping the old receiver. If migrating from RoomMic's user service, stop its timer as well to avoid conflicts. Check which units were previously enabled before disabling them.

```sh
git pull --ff-only
docker compose version
linux/docker/roommic build
# Only for an existing systemd installation
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user is-enabled roommic-lan.service roommic-update.timer
systemctl --user disable --now roommic-update.timer roommic-lan.service
# Replace the example with the NUC's private IPv4 address, or omit ROOMMIC_IP for auto
ROOMMIC_IP=192.168.1.25 linux/docker/roommic up --no-build
```

For an offline deployment, download the amd64 artifact from the [Docker ALSA workflow](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/actions/workflows/docker.yml), unzip the whole archive and run `sh roommic up` in the extracted directory. The download includes the image, [standalone Compose file](linux/docker/compose.yaml), launcher and [portable setup guide](linux/docker/README.md). The source checkout uses the same definition with a build section added at the root.

The helper looks up the numeric audio group, starts the container detached and prints a **private** HTTPS link and SHA-256 certificate fingerprint. Verify the fingerprint in the browser. The old service's bookmark does not control the container. Use `linux/docker/roommic link` to retrieve the new one. Keep the link and its fragment private. The named Docker volume stores the token and TLS key. Docker starts the container after reboot when the daemon is enabled, unless you explicitly stop it.

Use a trusted LAN, allow TCP 41749 and UDP 41747–41748 only from that LAN, and avoid port forwarding. The container uses host networking. Tap **Start room**. Use Mic QR for browser microphones or Android LAN discovery. Manual IP and room code also work. Avahi is disabled. Keep the browser open. Check for **ALSA · streaming**, select a 12 ms queue, verify Master starts muted at 25%, and unmute only when ready. Start with quiet generated chirps and check both meters and the physical speaker. Mute after testing.

### Live ALSA buffer controls

Open **ALSA buffer & jitter** above the mixer in a Docker room. The top readout is the actual hardware period and total buffer. The selectors preview a request in frames and milliseconds at 48 kHz. Choose 64, 96, 128, 256 or 512 frames and two to four periods. **Mute & apply** mutes everyone, briefly stops the writer, clears stale playback data and renegotiates on the same ALSA handle. Check the actual sizes and unmute Master manually. The room code, queue setting and HTTPS session stay in place on success. Drivers may round requests. If negotiation fails, the receiver tries the last working settings. If even those fail, the room closes. Retry from the launcher. Live settings are session-only. Each fresh room starts with the configured period, three periods and adaptive buffering enabled.

**Adaptive jitter buffer** makes Queue target the starting value for each singer. If the audio thread runs out of samples it re-primes that channel with 2 ms more protection, up to 8 ms extra and an 80 ms total setting. After each three seconds of uninterrupted playback the reserve drops 1 ms. The drift controller brings actual depth toward the target over time. A large Wi-Fi outage can still interrupt playback. The diagnostics show instantaneous depth on the strip and effective target in the channel details. Empty, full and skipped counts are relative to the current sender session. Turning adaptation off returns to the fixed target for controlled comparisons.

For latency tests, keep master volume low and hold phone position, packet size and queue constant. Start with 128 × 3, then try 96 × 3, 64 × 3 and 64 × 2. These request 8, 6, 4 and 2.67 ms of buffer capacity. Record the negotiated sizes, changes in xruns and per-channel counters, and acoustic results separately. Revert on glitches or rising xruns. Compare fixed and adaptive queues in a separate pass.

### Tune and maintain

* Defaults are `ROOMMIC_SINK=hw:0,0`, `ROOMMIC_CONTROL=/dev/snd/controlC0`, `ROOMMIC_PCM=/dev/snd/pcmC0D0p`, `ROOMMIC_PERIOD=128` and `ROOMMIC_TARGET=12` ms. Set overrides on each `up` or export them in the shell. For another card, change all three device settings together. The helper expects both device nodes to share a non-root group. Only control and playback nodes are mapped into the non-root container.
* The backend requires 48 kHz interleaved stereo S16_LE. It asks for three periods and displays negotiated period and buffer sizes, xruns and a sampled ALSA delay after a write. The delay excludes capture, transport and downstream analog stages. Compare 128, 96 and 64 frames with repeated acoustic tests. Try 256 or 512 if xruns increase. No automatic fallback to a dummy sink.
* Use `linux/docker/roommic status` and `linux/docker/roommic logs`. For a busy device, inspect `fuser -v /dev/snd/pcmC0D0p` on the host. Release the conflicting player. For silence, check the host analog mixer mute, jack and amp. No host sound settings are changed. A busy or missing card prevents startup.
* **Restart service** in the mixer restarts the container via Docker's restart policy. The link survives and the launcher returns to idle. The next room starts muted with a new code. **Check for updates** compares the build commit with GitHub main on demand. To deploy changes run `git pull --ff-only` then repeat `linux/docker/roommic up` with the same settings and **omit** `--no-build` to rebuild. Host systemd auto-updates do not manage Docker. The Docker ALSA receiver workflow also saves a tested amd64 image archive for 14 days.
* To roll back, run `linux/docker/roommic down` and re-enable the units you previously used with `systemctl --user enable --now roommic-lan.service roommic-update.timer`. The container identity volume is retained.

## Linux PipeWire receiver (Ubuntu 24.04 NUC / mini-PC)

### RoomMic 0.7.1 · one Linux executable

The user confirmed that the phone connected, started a session and sent audio to the NUC with the preceding LAN build. Speaker playback, acoustic latency, the new unified build on that NUC and coexistence with KaraFun still need a physical check.

[Download the Ubuntu 24.04 amd64 installer](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/download/roommic-v0.7.1/roommic_0.7.1_amd64.deb) or the [single executable](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/download/roommic-v0.7.1/roommic-0.7.1-linux-amd64). The installer adds a desktop entry, service units and compatibility links to the same executable. It retains the `roommic-lan` package name to upgrade 0.6.0 and replaces prior RoomMic GTK/WebKit desktop and Qt/browser packages. Review apt's proposed changes before accepting. Use the regular PipeWire account for all app commands.

| Command | Behavior |
| --- | --- |
| `roommic` | Opens the desktop mixer when a display is available and shows help over headless SSH |
| `roommic gui` | Opens Tauri and joins the current user's running unified LAN room, or starts a local-only room |
| `roommic lan` or `roommic cli` | Starts a foreground HTTPS mixer and prints its private link |
| `roommic terminal` | Runs the native interactive terminal mixer without a web server |
| `roommic service status` | Checks the installed background receiver and timer |
| `roommic service link` | Shows the private service link and TLS fingerprint |
| `roommic --version` | Prints the installed executable version |

**Upgrading a NUC with the 0.6.0 boot service**

Stop phone capture and close the old GUI. Run the following over SSH. This one-time apt upgrade is necessary for the system libraries and desktop entry. The old LAN-only update channel will not silently install desktop dependencies.

```sh
wget https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/download/roommic-v0.7.1/roommic_0.7.1_amd64.deb
apt -s install --no-install-recommends ./roommic_0.7.1_amd64.deb
systemctl --user stop roommic-lan
sudo apt install --no-install-recommends ./roommic_0.7.1_amd64.deb
systemctl --user daemon-reload
systemctl --user start roommic-lan
roommic service link
```

The service keeps the account's link token, certificate for the same IP, configuration, boot setting and update timer. Restarting generates a new phone pairing code. Enter it on the phone. Open **RoomMic** from the NUC desktop as the same user to see **Shared LAN room**. Changing a fader or mute affects everyone. Closing the desktop window disconnects that controller. The service keeps running and mutes when the last controller disconnects. **Stop for everyone** ends the shared room. If using a standalone desktop room, closing its window stops its receiver.

**Fresh desktop installation**

Install the .deb with the apt command above. Open RoomMic from the applications menu. Use the boot instructions below for background operation. If you want both the local window and remote browsers, start the service or foreground LAN mode first, then open the window. Desktop attachment uses a private Unix socket under the same user's `XDG_RUNTIME_DIR`. Standalone terminal mode owns the UDP port and should run on its own.

**Portable executable**

```sh
chmod +x roommic-0.7.1-linux-amd64
./roommic-0.7.1-linux-amd64 --help
./roommic-0.7.1-linux-amd64 lan
```

The portable file has all RoomMic code and assets inside it. All modes dynamically link the Ubuntu GTK 3, WebKitGTK 4.1, PipeWire and OpenSSL runtimes. LAN control and service management use Ubuntu's Python 3.12 standard library, iproute2 and OpenSSL. No Node, npm, pip, Electron or Qt is required. Use the installer for systemd integration. For a minimal headless machine without WebKitGTK the [separate 0.6.1 release](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/tag/lan-v0.6.1) remains available.

### Boot service and automatic LAN updates

Use the Ubuntu 24.04 amd64 **Debian package** for this setup. The portable executable alone does not install systemd units. Stop the old terminal receiver or Tauri mixer first. SSH into the NUC as the regular account that owns PipeWire. Avoid a root shell.

```sh
wget https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/download/roommic-v0.7.1/roommic_0.7.1_amd64.deb
sudo apt install --no-install-recommends ./roommic_0.7.1_amd64.deb
sudo loginctl enable-linger "$USER"
roommic-service enable --auto-update
```

The last command enables the service now and at boot, turns on the daily timer and prints the private HTTPS link and SHA-256 certificate fingerprint. Use `roommic-service enable` on a fresh installation to omit automatic updates. [Lingering](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html) starts the entire user's service manager at boot and keeps it running across logouts. It applies to all enabled services for that user. The receiver and updater run without root. There is no need to leave SSH or a browser open.

**Connect and verify**

- Open the full private link on a trusted laptop. Compare the browser's certificate fingerprint against `roommic-service link` before accepting a self-signed certificate. Bookmark the full link from the terminal, including its fragment. The page clears the fragment from the address bar.
- The service stores its token, link and TLS key under `~/.local/state/roommic-lan/` with owner-only permissions. The token persists across restarts. The default certificate is reused for the same IP and renewed at startup near expiry. A changed LAN address changes the URL and certificate. A DHCP reservation helps. The **phone room code** is fresh at every receiver restart. Output always starts muted.
- Close the SSH session. Check the browser mixer again, then test after the next NUC reboot before logging into its desktop. Test low-volume audio separately. Lingering can start PipeWire without granting a logged-out user access to physical audio hardware. Check `wpctl status` for the actual output device if the web page works but audio is silent. Leave the unified service running when you open Tauri.
- The receiver retries after network or startup failures. For multiple network interfaces, create `~/.config/roommic-lan/environment` with a line such as `ROOMMIC_OPTIONS="--bind 192.168.68.50 --target 12 --quantum 128"`, substituting the NUC's own IP. Restart using `systemctl --user restart roommic-lan`.

| Command as the normal user | Action |
| --- | --- |
| `roommic-service link` | Print the current private URL and certificate fingerprint |
| `roommic-service status` | Show selected version, service state and update timer |
| `roommic-service rotate` | Revoke the private link and restart the room muted |
| `roommic-service update` | Check now and install an eligible update while idle |
| `roommic-service auto-on` / `roommic-service auto-off` | Enable or disable scheduled checks |
| `roommic-service rollback` | Return to the retained previous version when idle and turn off scheduled updates |
| `systemctl --user stop roommic-lan` | Stop until manually started or the next boot |
| `roommic-service disable` | Stop and disable both service and timer |
| `journalctl --user -u roommic-lan -u roommic-update -n 50 --no-pager` | Read recent service and update logs |

Disabling RoomMic leaves lingering alone. If you enabled it solely for RoomMic and no other user services depend on it, undo it separately with `sudo loginctl disable-linger "$USER"`.

**Service controls in the browser**

Open the existing private HTTPS link and select **Service** in the header. The panel shows the version running on the NUC. A manually launched foreground receiver shows **Updates** with no service restart action.

- **Check for updates** checks the current product's stable GitHub channel and links to a newer eligible release. The check leaves the room alone and does not install anything. Successful checks are cached for one minute. Without internet access, the mixer continues working and reports that the check is unavailable.
- **Restart service** requires confirmation with **Restart for everyone**. It mutes the master, ends all singers' sessions, and exits the managed receiver. The packaged systemd user unit restarts RoomMic after ten seconds. The NUC stays on. Browser controllers wait for a different service instance and reload with the same private link. The new room starts muted and the phones need its new code. If the page cannot reconnect after 45 seconds, reload or check `roommic-service status`.
- Anyone with the private link can perform these actions. Use `roommic-service rotate` to revoke the link. A restart by itself preserves the link. **Stop receiver** ends only the audio room, leaving the service online.

Existing installations can get this panel through their own signed update channel (LAN 0.6.1 or unified 0.7.1). Stop phone senders, close mixer windows and tabs, and wait 60 seconds with the service running. Run `roommic-service update` as the normal NUC account or wait for the enabled daily check. Open the private link again. The running service can be newer than the installed desktop package.

**How the updater works**

The [systemd timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) checks daily around 04:00–04:30 NUC local time, with catch-up after missed runs. The receiver works offline. Only the optional update check needs GitHub access. Close mixer tabs and stop phone senders for at least a minute to allow an update. If busy or offline the service keeps running and the timer tries again the following day.

The updater selects newer stable `roommic-vX.Y.Z` releases from the [repository releases](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases) containing both the matching amd64 executable and detached signature. It skips prereleases and other products. [OpenSSL](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/) verifies the executable using the pinned Ed25519 public key before staging it. The embedded version must match the release. It switches the user's active service runtime, restarts the receiver and reverts on failed startup. This checks process readiness, not physical playback. The desktop shortcut, foreground commands, management command, systemd units, trust key and OS libraries stay at the installed Debian package version. Those require an explicit package upgrade. A successful update starts a new muted room and changes the phone code.

### Foreground CLI receiver with LAN browser control

Use `roommic lan` over SSH as the PipeWire user if the boot service is disabled. Keep this terminal open. You can then open the desktop app or multiple laptop browsers. The old command `roommic-lan` is a compatibility link.

**Connect from a laptop**

1. Keep the launcher running. Open the full **Private mixer link** printed in the terminal, including everything after `#`, in a current browser on the home LAN. No SSH tunnel or laptop installation is needed. Anyone with the link and network access can control the room and see its pairing code. Share it only with trusted people. Quit and relaunch the CLI to revoke it.
2. The default HTTPS certificate is self-signed and generated on each launch. If the browser warns, inspect the certificate details and compare its SHA-256 fingerprint with the terminal before proceeding. Ignore letter case and colon separators. If you cannot confirm a match, stop. To use your own trusted certificate pass `--cert /path/cert.pem --key-file /path/key.pem` with the NUC's IP in the certificate's subject alternative names.
3. Enter the displayed **receiver IP and room code** on the phone. Start with low amplifier volume. Unmute the phone, confirm meter movement, then unmute Master. The laptop only exchanges status and controls. Audio travels from the phone to the NUC over UDP.
4. Multiple browsers can move the same controls. Closing one leaves the others connected. When the server detects the last disconnect, it mutes the master and retains the room and faders. Detection can take time with a sleeping laptop or failed Wi-Fi. Always mute before leaving. **Esc** mutes with the page focused. In the launcher terminal use `m` then Enter for master mute and `q` then Enter or Ctrl+C to quit. Stop phone capture separately. **Stop receiver** ends the shared room for everyone but leaves the CLI listening. Starting again generates a new phone code.

The CLI automatically prefers the default route's private IPv4 address. Use `--bind NUC_LAN_IP` to pick another private interface for both audio and HTTPS. Optional flags include `--port 41749 --quantum 128 --target 12 --master 25 --no-mdns --sink NODE_NAME`. Allow TCP 41749 for browser control and UDP 41748 for mic audio only from your trusted LAN if the NUC firewall blocks them. Do not forward these ports on your router. Guest Wi-Fi client isolation may prevent access.

Unlike the single-tab local browser launcher, the LAN server owns a persistent receiver and distributes its latest status to authorized sessions. It checks private IPv4 sources, the Host and Origin headers, a random launcher token and a per-stream control ID. Slow clients skip stale snapshots. No cloud service or internet connection is required during use. See [Python TLS contexts](https://docs.python.org/3/library/ssl.html#ssl.SSLContext) and [OpenSSL certificate generation](https://docs.openssl.org/3.0/man1/openssl-req/) for the libraries used.

### Desktop mixer and first sound check

![Tauri mixer on the Ubuntu virtual display with simulated inputs](docs/tauri-mixer.png)

*The Ubuntu UI test uses simulated inputs and synthetic readings.*

**First run**

1. Select the wired output in Ubuntu and keep the amplifier low. Check for **Receiver running**, the LAN IP, room code and **Master muted**. If the audio port is occupied, stop the old receiver and click **Start receiver**.
2. Enter the displayed IP and code on the phone. Unmute the phone and check its input meter. Click **Unmute** under Master to hear it. Press **Esc** to mute output while the mixer has focus. Press **F11** to toggle fullscreen. Use the phone mute if another application has focus.
3. Open diagnostics and confirm PipeWire is streaming. Watch callback size, jitter, gaps and empty counts. Begin with the default 12 ms queue target and lower it only after confirming stable playback. PipeWire delay excludes other parts of the acoustic path.
4. In local-only mode stop or close the mixer to end the room. In shared mode closing the desktop window leaves the server running. Stop capture on the phone separately. Restarting creates a new code and restores muted defaults. The receiver also exits after four seconds without control messages.

**Build from source on Ubuntu 24.04 amd64**

A current stable Rust toolchain with Cargo and the following packages are needed only on the build machine. The GitHub Actions workflow also builds the two packages.

```sh
sudo apt install --no-install-recommends build-essential pkg-config libpipewire-0.3-dev libssl-dev libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev
./linux/desktop.sh
```

Build outputs go to `build/`. The Rust host links the C++ audio engine, and the build appends the Python modules and web assets as an importable ZIP to the same ELF file. Running a receiver child invokes that same executable. Use the assembled file from `build/` for testing. The shared HTML assets are in `linux/ui/`. The Tauri entry point and command validation live in `linux/tauri/src/main.rs`.

### Legacy local-only browser mixer

![RoomMic web mixer with simulated microphones](docs/web-mixer.png)

*Simulated inputs and readings. This screenshot contains no hardware measurements.*

RoomMic uses a local HTML/CSS/JavaScript panel. The native C++ process handles UDP, mixing and PipeWire. Only commands and meter snapshots pass through a Python 3 standard-library server. No Qt, Electron, Tauri, npm, pip or cloud service is required. Use a current Chromium or Firefox browser. For the portable Ubuntu 24.04 x86-64 build, the NUC needs the usual PipeWire, OpenSSL 3 and system C/C++ runtime libraries. Avahi discovery is optional.

Stop any previous terminal receiver with `q` and Return. Run as the logged-in audio user. For the [portable build](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases/download/linux-v0.3.0/roommic-web-0.3.0-amd64.tar.gz) extract the archive and launch from a desktop terminal on the NUC.

```sh
tar xzf roommic-web-0.3.0-amd64.tar.gz
python3 roommic-web/web.py --open
```

For an existing source checkout with build dependencies installed, run from the project root.

```sh
git pull --ff-only origin main
./linux/build.sh
python3 linux/web.py --open
```

Keep the terminal open. If launching from SSH, omit `--open` and open the full private link printed by the launcher in the **NUC browser**. To use a browser on the controlling laptop instead, forward TCP 41749 through the existing SSH setup with `ssh -L 41749:127.0.0.1:41749 user@NUC` and use the same printed link there. Keep the link private. The server binds only to 127.0.0.1 and checks the request host, origin, launcher token and room session. No HTTP port needs opening on the LAN. The phone still uses the NUC's LAN IP and room code for UDP audio.

1. Select the wired output and start with the amp low. The first local-only mixer tab launches a fresh room with the master muted, 25% volume, 12 ms queue target and requested 128-frame quantum. Pair the phone, then unmute it to check its input meter. Input meters are pre-fader. Use **Hide** to conceal the room code on a shared display.
2. Click **Unmute** under Master. The master meter shows post-limiter signal before the OS and amp. Use **Mute all** or **Esc** with the page focused. When KaraFun is focused use the phone mute. Browser fullscreen is available through F11.
3. Expand **Audio & network diagnostics** for packet and callback stats. Queue depth and sequence gaps appear under each mic. PipeWire delay only estimates part of the output path. Check for increasing empty counts and glitches before lowering the queue target. Measure end-to-end latency separately.
4. Stop receiver before closing the tab. Closing or reloading breaks the stream and stops that room when the server detects the disconnect. A new room starts muted with a fresh code and default settings. A frozen tab may keep its connection open. Ctrl+C in the launcher terminal shuts down the server. Stop capture on the phone separately.

Options include `--port 41749 --target 12 --quantum 128 --master 25 --sink NODE_NAME --bind PRIVATE_IP --no-mdns`. The bind option affects UDP audio only. If the port is busy check for a previous launcher. From a native x86-64 Ubuntu 24.04 build, `python3 linux/package.py` creates both the portable archive and an optional Debian package in `build/`. The package provides `roommic-gui` and a desktop entry. The earlier Qt frontend is still available from source via `python3 linux/gui.py` if you already use PyQt6.

Test the web bridge with simulated audio and the native mixer core using the build dependencies below.

```sh
mkdir -p .tools
g++ -std=c++20 -O2 -Wall -Wextra tools/panel_fixture.cpp -lcrypto -o .tools/panel-fixture
python3 tools/web_test.py
```

### Terminal receiver

Install build dependencies on Ubuntu 24.04 and build:

```sh
sudo apt update
sudo apt install -y g++ pkg-config libpipewire-0.3-dev libssl-dev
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
