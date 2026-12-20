#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release --manifest-path linux/tauri/Cargo.toml
version=$(python3 -c 'import json;print(json.load(open("linux/tauri/tauri.conf.json"))["version"])')
mkdir -p build
binary="build/roommic-$version-linux-amd64"
python3 linux/bundle.py linux/tauri/target/release/roommic "$binary"
test "$("$binary" --version)" = "RoomMic $version"
"$binary" terminal --help
"$binary" lan --help
"$binary" service --help
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
install -Dm755 "$binary" "$root/usr/bin/roommic"
for alias in roommic-lan roommic-service; do
    ln -s roommic "$root/usr/bin/$alias"
done
install -Dm644 -t "$root/usr/lib/systemd/user" linux/service/*.service linux/service/*.timer
install -Dm644 linux/ui/roommic.svg "$root/usr/share/icons/hicolor/scalable/apps/roommic.svg"
mkdir -p "$root/usr/share/applications" "$root/DEBIAN"
sed -e 's/roommic-gui/roommic gui/' -e 's/Terminal=true/Terminal=false/' linux/roommic.desktop > "$root/usr/share/applications/roommic.desktop"
# Keep the installed LAN package identity, service paths, account and credentials.
cat > "$root/DEBIAN/control" <<EOF
Package: roommic-lan
Version: $version
Architecture: amd64
Section: sound
Maintainer: RoomMic Development <roommic@localhost>
Depends: libc6 (>= 2.39), libgcc-s1, libstdc++6, libpipewire-0.3-0t64, libssl3t64, pipewire, python3 (>= 3.12), openssl, iproute2, ca-certificates, systemd, wireplumber, libwebkit2gtk-4.1-0, libgtk-3-0t64, librsvg2-2
Conflicts: roommic-tauri, roommic
Replaces: roommic-tauri, roommic
Suggests: avahi-utils
Description: RoomMic desktop and LAN microphone mixer
 Tauri desktop, HTTPS control, terminal audio receiver and systemd service.
EOF
dpkg-deb --build --root-owner-group "$root" "build/roommic_${version}_amd64.deb"
