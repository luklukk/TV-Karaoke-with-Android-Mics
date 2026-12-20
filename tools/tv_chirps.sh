#!/bin/bash
# Quiet test tones only. Run with the phone beside the TV speaker.
set -eu
phone="${PHONE_SERIAL:?}"
export ANDROID_SERIAL="${TV_SERIAL:?}"
host="${TV_IP:?}"
mkdir -p .tools
: "${DEPTH:=16}" "${FRAMES:=240}" "${DURATION:=18}"
[[ "$DURATION" =~ ^[0-9]+$ && "$DURATION" -ge 5 && "$DURATION" -le 30 ]] || exit 1
priv=$(openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 2>/dev/null)
pub=$(echo "$priv"|openssl pkey -pubout -outform DER | openssl base64 -A)
runner=dev.roommic.test/androidx.test.runner.AndroidJUnitRunner
adb shell am instrument -w -e class dev.roommic.WirelessBench -e wireless receiver -e audible once -e pub "$pub" -e host "$host" -e frames "$FRAMES" -e depth "$DEPTH" -e bursts 1 -e seconds "$((DURATION+9))" "$runner" > .tools/chirp-rx.result &
rx=$!
for i in {1..14}; do
 sleep 0.5
 sealed=$(adb shell run-as dev.roommic cat files/sealed.bench 2>/dev/null || true)
 if [[ ${#sealed} -eq 344 ]]; then break;fi
done
if [[ ${#sealed} -ne 344 ]]; then head -10 .tools/chirp-rx.result; exit 1;fi
key=$(echo "$sealed"|openssl base64 -d -A|openssl pkeyutl -decrypt -inkey <(echo "$priv") -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 -pkeyopt rsa_mgf1_md:sha256)
[[ ${#key} -eq 32 ]]
echo "Starting sender"
adb -s "$phone" shell am instrument -w -e class dev.roommic.WirelessBench -e wireless muted -e chirps yes -e room "$key" -e host "$host" -e frames "$FRAMES" -e depth "$DEPTH" -e bursts 1 -e seconds "$DURATION" "$runner" > .tools/chirp-tx.result &
tx=$!

wait "$tx"
wait "$rx"
grep 'OK (1 test)' .tools/chirp-{tx,rx}.result
for side in muted receiver; do
    serial="$ANDROID_SERIAL"
    if [ "$side" = muted ]; then serial="$phone"; fi
    adb -s "$serial" logcat -d -v raw -s RoomMicWiFi:I |
        awk '/^begin /{lines=""} {lines=lines $0 ORS} END{printf "%s",lines}' > ".tools/chirp-$side.log"
done
grep '^chirp ' .tools/chirp-muted.log
python3 tools/wireless_report.py .tools/chirp
