#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
linux/build.sh
flags=()
if [[ -f linux/tauri/Cargo.lock ]]; then flags+=(--locked); fi
cargo build --release --manifest-path linux/tauri/Cargo.toml "${flags[@]}"
version=0.4.0
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
app="$root/usr/lib/roommic-tauri"
install -Dm755 linux/tauri/target/release/roommic "$app/roommic"
install -Dm755 .tools/roommic-linux "$app/roommic-linux"
install -Dm644 linux/ui/roommic.svg "$root/usr/share/icons/hicolor/scalable/apps/roommic.svg"
mkdir -p "$root/usr/share/applications" "$root/usr/bin" "$root/DEBIAN" build
ln -s ../lib/roommic-tauri/roommic "$root/usr/bin/roommic"
sed -e 's/roommic-gui/roommic/' -e 's/Terminal=true/Terminal=false/' linux/roommic.desktop > "$root/usr/share/applications/roommic-tauri.desktop"
cat > "$root/DEBIAN/control" <<EOF
Package: roommic-tauri
Version: $version
Architecture: amd64
Maintainer: RoomMic Development <roommic@localhost>
Depends: libc6 (>= 2.39), libgcc-s1, libstdc++6, libpipewire-0.3-0t64, libssl3t64, libwebkit2gtk-4.1-0, libgtk-3-0t64, librsvg2-2, pipewire
Suggests: avahi-utils
Conflicts: roommic
Replaces: roommic
Description: RoomMic standalone wireless microphone mixer
 Four-channel Tauri desktop receiver with native PipeWire audio.
EOF
dpkg-deb --build --root-owner-group "$root" "build/roommic-tauri_${version}_amd64.deb"
tar -C "$root/usr/lib" -czf "build/roommic-tauri-${version}-amd64.tar.gz" roommic-tauri
ldd "$app/roommic"
ldd "$app/roommic-linux"
