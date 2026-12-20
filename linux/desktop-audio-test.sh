#!/usr/bin/env bash
# Integration check in CI. Use a private PipeWire instance with no hardware session manager.
set -euo pipefail
cd "$(dirname "$0")/.."
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR="$(mktemp -d)"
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
# Matching the child PID checks that this is the bundled engine.
child=$(pgrep -P "$app_pid" -f -- '--desktop-panel' | head -1)
test "$(readlink /proc/$child/exe)" = "$(readlink /proc/$app_pid/exe)"
echo "Packaged Tauri receiver registered its playback node in PipeWire"
