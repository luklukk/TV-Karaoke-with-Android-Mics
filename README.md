# RoomMic

Use phones as wireless karaoke microphones on a private Wi-Fi network. A Linux receiver mixes up to four singers. The host controls the mix from a browser. RoomMic runs locally without an account or a cloud relay.

**For a shared media PC**, run RoomMic in Docker and play KaraFun in Chromium on that same PC. PipeWire mixes the vocals and backing track through one output. Send video to the TV over HDMI and choose the analog jack or USB DAC feeding your amplifier for audio. A shared output keeps both sources on one playback route. The microphone still has capture, network and buffering delay.

See the [development handoff](docs/handoff/README.md) for the latest verification status and hardware test checklist.

## Start a room

Use a Linux host with Docker Compose v2, PipeWire and a real playback device. Sign in as the user who will run Chromium. End any active room first. For migration, keep the old Docker container in place until the launcher copies its identity. Stop any conflicting native service.

Prepare the bind mounts once, as the host audio user. One non-root container generates `/etc/roommic/config/roommic.json` on first boot and stores its private identity in `/etc/roommic/data`. See [settings and migration](linux/docker/README.md).

```sh
sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" /etc/roommic/config /etc/roommic/data
```

**From a download** — open a successful [Docker audio receiver build](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/actions/workflows/docker.yml?query=branch%3Amain), download `roommic-amd64` and unzip the whole artifact. Run `sh roommic up` from that folder. GitHub may require sign-in. Artifacts expire after 14 days.

**From source** — run these commands in a checkout as the normal audio user.

```sh
git pull --ff-only
wpctl status
linux/docker/roommic up
linux/docker/roommic audio
```

If the only sink is **Dummy Output**, follow the [host audio checklist](linux/docker/README.md) first. Docker uses [bridge networking](linux/docker/README.md#bridge-networking). The launcher publishes TCP 8443 and UDP 41747–41748 on the host LAN address. Set `ROOMMIC_IP` explicitly on multi-interface hosts or when using Compose directly.

1. Compare the certificate fingerprint with the terminal and open the full **private host link**. Keep it to yourself. Choose **Start room**. Master starts muted.
2. Play a song quietly in Chromium on the receiver. Choose **Check outputs** and confirm the browser and RoomMic share your intended device. The KaraFun link opens on the device where you click it.
3. **Android** — install the [phone app](docs/android.md), enter the displayed receiver IP and room code (broadcast **Find** may miss Docker receivers) and tap **Grab the Mic**. Wait for a receiver reply. **Browser** — scan **Mic QR**, verify the host, grant microphone access and keep the tab open. The QR opens a web microphone. Use KaraFun's own remote QR for song selection.
4. Start with the amp low. Unmute one phone, check its meter, then unmute Master. Raise gain gradually. **Mute all** or **Esc** in the mixer silences the vocal mix. Keep the hardware volume control within reach. A limiter cannot prevent acoustic feedback.
5. **End room** stops playback, disconnects guests and releases the audio stream. Close Android capture with **Leave Stage**. Closing the last host tab mutes the Docker mix on disconnect and ends the room after a ten-second grace period. The launcher stays available. Use `linux/docker/roommic down` or `sh roommic down` to stop it.

Already running a homelab Compose project? [Extend the receiver with inline settings](linux/docker/README.md#extend-roommic-in-a-larger-compose-project) to keep your ports and storage in your own Compose file.

## Choose a setup

| Goal | Guide |
| --- | --- |
| Run on demand, update the container or troubleshoot silent speakers | [Docker and shared PipeWire](linux/docker/README.md) |
| Use a standalone Linux window, terminal or systemd service | [Native Linux](docs/linux.md) |
| Install the APK, monitor locally or receive two mics on Android TV | [Android and TV](docs/android.md) |
| Compare actual microphone-to-speaker delay | [Acoustic measurements](MEASURE.md) |
| Understand the engine, tradeoffs and tests | [Engineering guide](docs/engineering.md) · [Development log](DEVELOPMENT.md) |

## Privacy and limits

Use a trusted private network. Keep UDP 41747–41748 and TCP 8443 (Docker) or 41749 (native Linux default) off the public internet. Anyone with the private link can control the mixer. The room code is a shared secret. Give it only to singers you trust. Muting does not release microphone access. Leave the stage to stop capture. Browser capture requires a secure context and may stop in the background.

The Linux integration test verifies concurrent playback and independent microphone mute on a virtual output. Physical latency, sustained Wi-Fi performance and KaraFun coexistence depend on your equipment. RTT measures a network round trip. It cannot tell you the time from your voice to the speakers. Avoid Bluetooth in the monitoring path.

RoomMic does not log you into a desktop, launch a remote browser or manage KaraFun. Third-party services have their own connectivity requirements. The optional direct ALSA backend is for dedicated audio hardware and can block other players.

This repository contains development builds. [Signed releases](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases) can lag behind main. No project-wide redistribution license has been selected.
