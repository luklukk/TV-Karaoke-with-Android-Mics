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
tar -C build -xzf build/roommic-tauri-*-amd64.tar.gz
build/roommic-tauri/roommic &
app_pid=$!
# The process must remain connected after the four-second heartbeat timeout.
sleep 9
pw-cli ls Node | grep 'roommic-receiver'
# Matching the child PID checks that this is the bundled engine.
pgrep -P "$app_pid" -x roommic-linux
echo "Packaged Tauri receiver registered its playback node in PipeWire"
