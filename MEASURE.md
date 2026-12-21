# Acoustic latency bench

The target interval starts at the phone mic and ends at the playback transducer. Use a single stereo recorder or two inputs on one audio interface with a common clock. Two independently started recordings have an unknown offset.

1. Generate a quiet reference using `python3 tools/acoustic.py generate chirp.wav`. Play it on an independent source near the phone mic. Keep all live output low. Place the left recording mic next to the phone mic at equal distance from the source. Put the right mic close to the destination speaker or headphone driver. Measure that distance in metres. Isolate the output from the source, ideally in separate rooms. Avoid feedback.
2. Record both channels simultaneously as 48 kHz, 16-bit stereo PCM WAV with processing, automatic gain, and monitoring on the recorder disabled. Capture one chirp per file. Keep one trial under 10 s. Keep devices and gains fixed. First record with the app muted. If the right channel also picks up a strong chirp, improve isolation before continuing.
3. Start the path muted, verify the route, then enable it at low volume. Repeat the recording. Run `python3 tools/acoustic.py measure trial.wav --speaker-m 0.05` for a right mic 5 cm away. The tool locates the strongest absolute correlation with the reference in each channel. It prints the recorded peak difference and subtracts right-side air travel using approximately 343 m/s. Source travel cancels only with equal left and phone distances. If distances differ, also subtract (source-to-phone minus source-to-left) / 343 seconds.
4. Inspect the waveforms in Audacity. Echoes, direct bleed, unequal recorder channel processing or clipping invalidate a trial. Correlation peaks estimate broadband alignment, not the earliest impulse onset. Scores are a heuristic. Calibrate channel skew using both recording mics together at equal distance, then subtract any reproducible offset. A single recorder mic hearing both a tap and replay can provide a rough cross-check if both arrivals are distinct. Measure the spacing manually and correct both air paths.
5. Take at least 20 valid trials per condition. Report median, 95th percentile (nearest rank), range, rejected trials and reason. Keep raw data private. Include listener distance separately for perceived delay, about 2.9 ms/m beyond the speaker.

## Shared Linux output

Use the [Docker setup](linux/docker/README.md) and a real analog sink. Start with 128 requested frames, 12 ms adaptive queue, one native sender and 2 ms packets. Confirm that speech and music share the sink. Test master mute and ending a room while music continues. Pause music for timing trials. Use the two-channel procedure above. Record the speaker-to-measurement-mic distance, especially for ceiling speakers.

Repeat with music playing for a listening and stability check. Compare one and two singers for ten minutes each. Check screen lock, a lost Wi-Fi connection and a fresh join. A disconnected sender must not resume live automatically after a sustained outage. Test browser mics separately because their transport and scheduling differ.

| Route and software revision | Capture preset and packet ms | Requested / actual frames | Queue base / effective ms | Distance m | Valid / rejected | Median / p95 ms | Dropouts and notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | |

Change one variable at a time. Record queue gaps, skips, empty counts, clipping and observed audio separately. The automated virtual output test measures simultaneous playback and mute isolation only. Never apply a direct ALSA result to PipeWire.

## Android comparison order

* S25 Ultra local, wired or USB headphones. Start Balanced, compare input presets at matching distance on quiet singing and louder passages. Check waveform flat tops and meter clipping. Compare shared and exclusive requests, then reduce bursts one step at a time. Restore the last stable setting if glitches increase.
* Hold the output chain fixed where possible. Compare another phone receiving with a wired output against its own local monitor. Record network RTT, gap rate, jitter and depth separately. Compare packet sizes, one and two singers, screen on/off, Wi-Fi interruption, reconnect, mute and permission changes. A difference between unlike devices includes their input/output differences.
* Identify the onn model, build and available ports with Settings and tools/device.sh. Check USB host feature and physical power/data connections before testing a DAC or Ethernet. Verify actual interface and route changes. Feature declarations alone do not prove compatibility.
* Start RoomMic on onn shared output, confirm sound through HDMI to S90D, press Home and launch KaraFun **on the onn**. Verify both signals during playback, pause, seek, track change and return to RoomMic. Repeat with reversed launch order. Note ducking, silence, service termination, TV processing and audio sync settings. Test stereo PCM and reduced TV processing where available.
* Compare TV speakers against optical PCM → DAC → Fosi RCA, then onn USB DAC → Fosi RCA with HDMI video. Check whether both apps follow USB and whether HDMI retains video. Do not assume TV-native KaraFun mixes with an external HDMI source. As a separate-path control use a phone receiver wired to Fosi and KaraFun on TV speakers. Disconnect Bluetooth from the amplifiers.
* Investigate any result over 50 ms by changing one stage, repeating the same recording procedure. Below 30 ms may be usable. Below 20 ms is the target and below 10 ms exceptional. Reject settings that glitch or obscure quiet vocals.

