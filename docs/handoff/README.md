# RoomMic development handoff

**Next test** — On the media PC, verify that vocals and KaraFun Web play together through one physical output from the RoomMic desktop app. Check that muting or ending a room leaves the backing track playing.

## Where things stand

RoomMic runs as a Tauri desktop app. The Docker receiver was removed because restoring it after a wipe took more host setup than installing a package. The last Docker version is commit `601bb18`.

CI builds the package, installs it, and drives the window on a virtual display. It also mixes an encrypted test mic with another player through one virtual output, then checks that muting vocals preserves the other signal. Physical playback alongside Chromium and KaraFun still needs verification.

Source is 0.8.0. The latest signed release is 0.7.1, which predates the browser mic. Hold the next signed release until the hardware test below passes.

## Install on the media PC

1. Remove the old container and free UDP 41747 and 41748. See [moving from Docker](../linux.md#move-from-the-docker-receiver) to keep the previous settings and certificate.
2. Check the release with `. /etc/os-release && echo "$VERSION"`. The package targets Ubuntu 24.04 and newer.
3. [Install the package](../../README.md#install) from any administrator account.
4. Open RoomMic from the desktop account that is signed in at the screen. That account owns the sound card. An SSH account sees only Dummy Output.
5. Leave `bind` empty. RoomMic follows the default route, so it moves from Wi-Fi to Ethernet after a restart of the app. Confirm that phones on Wi-Fi can reach the displayed address.

### If startup fails

- **Another RoomMic receiver is already running** — Look for the old container with `docker ps`, or a `roommic-lan` service in another account.
- **Cannot assign requested address** — `settings.json` has an old `bind` value. Clear it.
- **Only Dummy Output appears** — RoomMic is running from the wrong account. See [silent speakers](../linux.md#silent-speakers). Resolve routing before increasing gain or measuring latency.

## Hardware acceptance test

1. Play KaraFun Web in Chromium at low volume and select the wired speaker output. HDMI can carry the lyrics while the analog jack or USB DAC carries audio.
2. Join the room with the Android app or the guest microphone QR. If discovery fails, enter the displayed IP and room code in the app.
3. With the singer ready, unmute at conservative levels. Use **Check outputs** to confirm that both active streams reach the same physical output. Listen for intelligible speech over music. Meter movement alone cannot establish audible output.
4. Mute Master, then end the room. Verify that music continues through both transitions. Stop phone capture.
5. Follow the [measurement procedure](../../MEASURE.md) for separate Android and browser trials. Record the actual PipeWire quantum, queue depth, packet duration, dropouts, accepted trials, median and p95 acoustic delay. Report speaker distance and any air-travel correction separately. Network round-trip time alone cannot establish microphone-to-speaker latency.
