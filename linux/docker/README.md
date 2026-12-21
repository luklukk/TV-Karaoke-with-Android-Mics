# RoomMic on a shared Linux host

This package runs on 64-bit x86 Linux with Docker Engine and the Compose v2 plugin. No desktop login, automatic login, Chromium installation or Docker socket inside the container is needed. The private HTTPS launcher stays reachable. Audio playback and UDP discovery start only when a host starts a room.

## First launch

Unzip the complete download into one directory. Keep the image archive, `compose.yaml` and `roommic` script together. Run as a user with Docker access.

```sh
docker compose version
sh roommic up
```

The helper checks the device nodes, supplies the numeric group ID, loads the included image locally and prints a private HTTPS link with its certificate fingerprint. If the image was already loaded, use `sh roommic up --no-build`. The default ALSA playback device is card 0, device 0. Verify the analog output with `aplay -l` on the host if available. To select a different device, set all corresponding values before launching. For example, for card 1 and device 0 on a multi-interface host:

```sh
export ROOMMIC_IP=192.168.1.25
export ROOMMIC_CONTROL=/dev/snd/controlC1
export ROOMMIC_PCM=/dev/snd/pcmC1D0p
export ROOMMIC_SINK=hw:1,0
sh roommic up
```

Use your own private IP or leave it unset for automatic selection. Set `ROOMMIC_PERIOD` and `ROOMMIC_TARGET` before launch to customize the default period in frames and base queue in milliseconds. Defaults are 128 and 12. The configured values survive container restarts. Supply the same overrides when recreating the container.

For manual Compose administration, load the image with `docker load -i roommic-alsa-amd64.tar.gz`, export `AUDIO_GID` equal to the numeric group of the playback and control nodes, then run `docker compose up -d`. The Compose project is named `roommic`. Stop any other RoomMic installation using the same ports before updating.

## Host a session

1. Verify the certificate fingerprint, then bookmark the private link on a host phone or laptop. Keep the full link and its fragment private. Use `sh roommic link` to retrieve it. Keep TCP 41749 and UDP 41747–41748 on your trusted LAN only. Do not forward them to the internet.
2. Tap **Start room**. Keep the host tab open. The master starts muted. Show guests **Mic QR** to join from a browser or use native Android discovery. Browser microphones require HTTPS and mic permission. A self-signed certificate may trigger warnings or prevent use on some phones.
3. For lyrics and backing music, open KaraFun on a supported TV or streaming device. Enable its Remote Control feature and use its own session QR for song requests. The KaraFun link in RoomMic opens on the device where it is clicked. It cannot launch an HDMI browser on an unattended PC. Backing music uses the TV audio path unless you wire it separately. RoomMic audio works locally. KaraFun has its own connectivity and subscription requirements.
4. Start at low volume, check the output, then unmute. **Mute all** stops audible mic output but keeps the device. **End room** disconnects all singers and closes the playback device. The last host disconnect triggers mute and a 10-second reconnect grace period. A sleeping phone browser may disconnect. Use End room for predictable shutdown.
5. Verify other applications can play sound again. Direct ALSA remains exclusive during an active room. If the output is busy, close the other player and retry. If the launcher stays idle, check `sh roommic logs` for device errors.

Use `sh roommic status` to inspect the container and `sh roommic down` to stop the launcher too. This keeps the identity volume. Do not remove the volume if you want to keep your private link.