## S25 built-in acoustic loopback

For a phone-only screening test, install the debug and test APKs from the same build. Grant the mic through the app and stop any running session. Disconnect external audio. Keep the phone away from your ears and media volume low. This opt-in test emits short chirps, with live monitoring muted and no network. Use the serial of the test phone.

```sh
adb -s SERIAL shell am instrument -w -e class dev.roommic.LocalBench -e localBench yes -e samples 5 -e plan 10:1:1:4 -e probes 25 dev.roommic.test/androidx.test.runner.AndroidJUnitRunner
adb -s SERIAL logcat -d -v raw -s RoomMicBench:I > bench.log
python3 tools/probe_report.py bench.log
adb -s SERIAL uninstall dev.roommic.test
```

Plan entries are comma separated. Each specifies preset (1 mic, 6 voice recognition, 9 unprocessed, 10 voice performance), exclusive request (0 or 1), burst count and queue target in ms. Omit probes for silent stream statistics. Logcat may truncate long runs. Check the trial count.

The debug callback emits a 25 ms tapered sweep from 800 to 6000 Hz instead of passing the live mic through. It samples the monitor mix before master mute for 150 ms on the same output frame clock. Correlation runs outside callbacks. Trial zero is silent. Reject a control with score ≥0.25. Accept a positive interior peak with normalized absolute score ≥0.25 and magnitude at least twice the strongest competitor outside ±2 ms. These are screening thresholds. Inspect rejected counts alongside timing. Only timing, correlation and stream diagnostics go to the logs.

This measures one output path, speaker-to-mic coupling and one capture/queue path in a closed loop. It may include chassis conduction and air travel. A separately recorded external source and output as described above remains the reference for vocal latency. Do not add this loop result to network or TV measurements.

## Two-device wireless screening

Use ADB on a trusted test LAN. Build and install both debug APKs on the phone and TV using the [Android guide](docs/android.md). Keep both devices unlocked. The TV master stays muted. The synthetic mode uses a generated PCM value and no microphone. The muted mode starts phone capture with pre-granted mic permission and sends zeros through the standard packetizer. The test passes a temporary random key through ADB arguments. Use only for test streams.

```sh
export TV_SERIAL='replace-with-adb-tv-serial'
export PHONE_SERIAL='replace-with-adb-phone-serial'
export TV_IP='replace-with-private-tv-address'
tools/wireless.sh synthetic
tools/wireless.sh muted
KARAFUN=1 tools/wireless.sh muted
adb -s "$TV_SERIAL" uninstall dev.roommic.test
adb -s "$PHONE_SERIAL" uninstall dev.roommic.test
```

The script uses 240-frame packets, one requested burst and a 24 ms target. KARAFUN=1 opens the installed TV app six seconds after launching the sender. It does not start a song. Local logs in .tools are overwritten on subsequent runs. Check the report for receiver PCM, a nonzero synthetic peak in the receiver log, sequence gaps, queue starvation, dropped frames and receipts. Test runner success alone only verifies the process completed. The analyzer uses periodic status samples and includes the receiver's brief post-stream tail. Repeated and missed receipts bias its RTT distribution. Queue empty count may include the final drain. No one-way or acoustic delay follows directly from these metrics.

## Output path comparison

On the TV, install the current debug APK and matching test APK, pause playback and run this silent AAudio sweep. It opens 16 streams sequentially, without microphone capture. The debug-only native runner uses the same format-specific burst target of one burst for each configuration.

```sh
adb -s SERIAL shell am instrument -w -e class dev.roommic.OutputTest -e outputs silent dev.roommic.test/androidx.test.runner.AndroidJUnitRunner
adb -s SERIAL logcat -d -v raw -s RoomMicOut:I > output.log
python3 tools/output_report.py output.log
```
