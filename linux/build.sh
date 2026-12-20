#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

missing=()
command -v g++ >/dev/null 2>&1 || missing+=("g++")
command -v pkg-config >/dev/null 2>&1 || missing+=("pkg-config")
if command -v pkg-config >/dev/null 2>&1; then
    pkg-config --exists libpipewire-0.3 || missing+=("libpipewire-0.3-dev")
    pkg-config --exists libcrypto || missing+=("libssl-dev")
else
    missing+=("libpipewire-0.3-dev" "libssl-dev")
fi

if [ "${#missing[@]}" -gt 0 ]; then
    echo "Missing Ubuntu/Debian build dependencies: ${missing[*]}" >&2
    echo "Install with:" >&2
    echo "  sudo apt update && sudo apt install -y g++ pkg-config libpipewire-0.3-dev libssl-dev avahi-utils" >&2
    exit 1
fi

mkdir -p .tools
# shellcheck disable=SC2046
g++ -std=c++20 -O2 -Wall -Wextra -pthread \
    linux/receiver.cpp \
    $(pkg-config --cflags --libs libpipewire-0.3 libcrypto) \
    -o .tools/roommic-linux

echo "Built .tools/roommic-linux"
