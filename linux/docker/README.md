# RoomMic shared audio for Linux

RoomMic uses the same host PipeWire server as the browser. The default container gets the native PipeWire socket only, without /dev/snd, the Docker socket, the login session directory or display access. Use a trusted image because the PipeWire socket permits audio graph access. The private HTTPS launcher stays reachable. **Start room** opens a shared playback stream. **End room** releases it without changing the host default output, browser volume or running players. Losing the last host tab mutes the room on disconnect and releases it after ten seconds.

## Prepare the host once

Use Docker Engine and Compose v2 on Linux. The download targets x86-64. Sign in as the **same non-root user who runs Chromium** on the host. Run these commands in that user's shell, including over SSH. Desktop Linux normally already runs the user audio services. On Ubuntu 24.04, if missing, the packages are `pipewire`, `pipewire-pulse` and `wireplumber`. Check existing audio services before changing a shared server.

```sh
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user start pipewire.socket pipewire-pulse.socket wireplumber.service
wpctl status
```

Select the physical stereo output that feeds the amplifier. If needed, use `wpctl set-default ID` with the numeric **sink** ID from the Audio section, then start the players. An existing browser stream may need to be moved in the host sound settings. HDMI can carry the picture while analog output carries both audio streams. Do not set the default to an HDMI sink for an amp connected to the headphone jack.

**Only Dummy Output?** Stop any direct hardware test or existing ALSA room. Check `aplay -l`, `id`, `ls -l /dev/snd` and `journalctl --user -u wireplumber -n 40 --no-pager`. A working direct ALSA test does not demonstrate access by the user audio service. A local graphical login can grant device access that a headless SSH account lacks. For a deliberate headless setup the user manager must run and have sound-device permissions even when logged out. Lingering alone does not grant device access. RoomMic changes no host permissions. Do not continue with a dummy sink if you expect audible output.

## Start the receiver

From an unpacked download, keep both Compose files, the image archive and launcher together. No source checkout or build is required.

```sh
sh roommic up
sh roommic audio
```

From a source checkout run `linux/docker/roommic up` and `linux/docker/roommic audio`. The helper builds or loads the same dual-backend image. An existing Docker installation retains its identity volume. Recreating the service ends the current session. Set any overrides before running the helper, for example:

```sh
export ROOMMIC_IP=192.168.1.25   # optional private host address
export ROOMMIC_PERIOD=128       # requested PipeWire quantum at 48 kHz
export ROOMMIC_TARGET=10        # initial adaptive mic queue in ms
```

Use your actual address or leave it unset. Leave `ROOMMIC_SINK` unset to follow the host default. To request a particular PipeWire device, use its node name from `roommic audio`, never an ALSA hardware string. `ROOMMIC_SOCKET` can override the path to the user's native pipewire-0 socket. The helper runs the receiver as your non-root UID and GID. An isolated one-shot Compose job assigns the existing identity volume to that user. This job has no network, host socket or device access. A local policy that denies access may require additional host configuration. Do not make the socket world-writable. If the host replaces its socket or the launcher is missing after reboot, wait for the user audio server and rerun `up --no-build` with the same overrides. The helper recreates the mount.

For manual Compose use, load `roommic-amd64.tar.gz` using `docker load -i`, set `ROOMMIC_SOCKET` to the absolute path of your socket and set `ROOMMIC_UID` and `ROOMMIC_GID` to the non-root user and group IDs from `id -u` and `id -g`. The defaults are both 1000. Run `docker compose up -d` from the download. The project name is `roommic`. No image registry is needed.

## Test music and microphones

1. Verify the printed certificate fingerprint and bookmark the **private** host link. Use `sh roommic link` to retrieve it. Do not share the link fragment. Keep TCP 41749 and UDP 41747–41748 private to the trusted LAN.
2. Open KaraFun in Chromium **on the Linux host** and play a track at low volume. The mixer link opens on the device where you click it. This package does not launch a desktop, sign you in or control Chromium over SSH. On a headless machine the host needs a graphical session to show lyrics over HDMI.
3. In the mixer tap **Start room**, then **Check outputs** during playback. Look for both **RoomMic** and **Browser** under the same analog sink. The check shows direct active PipeWire links. A browser may appear as Other playback. It cannot identify a particular song or prove audible sound. For split routes move both streams to the same output in the host's sound settings. `wpctl status` shows routing independently.
4. Join using the Mic QR or native phone app. Browser microphones need trusted HTTPS and microphone permission. Keep the host tab open. Start with conservative levels, then unmute the phone and Master. Check for speech over the backing track. Mute Master and verify music continues. End the room and verify music still plays. Use KaraFun's Remote Control QR for song requests.
5. PipeWire negotiates the actual graph quantum. Compare requested and actual frames in diagnostics. The observed delay excludes the capture, network and downstream audio chain. Shared output does not eliminate vocal latency.

Use `sh roommic status` or `sh roommic logs` for diagnostics and `sh roommic down` to stop the launcher. The identity volume persists. In a checkout replace `sh roommic` with `linux/docker/roommic`.

## Optional dedicated direct ALSA mode

Only for microphone-only output. This mode holds the device exclusively while a room is active. Run `ROOMMIC_AUDIO=alsa sh roommic up` or `ROOMMIC_AUDIO=alsa linux/docker/roommic up`. The helper selects `compose.alsa.yaml` and maps playback and control nodes. Defaults are `ROOMMIC_SINK=hw:0,0`, `ROOMMIC_CONTROL=/dev/snd/controlC0` and `ROOMMIC_PCM=/dev/snd/pcmC0D0p`. Change all three together for other devices. Both nodes must share a non-root group. To return to shared mode, unset the ALSA overrides and run the default launcher. RoomMic never falls back to exclusive hardware access automatically.

## Updates, restarts and recovery

**Service → Check for updates** compares the running image revision with GitHub main. This is an optional network request. **Restart service** disconnects singers and returns to the lobby with the same installed image. It does not install updates.

- For an existing checkout, end the room, run `git pull --ff-only` and rerun `linux/docker/roommic up` with your usual overrides. Omit `--no-build` when updating.
- For the portable version, unzip a complete new Docker artifact in its own folder and run `sh roommic up`. Keep the prior bundle for rollback. Run its launcher again to restore that image.
- The Compose project uses the named `roommic_identity` volume. Keep it private. The host link persists across updates. Restarting a room changes the guest code. A changed host IP may require a new link and fingerprint.
- If a native RoomMic service already owns the ports, stop that service before starting Docker. Do not run two launchers on the same address. The native systemd updater does not manage Docker.

## Buffer controls

Start with the default 12 ms queue. In a shared room expand **PipeWire jitter buffer** to compare adaptive and fixed operation. Each singer can acquire up to 8 ms extra after starvation, limited to 80 ms overall. The reserve decreases by 1 ms after three stable seconds. Use diagnostics to compare actual depth and effective target. Queue changes last for this room.

In direct mode use **ALSA buffer & jitter → Mute & apply**. The writer requests a period of 64, 96, 128, 256 or 512 frames and two to four periods. Confirm the negotiated values before manually unmuting. If a change fails the writer attempts to restore the previous configuration. The room stops if recovery fails. Buffer capacity in milliseconds is frames divided by 48 at 48 kHz. Measure actual vocal delay separately.
