#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(python3 -c 'import json;print(json.load(open("linux/tauri/tauri.conf.json"))["version"])')
key=${ROOMMIC_SIGNING_KEY:-.tools/roommic-release.key}
for file in "build/roommic-$version-linux-amd64" "build/roommic_${version}_amd64.deb"; do
    openssl pkeyutl -sign -inkey "$key" -rawin -in "$file" -out "$file.sig"
    openssl pkeyutl -verify -pubin -inkey linux/service/release.pem -rawin -in "$file" -sigfile "$file.sig"
done
