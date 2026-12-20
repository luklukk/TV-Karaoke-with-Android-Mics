#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .tools
ssl="${OPENSSL_PREFIX:-/opt/homebrew/opt/openssl@3}"
clang++ -std=c++20 -O2 -Wall -I"$ssl/include" mac/receiver.cpp -L"$ssl/lib" -lcrypto -framework AudioToolbox -framework CoreAudio -o .tools/roommic-mac
