#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
version=$(cat linux/VERSION)
key=${ROOMMIC_SIGNING_KEY:-.tools/roommic-release.key}
for file in "build/roommic-lan-$version-amd64.tar.gz" "build/roommic-lan_${version}_amd64.deb"; do
    openssl pkeyutl -sign -inkey "$key" -rawin -in "$file" -out "$file.sig"
    openssl pkeyutl -verify -pubin -inkey linux/service/release.pem -rawin -in "$file" -sigfile "$file.sig"
done
