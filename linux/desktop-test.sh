#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/test
cp linux/tauri/target/release/roommic build/test/
g++ -std=c++20 -O2 tools/panel_fixture.cpp -lcrypto -o build/test/fixture
cat > build/test/roommic-linux <<'EOF'
#!/bin/bash
cd "$(dirname "$0")"
tee commands | ./fixture
EOF
chmod +x build/test/roommic-linux
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
build/test/roommic &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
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
click_at 1020 654
import -window root build/unmute.png
xdotool key Escape
sleep .5
click_at 1070 385
import -window root build/gain.png
click_at 875 37
cat build/test/commands
grep -qx u build/test/commands
grep -qx m build/test/commands
grep -Eq '^v (7[0-9]|8[0-9]|9[0-9])$' build/test/commands
grep -qx q build/test/commands
