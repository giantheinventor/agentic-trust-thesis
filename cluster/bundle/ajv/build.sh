#!/usr/bin/env bash
# Makes ../plugin/ajv.js: Ajv 8.20.0, the JSON Schema checker, with its dependencies in one file, so the protocol plugin
# checks returns offline (ticket 18). Run it on the laptop, with Node; it needs the npm registry once. npm installs
# exactly what package-lock.json pins (each package by its SHA-512), runs no install script, and works in a temp folder.
# The result is committed, so building the bundle on the cluster needs neither npm nor the network.
# Usage: bash bundle/ajv/build.sh [OUT]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-${HERE}/../plugin/ajv.js}"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT
cp "${HERE}/package.json" "${HERE}/package-lock.json" "${HERE}/entry.js" "${TMP}/"
cd "${TMP}"
npm ci --ignore-scripts --no-audit --no-fund
licenses() {  # the licence texts the packages' terms ask to keep
    for p in ajv fast-deep-equal fast-uri json-schema-traverse require-from-string; do
        # require-from-string names its licence file "license"
        f=$(find "node_modules/${p}" -maxdepth 1 -iname 'license*' | head -n 1)
        version=$(node -p "require('./node_modules/${p}/package.json').version")
        printf '\n%s %s:\n' "${p}" "${version}"
        sed 's/\*\//* \//g' "${f}"
    done
}
{
    echo "/* Ajv and its dependencies in one file, made by bundle/ajv/build.sh with esbuild: don't edit. Their licences:"
    licenses
    echo "*/"
} > banner.txt
node_modules/.bin/esbuild entry.js --bundle --format=esm --platform=neutral --main-fields=main --legal-comments=none \
    --outfile=bundled.js --log-level=warning
cat banner.txt bundled.js > "${OUT}"
echo "wrote ${OUT}: $(wc -c < "${OUT}" | tr -d ' ') bytes"
