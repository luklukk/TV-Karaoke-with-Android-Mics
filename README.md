# RoomMic

Use phones as wireless karaoke microphones on a private Wi-Fi network. RoomMic is a Linux desktop app that mixes up to four singers and plays them through the same speakers as your music. It runs locally without an account or a cloud relay.

**On a shared media PC**, open RoomMic and play KaraFun in Chromium from the same signed-in desktop. PipeWire mixes the vocals and backing track through one output. Send video to the TV over HDMI and choose the analog jack or USB DAC feeding your amplifier for audio. The microphone still has capture, network and buffering delay.

See the [development handoff](docs/handoff/README.md) for the latest verification status and hardware test checklist.

## Install

RoomMic needs a 64-bit Intel or AMD PC running Ubuntu 24.04 or newer with a desktop. Open a successful [Unified Linux app build](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/actions/workflows/tauri.yml?query=branch%3Amain), download `desktop` and unzip it. GitHub may require sign-in. [Signed releases](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases) can lag behind main. You can also [build it from source](docs/linux.md#build-and-install).

```sh
sudo apt install ./roommic_*_amd64.deb
```

Any administrator account can install the package. Open **RoomMic** from the application menu of the account that is signed in at the screen, because that account owns the speakers. Starting it over SSH from a different account finds only **Dummy Output**.

To open it at every sign-in, run this once as the signed-in account.

```sh
mkdir -p ~/.config/autostart && cp /usr/share/applications/roommic.desktop ~/.config/autostart/
```

To upgrade later, press **Updates** in the RoomMic window.

If you wipe the PC now and then, see [reinstall after a wipe](docs/linux.md#reinstall-after-a-wipe).

## Start a room

1. Open RoomMic. The room starts with Master muted. Choose **Open KaraFun** and play a song quietly.
2. Choose **Check outputs** and confirm the browser and RoomMic share your intended device. RoomMic warns at the top of the window if it finds no usable speakers.
3. **Browser** — scan **Mic QR**, accept the certificate after checking it with the host, grant microphone access and keep the tab open. **Android** — install the [phone app](docs/android.md), tap **Find** or enter the displayed receiver IP, enter the room code and tap **Grab the Mic**. KaraFun's own remote QR is for song selection.
4. Start with the amp low. Unmute one phone, check its meter, then unmute Master. Raise gain gradually. **Mute all** or **Esc** silences the vocal mix. Keep the hardware volume control within reach. A limiter cannot prevent acoustic feedback.

   RoomMic evens out each voice and adds up to 12 dB, so set loudness with the mixer and leave **Mic boost** at 100% unless a phone is very quiet. Each mic has its own effect menu with **Chipmunk**, **Monster**, **Robot**, **Alien**, **Megaphone**, **Stadium**, **Clone choir** and **Tipsy**. The slider blends the effect with the plain voice.

   Singers tap **Theme** on their mic page to pick one of seven animated mics.
5. **End room** disconnects the singers and leaves the music playing. Closing the window also ends the room. Close Android capture with **Leave Stage**.

The first person to join in a browser is the boss. Their page gets a **Mixer** tab next to the mic, which works from a laptop too. If the boss is gone for two minutes, the role passes to the browser singer who joined earliest and is still connected. The desktop window always has the mixer. To pick a new boss, end the room and start another. The Android app cannot be the boss.

A phone that reconnects from the same IP address gets its previous mic number back unless someone else has taken it.

## Guides

| Goal | Guide |
| --- | --- |
| Change settings, run without a window, reinstall or fix silent speakers | [Linux](docs/linux.md) |
| Install the APK, monitor locally or receive two mics on Android TV | [Android and TV](docs/android.md) |
| Compare actual microphone-to-speaker delay | [Acoustic measurements](MEASURE.md) |
| Understand the engine, tradeoffs and tests | [Engineering guide](docs/engineering.md) · [Development log](DEVELOPMENT.md) |

## Privacy and limits

Use a trusted private network. Keep UDP 41747–41748 and TCP 41749 off the public internet. The room code is a shared secret. Give it only to singers you trust, and let the boss join first. Muting does not release microphone access. Leave the stage to stop capture. Browser capture requires a secure context and may stop in the background.

The Linux integration test runs the packaged app and verifies concurrent playback and independent microphone mute on a virtual output. Physical latency, sustained Wi-Fi performance and KaraFun coexistence depend on your equipment. RTT measures a network round trip. It cannot tell you the time from your voice to the speakers. Avoid Bluetooth in the monitoring path.

**Open KaraFun** opens KaraFun Web in the default browser. RoomMic does not sign you in or control playback. Third-party services have their own connectivity requirements.

This repository contains development builds. No project-wide redistribution license has been selected.
