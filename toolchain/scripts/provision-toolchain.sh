#!/usr/bin/env bash
# Install the hash-pinned Lean release into a new directory.
set -euo pipefail

if [ "$#" != 2 ]; then
    echo "Usage: $(basename "$0") <toolchain.lock> <lean_root>" >&2
    exit 1
fi

lock="$1"
lean_root="$2"
if [ -e "$lean_root" ] || [ -L "$lean_root" ]; then
    echo "Error: Lean destination already exists: $lean_root" >&2
    exit 1
fi
source "$(dirname "$0")/fetch-pinned.sh"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

url="$(jq -er '.lean.url' "$lock")"
sha="$(jq -er '.lean.sha256' "$lock")"
echo "Fetching Lean toolchain: $url"
fetch_pinned "$url" "$sha" "$work/lean.tar.zst"

# Upstream archives have a single top-level lean-<ver>-linux/ directory.
mkdir "$work/lean"
tar --zstd -xf "$work/lean.tar.zst" -C "$work/lean" --strip-components=1
if [ ! -x "$work/lean/bin/lean" ]; then
    echo "Error: extracted toolchain has no bin/lean" >&2
    exit 1
fi
mv -T "$work/lean" "$lean_root"
