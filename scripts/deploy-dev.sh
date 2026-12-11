#!/bin/bash
# Build the dev plugin and copy it to a device over SSH, then restart Decky to load it.
# Usage: scripts/deploy-dev.sh user@host   (or set DECKY_HOST)
set -euo pipefail
cd "$(dirname "$0")/.."
host="${1:-${DECKY_HOST:-}}"
[[ -n "${host}" ]] || { echo "usage: $0 user@host (or set DECKY_HOST)" >&2; exit 2; }
./scripts/package.sh --dev
# ~/homebrew/plugins is root-owned; the dev folder is handed to the SSH user once so later copies need no sudo
dest='homebrew/plugins/decky-compat-loader-dev'
if ! ssh "${host}" "test -w ~/${dest}"; then
    echo "One-time setup, then run this again:" >&2
    echo "  ssh -t ${host} 'sudo mkdir -p ~/${dest} && sudo chown \$(id -u):\$(id -g) ~/${dest}'" >&2
    exit 1
fi
rsync -a --delete out/decky-compat-loader-dev/ "${host}:${dest}/"
ssh -t "${host}" "sudo systemctl restart plugin_loader"
