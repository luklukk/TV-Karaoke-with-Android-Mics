#!/usr/bin/env bash
# Run on a disposable Ubuntu CI host in a separate user bus and audio graph.
set -euo pipefail
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR="$(mktemp -d)"
export PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
export ROOMMIC_SOCKET="$XDG_RUNTIME_DIR/pipewire-0"
export ROOMMIC_IP=192.168.88.1
cleanup() {
    if [ "$?" -ne 0 ]; then
        cat "$XDG_RUNTIME_DIR"/{wp,pw,pulse}.log | tail -30
        docker compose exec -T receiver id || true
        docker compose exec -T receiver ls -ln /run/roommic || true
        docker compose exec -T receiver timeout 4 pw-dump | sed -n "1258,1268p" || true
        docker compose exec -T receiver timeout 4 pw-cli ls Node || true
    fi
    linux/docker/roommic logs || true
    linux/docker/roommic down || true
    kill "${pulse:-}" "${wp:-}" "${pw:-}" 2>/dev/null || true
    sudo ip addr del "$ROOMMIC_IP/32" dev lo
}
sudo ip addr add "$ROOMMIC_IP/32" dev lo
trap cleanup EXIT
pipewire >"$XDG_RUNTIME_DIR/pw.log" 2>&1 & pw=$!
for i in {1..50}; do [ -S "$ROOMMIC_SOCKET" ] && break; sleep .1; done
wireplumber >"$XDG_RUNTIME_DIR/wp.log" 2>&1 & wp=$!
pipewire-pulse >"$XDG_RUNTIME_DIR/pulse.log" 2>&1 & pulse=$!
for i in {1..60}; do pactl info >/dev/null 2>&1 && break; sleep .15; done
pactl load-module module-null-sink sink_name=roommic_test rate=48000 channels=2
sleep 1
pactl set-default-sink roommic_test
linux/docker/roommic up --no-build >/dev/null
test -z "$(docker compose exec -T receiver ls /dev | grep '^snd$' || true)"
linux/docker/roommic audio
linux/docker/roommic link | /usr/bin/python3 tools/pipewire_mix_test.py
