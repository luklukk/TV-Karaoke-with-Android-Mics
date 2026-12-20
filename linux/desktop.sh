#!/usr/bin/env bash
# Preserve the original build entry point.
set -euo pipefail
exec "$(dirname "$0")/unified.sh" "$@"
