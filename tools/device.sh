#!/bin/sh
# Explicit serial avoids modifying a different device when several are online.
set -eu
cd "$(dirname "$0")/.."
adb="${ANDROID_HOME:-$HOME/Library/Android/sdk}/platform-tools/adb"
if [ ! -x "$adb" ]; then adb=adb; fi
if [ $# -ne 2 ]; then
    "$adb" devices -l
    echo "usage: $0 SERIAL install|inspect|log"
    exit 1
fi
serial="$1"
device() { "$adb" -s "$serial" "$@"; }
case "$2" in
    install)
        device install -r app/build/outputs/apk/debug/app-debug.apk
        device shell am start -W -n dev.roommic/.MainActivity ;;
    inspect)
        for prop in ro.product.manufacturer ro.product.model ro.product.device ro.build.version.release ro.build.version.sdk ro.product.cpu.abilist; do
            printf '%s ' "$prop"
            device shell getprop "$prop"
        done
        device shell pm list features | grep -Ei 'usb.host|audio|microphone|ethernet|leanback' || true
        device shell cat /proc/net/dev 2>/dev/null | grep -E '^[[:space:]]*(eth|wlan)' || true
        device shell dumpsys media.audio_flinger | grep -Ei 'sample rate|hal frame count|latency|output device' || true ;;
    log)
        pid=$(device shell pidof -s dev.roommic)
        device logcat --pid="$pid" ;;
    *) exit 1 ;;
esac
