# Development log

## 2026-12-20 · first engineering build

Apple Silicon Mac, Android Studio with JBR 21, SDK platform 36.1, ADB 37 and Git were present. Added Gradle 8.14.3 wrapper, SDK 36, build tools 35, NDK r27 and CMake 3.22.1 using existing SDK licences. No physical devices reported by ADB. Hardware model, routes, capture quality, network performance and acoustic latency remain unknown.

### Decisions and references

* [AAudio](https://developer.android.com/ndk/guides/audio/aaudio/aaudio.html) exposes negotiated stream properties and callbacks on the chosen API range. [Oboe LiveEffect](https://github.com/google/oboe/tree/main/samples/LiveEffect) illustrates startup skew in duplex operation. We used separate input/output callbacks with a bounded queue to reuse the same mixer on local and network paths. This may cost a burst. Compare Oboe's device workarounds and a nonblocking full-duplex read if the baseline indicates trouble.
* [SonoBus](https://github.com/sonosaurus/sonobus) ships [Android support](https://sonobus.net/) and GPLv3 code with a licensing exception. Its documented lack of stream encryption rules out using the stock transport here. [JackTrip](https://github.com/jacktrip/jacktrip) supports uncompressed network performance. Its [license](https://github.com/jacktrip/jacktrip/blob/main/LICENSE.md) distinguishes MIT core/classic components and GPL GUI components. Android TV port and integration cost remain uncertain. [quiniouben/vban](https://github.com/quiniouben/vban) is GPLv3 with desktop audio backends. Its buffer controls are useful references. No source imported from these projects. A small dedicated encrypted UDP format gave direct control over framing, diagnostics and permissions, at the expense of interoperability.
* [Input presets](https://developer.android.com/media/platform/mediarecorder) need device comparisons. Voice recognition is the initial request, with unprocessed and ordinary mic selectable. [Audio focus](https://developer.android.com/media/optimize/audio-focus) and [TV route capabilities](https://developer.android.com/training/tv/playback/audio-capabilities) require physical tests. The no-focus experiment is for sideload testing. Reassess platform behavior before release.
* [Foreground service types](https://developer.android.com/develop/background-work/services/fgs/service-types), [Wi-Fi power modes](https://developer.android.com/reference/android/net/wifi/WifiManager), [NSD](https://developer.android.com/reference/android/net/nsd/NsdManager) and [Android LAN permissions](https://developer.android.com/privacy-and-security/local-network-permission) informed the lifecycle. Target SDK 36. Add the LAN runtime permission flow before targeting 37. A Wi-Fi low-latency lock may cease to apply with the screen off.
* Removed a blocking receipt wait that could delay the next packet. Added route guards, adjustable bursts, timestamp estimates and discovery. Fixed a one-channel diagnostic loop in the device-free engine after a second-stream assertion failed.

### Checks

Debug APK verified with apksigner v2 for arm64-v8a, armeabi-v7a and x86_64. Lint completed with 0 errors and 16 warnings. Host C++ queue tests covered packet sizes, wraparound, startup, synthetic drift and overflow recovery. Python chirp self-test recovered a known synthetic offset.

Android 13 ARM64 read-only Pixel 6a emulator with host audio disabled. Final instrumentation suite passed twice. Tests started and stopped all three modes muted, requested buffer resizing, checked stream reporting, rejected an incorrect key and verified distinct PCM levels and receipts for two synthetic senders on the emulator's own private address. This does not validate physical audio, two-device Wi-Fi, NSD discovery, prolonged operation, TV navigation or actual speaker mixing. No emulator timing entered as physical performance.

### Physical measurement log

Append a row per condition. See [procedure](MEASURE.md).

| Date / device builds | Route / KaraFun | Preset / actual mode / bursts | Packet / target / singers | RTT / gaps / xruns | Acoustic median / p95 / range / n | Changes and listening notes |
|---|---|---|---|---|---|---|
| Pending | S25 wired local | Balanced | Local | — | Unmeasured | First baseline |
