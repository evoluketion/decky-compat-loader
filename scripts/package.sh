#!/bin/bash
# Build and zip the plugin in the layout Decky's "Install plugin from ZIP" expects.
# The folder inside stays unversioned: Decky keys plugin settings by folder name.
# --dev builds "Decky Compat Loader (Dev)" into its own folder, so it installs beside the release.
set -euo pipefail
cd "$(dirname "$0")/.."
folder="decky-compat-loader"
manifest="plugin.json"
if [[ "${1:-}" == "--dev" ]]; then
    folder="decky-compat-loader-dev"
    manifest="out/dev-manifest/plugin.json"
    export DECKY_DEV=1
fi
version="$(node -p 'require("./package.json").version')"
zipname="${folder}-v${version}.zip"
rm -rf out
npm run build
mkdir -p "out/${folder}"
cp -a LICENSE package.json main.py py_modules dist "out/${folder}/"
cp "${manifest}" "out/${folder}/plugin.json"
# Plugin stores match an installed copy to its release by repository; the dev copy must not claim it
if [[ -n "${DECKY_DEV:-}" ]]; then (cd "out/${folder}" && npm pkg delete repository); fi
rm -f "out/${folder}"/dist/*.map
find out -name __pycache__ -type d -prune -exec rm -rf {} +
(cd out && zip -qr "${zipname}" "${folder}")
echo "out/${zipname}"
