#!/usr/bin/env bash
# Build the CLI package separately so it can coexist with the Tauri desktop app.
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.5.0
linux/build.sh
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
app="$root/usr/lib/roommic-lan"
mkdir -p build "$root/DEBIAN" "$root/usr/bin" "$app/ui"
install -m755 .tools/roommic-linux linux/roommic-lan "$app/"
install -m644 linux/{lan,web}.py "$app/"
install -m644 linux/ui/{index.html,mixer.js,mixer.css,roommic.svg} "$app/ui/"
ln -s ../lib/roommic-lan/roommic-lan "$root/usr/bin/roommic-lan"
cat > "$root/DEBIAN/control" <<EOF
Package: roommic-lan
Version: $version
Architecture: amd64
Maintainer: RoomMic Development <roommic@localhost>
Depends: libc6 (>= 2.39), libgcc-s1, libstdc++6, libpipewire-0.3-0t64, libssl3t64, pipewire, python3, openssl, iproute2
Suggests: avahi-utils
Description: RoomMic command-line receiver with a shared HTTPS mixer
 Remote browser controls for the native four-channel PipeWire receiver.
EOF
dpkg-deb --build --root-owner-group "$root" "build/roommic-lan_${version}_amd64.deb"
tar -C "$root/usr/lib" -czf "build/roommic-lan-${version}-amd64.tar.gz" roommic-lan
