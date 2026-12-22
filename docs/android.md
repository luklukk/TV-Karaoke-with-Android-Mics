# Android phone and TV

The same debug APK runs on phones and TV devices with Android 10 or newer. Install it only on the devices that need native audio. A Linux receiver needs no APK.

## Build

Use JDK 21 and Android Studio with SDK 36, build tools 35.0.0, NDK 27.0.12077973 and CMake 3.22.1. Set `ANDROID_HOME` to your SDK or configure `sdk.dir` in local.properties. Run from the project root.

```sh
./gradlew :app:assembleDebug :app:assembleDebugAndroidTest :app:lintDebug
export PATH="$ANDROID_HOME/platform-tools:$PATH"
```

The app is at `app/build/outputs/apk/debug/app-debug.apk`. The test APK is for instrumentation only. CI debug signing keys may change between builds. For upgrades without removing an existing app, rebuild with the same signing key. Uninstalling discards local app data.

## Install

Use USB debugging on a trusted computer. For supported wireless debugging, use the distinct pairing and connection ports from Developer options. Omit the two wireless commands for USB. Substitute the serial from `adb devices -l`.

```sh
adb devices -l
# Optional for wireless debugging
adb pair TV_IP:PAIR_PORT
adb connect TV_IP:DEBUG_PORT
tools/device.sh SERIAL inspect
tools/device.sh SERIAL install
tools/device.sh SERIAL log
```

## Sing from a phone

1. Start a receiver on the same private network. Tap **Find** or type the displayed IPv4 address. For Docker bridge receivers, manual entry works even when LAN broadcasts do not reach the container. Verify it and enter the six-character room code. Dashes and case are optional.
2. Tap **Grab the Mic** and grant the requested permissions. Tap again if prompted. The sender starts muted. Wait for an RTT reading, then tap the mic or **Tap to sing**. Unmute the receiver at low gain.
3. **Mic settings** adjusts your boost. Use **Show diagnostics** for stream stats. A missing reply prevents unmute. After about 2.5 seconds without receipts the service mutes and requires a new tap once replies resume. Check Wi-Fi, code, receiver capacity and IP if replies never arrive.
4. Mute sends silence while capture continues. **Leave Stage** or the notification's **Stop** releases the microphone. Home leaves the service active. Back while live mutes. Check screen-off reliability on each phone.

## Monitor or receive

Open **Modes & audio settings** below the phone join card. TV devices start in receive mode with the settings visible. Connect wired headphones or USB before choosing an output. Stop before changing routes. Reopen setup if a device is missing.

- **Local monitor** routes the built-in microphone to a local output. Begin with Balanced and wired headphones. Check IDs in Engine diagnostics before unmuting. The master starts at 20%.
- **Receive & mix** displays a fresh room code and accepts two Android senders. Use channel controls to balance them. Use the TV D-pad to focus actions and sliders. Test background playback with the backing track app on that same device. HDMI and television processing can add substantial delay.
- Compare capture presets at matched levels. Digital gain cannot undo clipping at the microphone. Exclusive capture is requested when enabled. Try shared audio after a failed open. Stop and restart after calls, permission changes or route failures.

## Tests

On a disposable emulator with private IPv4 and host audio disabled, use the two APKs from the same build.

```sh
adb -s SERIAL install -r app/build/outputs/apk/debug/app-debug.apk
adb -s SERIAL install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb -s SERIAL shell am instrument -w dev.roommic.test/androidx.test.runner.AndroidJUnitRunner
```

SmokeTest grants microphone permission on an emulator. Physical benchmark tests require explicit options. See [measurement instructions](../MEASURE.md). Remove the instrumentation package after testing with `adb -s SERIAL uninstall dev.roommic.test`. Keep logs private and turn debugging off when finished.
