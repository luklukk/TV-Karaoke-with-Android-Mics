# RoomMic development handoff

**Next test** — Verify that vocals and KaraFun Web play together through one physical PipeWire output after switching the Linux receiver from Wi-Fi to Ethernet. Check that muting or ending a room leaves the backing track playing.

## What has passed

At [feac717](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/commit/feac717), [Linux CI](https://github.com/luklukk/TV-Karaoke-with-Android-Mics/actions/runs/50943538215) rendered a parent Compose project using `extends`. The standalone deployment passed bridge startup and restart checks. Synthetic PipeWire playback demonstrated that muting vocals preserved a second audio signal.

Physical playback through Chromium and a shared speaker output still needs verification. Earlier direct ALSA tests used exclusive hardware access, which can block other applications. Keep PipeWire as the default for a shared media PC.

## Deploy after a network change

Use the [Docker guide](../../linux/docker/README.md) for prerequisites, migration and the parent Compose example. The steps below assume the parent service is named `roommic`. Use only one deployment method per host.

1. Pull the latest source with `git pull --ff-only` in the RoomMic checkout. Run `ip -4 -brief addr` on the receiver and identify the active Ethernet address. Confirm that phones on Wi-Fi can reach the wired LAN.
2. In the parent project, extend `receiver` from `linux/docker/compose.base.yaml`. Set `ROOMMIC_IP` and the host IP in all three published ports to the Ethernet address. Use TCP 8443 for HTTPS, UDP 41747 for discovery and UDP 41748 for audio. Keep these ports on the trusted LAN.
3. Check that the audio user can write both bind mounts, `/etc/roommic/config` and `/etc/roommic/data` inside the container. A missing `roommic.json` is generated on startup. Check existing files for a stale `bind` value. Back up both directories privately.
4. From the parent Compose directory, validate and recreate just the receiver.

```sh
docker compose config --quiet &&
docker compose up -d --build --force-recreate roommic
docker compose ps roommic
docker compose logs --tail 30 roommic
```

Retrieve the private host URL locally with `docker compose exec -T roommic cat /etc/roommic/data/link`. Verify the certificate fingerprint after an address change. Replace old bookmarks with the full link. Keep its secret fragment out of issues, screenshots and commits.

### If startup fails

- **Docker cannot publish a port** — Check the host interface address and existing port owners. Look for a second receiver or an obsolete service definition.
- **Python reports Errno 99** — Check the running image and any command overrides. The HTTPS listener uses `0.0.0.0:8443` inside the container. The advertised host address belongs to the host network interface. Changing the port alone cannot make that address available inside the bridge.
- **Only Dummy Output appears** — Run `wpctl status` as the desktop audio user. Check the PipeWire socket mount and user permissions. Resolve physical device routing before increasing gain or measuring latency.

## Hardware acceptance test

1. Sign in to the Linux desktop, play KaraFun Web in Chromium at low volume and select the wired speaker output. HDMI can carry the lyrics while the analog jack or USB DAC carries audio.
2. Open the mixer, keep its tab open and start a room. Join with the Android app or the guest microphone QR. If discovery fails, enter the Ethernet IP and fresh room code in the app.
3. With the singer ready, unmute at conservative levels. Use **Check outputs** and `wpctl status` to confirm that both active streams reach the same physical sink. Listen for intelligible speech over music. Meter movement alone cannot establish audible output.
4. Mute Master, then end the room. Verify that music continues through both transitions. Stop phone capture.
5. Follow the [measurement procedure](../../MEASURE.md) for separate Android and browser trials. Record the actual PipeWire quantum, queue depth, packet duration, dropouts, accepted trials, median and p95 acoustic delay. Report speaker distance and any air-travel correction separately. Network round-trip time alone cannot establish microphone-to-speaker latency.
