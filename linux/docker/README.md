# RoomMic shared audio for Linux

RoomMic uses the same host PipeWire server as the browser. One non-root receiver uses the native PipeWire socket and two host directories. It needs no /dev/snd, Docker socket, login session directory or display access in shared mode. Use a trusted image because the PipeWire socket permits audio graph access. The private HTTPS launcher stays reachable. **Start room** opens a shared playback stream. **End room** releases it without changing the host default output, browser volume or running players. Losing the last host tab mutes the room on disconnect and releases it after ten seconds.

## Prepare the host once

Use Docker Engine and Compose v2 on Linux. The download targets x86-64. Sign in as the **same non-root user who runs Chromium** on the host. Run these commands in that user's shell, including over SSH. Desktop Linux normally already runs the user audio services. On Ubuntu 24.04, if missing, the packages are `pipewire`, `pipewire-pulse` and `wireplumber`. Check existing audio services before changing a shared server.

```sh
export XDG_RUNTIME_DIR=/run/user/$(id -u)
systemctl --user start pipewire.socket pipewire-pulse.socket wireplumber.service
wpctl status
```

Select the physical stereo output that feeds the amplifier. If needed, use `wpctl set-default ID` with the numeric **sink** ID from the Audio section, then start the players. An existing browser stream may need to be moved in the host sound settings. HDMI can carry the picture while analog output carries both audio streams. Do not set the default to an HDMI sink for an amp connected to the headphone jack.

**Only Dummy Output?** Stop any direct hardware test or existing ALSA room. Check `aplay -l`, `id`, `ls -l /dev/snd` and `journalctl --user -u wireplumber -n 40 --no-pager`. A working direct ALSA test does not demonstrate access by the user audio service. A local graphical login can grant device access that a headless SSH account lacks. For a deliberate headless setup the user manager must run and have sound-device permissions even when logged out. Lingering alone does not grant device access. RoomMic changes no host permissions. Do not continue with a dummy sink if you expect audible output.

## Prepare the two bind mounts

Run once as the same account that owns the PipeWire socket. Use dedicated directories. The paths below are identical on the host and inside the container.

```sh
sudo install -d -m 700 -o "$(id -u)" -g "$(id -g)" /etc/roommic/config /etc/roommic/data
```

| Mount | Contents |
| --- | --- |
| `/etc/roommic/config` | The receiver writes `roommic.json` on first boot. Edit this file on the host. |
| `/etc/roommic/data` | Private mixer token, TLS certificate and key, host link, lock and activity files. Keep backups private. |

For different host paths, export `ROOMMIC_CONFIG_DIR` and `ROOMMIC_DATA_DIR` as absolute paths before launch and prepare those directories with the same ownership. Container paths stay fixed. Both directories must be separate. The root filesystem remains read-only and temporary files use tmpfs.

## Bridge networking

Both Compose variants run on a project bridge. The receiver listens on its internal IPv4 address. Docker publishes these ports only on the selected host LAN IPv4 address.

| Port | Use |
| --- | --- |
| TCP 8443 | HTTPS mixer, guest page and secure microphone WebSocket |
| UDP 41748 | Android microphone audio and receipts |
| UDP 41747 | Direct RoomMic discovery probes |

Open the full private **HTTPS** link printed by the launcher. The default is `https://192.168.1.25:8443/` with your own host IP. Docker publishes TCP 8443 on the chosen host address. The service listens on `0.0.0.0:8443` inside the bridge. The certificate remains self-signed. For a different published port, set `ROOMMIC_HTTPS_PORT` before recreating the container. After an upgrade, run `linux/docker/roommic link` from the checkout or `sh roommic link` from the download. Replace the old bookmark with the entire new URL including the secret after `#`. A bare address does not grant mixer access.

Use a trusted private LAN. Keep the three ports off the internet. Do not forward them on the router. PipeWire uses the local socket mount independently of networking.

The helper selects the address before creating the container. Set `export ROOMMIC_IP=192.168.1.25` with the host's actual LAN address to pin it. Otherwise the helper reads `bind` from the mounted JSON with host Python 3 and falls back to the default interface using the Linux `ip` command. Set `ROOMMIC_IP` explicitly on a host without these tools, with multiple interfaces, or with a VPN. After a DHCP address change, recreate the container with the new address and recheck the link and certificate.

For direct Compose, set `ROOMMIC_IP` in the shell or in a local `.env` beside the Compose file. Docker needs it before the app reads the config. Use the host LAN address shown in the mixer for Android. Broadcast **Find** may not reach the bridge. If it misses, type the displayed IP and six-character code. Browser singers can scan **Mic QR**. Neither path needs the container address.

