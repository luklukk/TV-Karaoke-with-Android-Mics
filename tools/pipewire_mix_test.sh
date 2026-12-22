#!/usr/bin/env bash
# Mix a synthetic mic and a second player through one virtual output, using the
# packaged desktop app. Everything runs in a private home and audio graph. Run under
# dbus-run-session and a display. The host needs one private IPv4 address.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
export HOME="$work/home" XDG_RUNTIME_DIR="$work/run"
export PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
mkdir -m 700 "$HOME" "$XDG_RUNTIME_DIR"
cleanup() {
    if [ "$?" -ne 0 ]; then tail -n 20 "$work"/*.log; fi
    kill "${app:-}" "${pulse:-}" "${wp:-}" "${pw:-}" 2>/dev/null || true
    wait 2>/dev/null || true
    rm -rf "$work"
}
trap cleanup EXIT
pipewire >"$work/pw.log" 2>&1 & pw=$!
for i in {1..50}; do [ -S "$XDG_RUNTIME_DIR/pipewire-0" ] && break; sleep .1; done
wireplumber >"$work/wp.log" 2>&1 & wp=$!
pipewire-pulse >"$work/pulse.log" 2>&1 & pulse=$!
for i in {1..60}; do pactl info >/dev/null 2>&1 && break; sleep .15; done
pactl load-module module-null-sink sink_name=roommic_test rate=48000 channels=2
sleep 1
pactl set-default-sink roommic_test
mkdir -p "$HOME/.config/roommic-lan"
echo '{"target": 10, "master": 21}' > "$HOME/.config/roommic-lan/settings.json"
binary=$(echo build/roommic-*-linux-amd64)
"$binary" gui >"$work/app.log" 2>&1 & app=$!
link="$HOME/.local/state/roommic-lan/link"
for i in {1..100}; do grep -qs "#" "$link" && break; sleep .15; done
"$binary" outputs
/usr/bin/python3 tools/pipewire_mix_test.py < "$link"
# The app keeps its server between rooms and stops it with the window.
kill -0 "$app"
server=$(pgrep -P "$app" -f -- 'lan --desktop')
kill "$app"
for i in {1..50}; do kill -0 "$server" 2>/dev/null || break; sleep .1; done
if kill -0 "$server" 2>/dev/null; then echo "Server outlived the window" >&2; exit 1; fi
app=
echo "The LAN server stopped with the desktop app"
