# Engineering guide

## Audio and control paths

| Component | Responsibility |
| --- | --- |
| [Android service](../app/src/main/java/dev/roommic/Session.kt) and [AAudio engine](../app/src/main/cpp/engine.cpp) | Foreground capture, local monitor or two-channel playback. The UI starts the session. Native callbacks use preallocated storage. |
| [Android transport](../app/src/main/java/dev/roommic/Link.kt) | Mono PCM16 at 48 kHz. UDP packets contain 48, 96, 120, 240 or 480 frames. The sender defaults to 96 frames. |
| [Browser capture](../linux/ui/mic-worklet.js) and [guest bridge](../linux/mic_bridge.py) | AudioWorklet sends 96-frame blocks over a secure WebSocket. The host converts them to local RoomMic packets. Browser scheduling and TCP stalls differ from Android UDP. |
| [Linux receiver](../linux/receiver.cpp) and [mixer](../linux/core.h) | Four input slots, packet validation, per-channel gain, mute, master limiting and playback. |
| [Frame queue](../app/src/main/cpp/queue.h) | Single producer and consumer, stale-frame skipping, fade on starvation and interpolation with up to 1500 ppm trim. Trim describes controller action, not measured clock drift. |
| [LAN server](../linux/lan.py) and [mixer](../linux/ui/mixer.js) | Authenticated control requests and streamed snapshots. The desktop app keeps HTTPS available between rooms and opens audio only for a room. |
| [Tauri host](../linux/tauri/src/main.rs) | Native window with bundled web assets. It starts the LAN server, or joins the background service, over a private per-user Unix socket. The unified executable also runs the receiver, LAN panel and service commands. |

The Android service requests wake and Wi-Fi locks during a session. Android playback uses shared output without requesting audio focus. Other players or OS policies may still interrupt it. The Android sender can allocate on the network thread. The browser worklet transfers fresh buffers. Neither path guarantees glitch-free performance.

## Discovery and trust

Discovery uses local UDP 41747 or DNS-SD where available. The sender can also use a private IPv4 address. Discovery advertises an endpoint. The guest code is shared separately.

The native UDP payload on 41748 uses AES-128-GCM. The 20-byte header carries stream ID, sequence and sample offset. A fresh six-character code is generated for each room. The native protocol also accepts legacy 32-hex keys. Short codes are convenient shared credentials with limited entropy. The guest QR carries the code in the URL fragment. Anyone with it can participate. There is no per-singer identity or audited pairing protocol. Only use a trusted private network.

The receiver echoes a tag every 100 accepted sequence positions. A reply is a liveness indicator and includes scheduling time. It does not authenticate a listener or confirm that audio reached a speaker. The receiver holds one reordered packet and inserts up to two silent packets for a gap. A Linux slot may be replaced after three idle seconds. A phone that returns from the same IP address takes its previous slot once the old stream has been silent for 250 ms. The guest bridge tells the receiver which phone is behind each of its ports. Each new singer starts with fresh queue state and 75% channel gain.

Both senders apply boost through an instant limiter at about −0.4 dBFS. Their loudness warning means the phone's own input was full, which no gain setting can repair. In the Linux receiver each mic passes a 90 Hz high-pass, a 3:1 leveler (threshold −20 dBFS, 12 dB makeup, backing off below −50 dBFS), its effect and then its fader. The sum passes Master and a limiter at −1 dBFS that leaves lower levels untouched. None of these stages delays the plain voice. Chipmunk, Monster, Alien, Clone choir and Tipsy shift pitch by jumping between whole pitch periods, which delays the shifted sound by several milliseconds. The effect choice stays with the mixer strip when another singer takes the slot. The limiter is in [vocal.h](../app/src/main/cpp/vocal.h), and leveling and effects are in [voices.h](../linux/voices.h).

The room code is the only credential in a URL. A guest sends it to `/join` and gets a random token, which their browser keeps. The [first guest to join](../linux/roles.py) is the boss, and only the boss's token can use the mixer and service endpoints. Ten wrong codes block an address for up to a minute. Anyone who can read the code before the boss joins can become the boss. Verify the certificate fingerprint against the launcher before use. Keep state volumes, signing keys, raw recordings and identifiable logs out of Git. The desktop window controls the mixer over its same-user socket and does not need a token.

## Reproduce the checks

From the repository root on Ubuntu with a C++20 compiler, OpenSSL development files, Python 3 and OpenSSL CLI installed, run the following. These tests use generated samples and loopback network interfaces.

```sh
set -e
mkdir -p .tools
for name in queue probe linux_core jitter; do
    g++ -std=c++20 -O2 "tools/${name}_test.cpp" -lcrypto -o ".tools/$name"
    ".tools/$name"
done
g++ -std=c++20 -O2 tools/panel_fixture.cpp -lcrypto -o .tools/panel-fixture
python3 tools/acoustic.py selftest
python3 tools/settings_test.py
python3 tools/pipewire_routes_test.py
python3 tools/web_test.py
python3 tools/lan_test.py
python3 tools/room_lifecycle_test.py
```

For the browser test only, use Chrome and Node 20 or newer. No Node runtime is required by the app.

```sh
npm ci --ignore-scripts --prefix tools/browser
NODE_PATH="$PWD/tools/browser/node_modules" node tools/browser_test.cjs
```

Use the [Android guide](android.md) to build and run instrumentation. The [workflows](../.github/workflows) also exercise Linux packages, signed update staging, simultaneous playback from the packaged app through a PipeWire monitor, and Tauri on a virtual display. Some CI scripts change network interfaces or system services on disposable runners. Do not run those scripts on a shared media server.

## What still needs a physical test

- Verify analog playback alongside real Chromium and KaraFun. Try both launch orders, seek, pause, mute and end room.
- Measure dry acoustic delay, long-session drift, Wi-Fi recovery and independent singers using the [measurement guide](../MEASURE.md).
- Check phone permissions, calls, lock screen, screen-off Wi-Fi and TV remote controls on intended devices.
- Test browser certificate trust, mic selection, QR scanning and background behavior on each mobile browser.

The current scope is a dry vocal path. EQ, reverb, feedback suppression, desktop auto-login and automated song control are outside this build.