## Upgrade from the old volume

End the room and **leave the previous receiver container in place** until the first launch with the new helper. Running or stopped containers both work. With an empty data directory and an old receiver using `roommic_identity`, the helper copies the token, certificate and key to the bind mount. It removes the retired, exited initialization container and keeps the original volume as a backup. Verify the printed link and fingerprint. A changed IP or expiring certificate can change the fingerprint.

If you already removed the previous container, the automatic copy cannot find it. To keep an existing identity, restore `token`, `server.pem` and `server.key` from the volume's `.local/state/roommic-lan/` directory or a backup into the empty data directory before starting. Ensure the audio account owns those files. Otherwise a new identity is generated. Direct Compose skips launcher migration.

## Start the receiver

**From a checkout**, run from the repository root as the audio user. The helper builds the selected Compose service from `linux/docker/Dockerfile`. Debian trixie-slim supplies the PipeWire, ALSA, Python and OpenSSL runtimes. Compilers and development headers stay in the build stage.

```sh
linux/docker/roommic up
linux/docker/roommic audio
```

**From the prebuilt amd64 download**, keep all three Compose files, the launcher and image archive together. The portable definitions omit the source build section. The helper loads the tested image locally.

```sh
sh roommic up
sh roommic audio
```

**Direct Compose from source** is also supported after preparing the directories and any migration. Run these commands from the repository root.

```sh
export ROOMMIC_IP=192.168.1.25   # replace with this host’s LAN IPv4
export ROOMMIC_UID="$(id -u)" ROOMMIC_GID="$(id -g)"
export ROOMMIC_SOCKET="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/pipewire-0"
export ROOMMIC_REVISION="$(git rev-parse HEAD)"
docker compose -f linux/docker/compose.yaml up -d --build
docker compose -f linux/docker/compose.yaml exec -T receiver cat /etc/roommic/data/link
```

The project is `roommic` and its only service is `receiver`. For manual Compose in the download, first run `docker load -i roommic-amd64.tar.gz`, export the same IP, user, group and socket variables and run `docker compose up -d --no-build` in the download directory. If the host replaces its PipeWire socket, rerun the helper with `up --no-build` to recreate the mount. Keep socket permissions private.

## Extend RoomMic in a larger Compose project

Use `compose.base.yaml` for a shared PipeWire receiver. It defines the receiver without publishing ports or requiring a shell variable for the LAN address. The standalone `compose.yaml` extends this base and adds its own port mappings. Remove any earlier RoomMic `include` from your parent file. Keep unrelated services.

For a checkout under `roommic/TV-Karaoke-with-Android-Mics` relative to the parent Compose file, use the following service. Replace the example private address throughout. This uses an existing `DATA_PATH` and needs no new dotenv entries. Literal absolute paths are also fine.

```yaml
services:
  roommic:
    extends:
      file: roommic/TV-Karaoke-with-Android-Mics/linux/docker/compose.base.yaml
      service: receiver
    container_name: roommic-receiver
    environment:
      ROOMMIC_IP: "192.168.1.25"
    ports:
      - "192.168.1.25:8443:8443/tcp"
      - "192.168.1.25:41747:41747/udp"
      - "192.168.1.25:41748:41748/udp"
    volumes:
      - "${DATA_PATH}/roommic/config:/etc/roommic/config"
      - "${DATA_PATH}/roommic/data:/etc/roommic/data"
```

The defaults assume the audio user has UID and GID 1000. For other accounts override `user` and the PipeWire socket mount together. Prepare the two host directories with the same ownership. Stop any prior standalone RoomMic instance using the same ports. Use the parent project's commands from its directory.

```sh
docker compose config --quiet
docker compose up -d --build roommic
docker compose exec -T roommic cat /etc/roommic/data/link
```

If you use a different host HTTPS port, change both the TCP mapping and the inline `ROOMMIC_HTTPS_PORT` value. The internal port remains 8443. To enable revision-based update checks, supply the checkout commit as the optional `build.args.REVISION`.

## First boot and settings

When `/etc/roommic/config/roommic.json` is absent, the receiver creates it before opening the HTTPS launcher. A restart preserves existing files, including custom formatting. An invalid file stops startup and reports an error in the logs. Back up and move the file aside to regenerate defaults on the next start.

```json
{
  "bind": "",
  "sink": "",
  "quantum": 128,
  "target": 12,
  "master": 25
}
```

