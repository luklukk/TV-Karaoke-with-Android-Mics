#!/usr/bin/env bash
# Integration check in CI. Use a private PipeWire instance with no hardware session manager.
set -euo pipefail
cd "$(dirname "$0")/.."
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
export XDG_RUNTIME_DIR HOME
XDG_RUNTIME_DIR="$(mktemp -d)"
HOME="$XDG_RUNTIME_DIR/home"
mkdir "$HOME"
trap 'kill ${app_pid:-} ${pipewire_pid:-} 2>/dev/null || true; rm -rf "$XDG_RUNTIME_DIR"' EXIT
pipewire &
pipewire_pid=$!
for i in {1..30}; do
    [[ -S "$XDG_RUNTIME_DIR/pipewire-0" ]] && break
    sleep .2
done
build/roommic-*-linux-amd64 gui &
app_pid=$!
# The process must remain connected after the four-second heartbeat timeout.
sleep 9
pw-cli ls Node | grep 'roommic-receiver'
# The window's own server must be running the engine from the same executable.
server=$(pgrep -P "$app_pid" -f -- 'lan --desktop')
engine=$(pgrep -P "$server" -f -- '--panel')
test "$(readlink /proc/$engine/exe)" = "$(readlink /proc/$app_pid/exe)"
echo "Packaged Tauri receiver registered its playback node in PipeWire"
