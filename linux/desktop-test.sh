#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/test
cp build/roommic-*-linux-amd64 build/test/roommic
g++ -std=c++20 -O2 tools/panel_fixture.cpp -lcrypto -o build/test/fixture
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
mkdir -m 700 "$XDG_RUNTIME_DIR/roommic-lan"
printf '#!/bin/sh\ntee build/test/commands | build/test/fixture\n' > build/test/run-fixture
chmod +x build/test/run-fixture
socat UNIX-LISTEN:"$XDG_RUNTIME_DIR/roommic-lan/panel.sock" EXEC:build/test/run-fixture &
fixture=$!
sleep .3
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
build/test/roommic &
pid=$!
trap 'kill "$pid" "$fixture" 2>/dev/null || true; rm -rf "$XDG_RUNTIME_DIR"' EXIT
sleep 8
import -window root build/mixer.png
cat build/test/commands
grep -q heartbeat build/test/commands
# Fixed virtual screen and 1160 x 800 window. The sidecar is a silent fixture.
set -x
xdotool search --onlyvisible --name RoomMic windowfocus
click_at() {
    xdotool mousemove --sync "$1" "$2"
    sleep 0.35
    xdotool mousedown 1
    sleep 0.12
    xdotool mouseup 1
    sleep 0.6
}
# The check finds no speakers here, so its warning sits above the mixer.
click_at 1020 733
import -window root build/unmute.png
xdotool key Escape
sleep .5
click_at 1070 458
import -window root build/gain.png
click_at 875 37
cat build/test/commands
grep -qx u build/test/commands
grep -qx m build/test/commands
grep -Eq '^v (7[0-9]|8[0-9]|9[0-9])$' build/test/commands
grep -qx q build/test/commands
