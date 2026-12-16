#!/bin/bash
# Build the dev plugin and copy it to a device over SSH, then restart Decky to load it.
# Usage: scripts/deploy-dev.sh user@host   (or set DECKY_HOST)
set -euo pipefail
cd "$(dirname "$0")/.."
host="${1:-${DECKY_HOST:-}}"
[[ -n "${host}" ]] || { echo "usage: $0 user@host (or set DECKY_HOST)" >&2; exit 2; }
./scripts/package.sh --dev
# Decky hands plugin folders back to root whenever it starts, so the SSH user can't write there directly.
# Copy to a folder of our own first; the sudo that restarts Decky also moves it into place
staging='.cache/decky-compat-loader-dev'
dest='homebrew/plugins/decky-compat-loader-dev'
ssh "${host}" "mkdir -p ~/${staging}"
rsync -a --delete out/decky-compat-loader-dev/ "${host}:${staging}/"
ssh -t "${host}" "sudo rsync -a --delete ~/${staging}/ ~/${dest}/ && sudo systemctl restart plugin_loader"