| Setting | Meaning | Environment override |
| --- | --- | --- |
| `bind` | Host LAN IPv4 for the helper. Empty selects the default interface. Direct Compose requires the environment override. | `ROOMMIC_IP` |
| `sink` | Empty follows the PipeWire default or selects `hw:0,0` in direct mode. Choose a PipeWire node name from `roommic audio` for a fixed output. | `ROOMMIC_SINK` |
| `quantum` | Requested frames per callback or ALSA period. Choose 64, 96, 128, 256 or 512. | `ROOMMIC_PERIOD` |
| `target` | Initial microphone queue in ms, 2–80. | `ROOMMIC_TARGET` |
| `master` | Initial microphone mix volume in percent, 1–100. Rooms always start muted. | `ROOMMIC_MASTER` |

Restart the receiver after audio setting edits. Rerun the launcher after changing the host address. Environment overrides take precedence and never get saved into the file. Recreate the container to change environment variables. In-room changes last for the session.

## Test music and microphones

1. Verify the printed certificate fingerprint and bookmark the **private** host link. Use `sh roommic link` to retrieve it. Do not share the link fragment. Keep TCP 8443 and UDP 41747–41748 private to the trusted LAN.
2. Open KaraFun in Chromium **on the Linux host** and play a track at low volume. The mixer link opens on the device where you click it. This package does not launch a desktop, sign you in or control Chromium over SSH. On a headless machine the host needs a graphical session to show lyrics over HDMI.
3. In the mixer tap **Start room**, then **Check outputs** during playback. Look for both **RoomMic** and **Browser** under the same analog sink. The check shows direct active PipeWire links. A browser may appear as Other playback. It cannot identify a particular song or prove audible sound. For split routes move both streams to the same output in the host's sound settings. `wpctl status` shows routing independently.
4. Join using the Mic QR or native phone app. Browser microphones need trusted HTTPS and microphone permission. Keep the host tab open. Start with conservative levels, then unmute the phone and Master. Check for speech over the backing track. Mute Master and verify music continues. End the room and verify music still plays. Use KaraFun's Remote Control QR for song requests.
5. PipeWire negotiates the actual graph quantum. Compare requested and actual frames in diagnostics. The observed delay excludes the capture, network and downstream audio chain. Shared output does not eliminate vocal latency.

Use `sh roommic status` or `sh roommic logs` for diagnostics and `sh roommic down` to stop the launcher. Both host directories persist. In a checkout replace `sh roommic` with `linux/docker/roommic`.

## Optional dedicated direct ALSA mode

Only for microphone-only output. This mode holds the device exclusively while a room is active. Run `ROOMMIC_AUDIO=alsa sh roommic up` or `ROOMMIC_AUDIO=alsa linux/docker/roommic up`. The helper selects `compose.alsa.yaml` and maps playback and control nodes. Defaults are `ROOMMIC_SINK=hw:0,0`, `ROOMMIC_CONTROL=/dev/snd/controlC0` and `ROOMMIC_PCM=/dev/snd/pcmC0D0p`. Change all three together for other devices. Both nodes must share a non-root group. To return to shared mode, unset the ALSA overrides and run the default launcher. RoomMic never falls back to exclusive hardware access automatically.

## Updates, restarts and recovery

**Service → Check for updates** compares the running image revision with GitHub main. This is an optional network request. **Restart service** disconnects singers and returns to the lobby with the same installed image. It does not install updates.

- For an existing checkout, end the room, run `git pull --ff-only` and rerun `linux/docker/roommic up` with your usual overrides. Omit `--no-build` when updating.
- For the portable version, unzip a complete new Docker artifact in its own folder and run `sh roommic up`. Keep the prior bundle for rollback. Run its launcher again to restore that image.
- Back up the two host directories before upgrades. The host link persists across updates. Restarting a room changes the guest code. A changed host IP may require a new link and fingerprint.
- If a native RoomMic service already owns the ports, stop that service before starting Docker. Do not run two launchers on the same address. The native systemd updater does not manage Docker.

## Buffer controls

Start with the default 12 ms queue. In a shared room expand **PipeWire jitter buffer** to compare adaptive and fixed operation. Each singer can acquire up to 8 ms extra after starvation, limited to 80 ms overall. The reserve decreases by 1 ms after three stable seconds. Use diagnostics to compare actual depth and effective target. Queue changes last for this room.

In direct mode use **ALSA buffer & jitter → Mute & apply**. The writer requests a period of 64, 96, 128, 256 or 512 frames and two to four periods. Confirm the negotiated values before manually unmuting. If a change fails the writer attempts to restore the previous configuration. The room stops if recovery fails. Buffer capacity in milliseconds is frames divided by 48 at 48 kHz. Measure actual vocal delay separately.
