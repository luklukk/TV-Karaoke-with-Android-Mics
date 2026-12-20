#!/bin/bash
# Run after installing both debug APKs on each device, on a trusted test LAN.
set -eu
cd "$(dirname "$0")/.."
: "${TV_SERIAL:?set TV_SERIAL}" "${PHONE_SERIAL:?set PHONE_SERIAL}" "${TV_IP:?set TV_IP}"
role=${1:-synthetic}
case "$role" in synthetic|muted) ;; *) exit 2;; esac
mkdir -p .tools
key=$(openssl rand -hex 16)
function measure_roommic {
    adb -s "$1" shell am instrument -w -e class dev.roommic.WirelessBench -e wireless "$2" \
        -e room "$key" -e host "$TV_IP" -e frames 240 -e depth 24 -e bursts 1 -e seconds "$3" \
        dev.roommic.test/androidx.test.runner.AndroidJUnitRunner > ".tools/wifi-$2.result"
    grep -F 'OK (1 test)' ".tools/wifi-$2.result"
    adb -s "$1" logcat -d -v raw -s RoomMicWiFi:I |
        awk '/^begin /{lines=""} {lines=lines $0 ORS} END{printf "%s",lines}' > ".tools/wifi-$2.log"
}
measure_roommic "$TV_SERIAL" receiver 29 &
receiver=$!
sleep 4
measure_roommic "$PHONE_SERIAL" "$role" 23 &
sender=$!
if [ "${KARAFUN:-0}" = 1 ]; then
    sleep 6
    adb -s "$TV_SERIAL" shell am start -W -n com.recisio.kfandroid/.start.StartActivity
fi
wait "$sender"
wait "$receiver"
python3 tools/wireless_report.py .tools/wifi
