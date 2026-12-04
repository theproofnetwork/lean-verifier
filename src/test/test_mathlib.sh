#!/usr/bin/env bash
# Compile and export a small Mathlib-based module with the verifier image.
set -euo pipefail

image="${1:?pass the build image}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
commit="$(jq -er .mathlib_fixture.commit "$root/toolchain/toolchain.lock")"
version="$(jq -er .lean.version "$root/toolchain/toolchain.lock")"

docker run --rm -i -e PATH=/opt/lean/bin:/usr/bin:/bin "$image" bash -s -- "$commit" "$version" <<'BASH'
set -euo pipefail
commit="$1"
version="$2"
git init -q /tmp/mathlib
cd /tmp/mathlib
git fetch -q --depth 1 https://github.com/leanprover-community/mathlib4.git "$commit"
git checkout -q --detach FETCH_HEAD
test "$(git rev-parse HEAD)" = "$commit"
test "$(cat lean-toolchain)" = "leanprover/lean4:$version"
test "$(cat /opt/px/lean-version)" = "$version"

lake build --no-cache +Mathlib.Data.Nat.Init
cat >VerifierSmoke.lean <<'LEAN'
module

public import Mathlib.Data.Nat.Init

public theorem verifierSmoke (n : ℕ) : 0 < n.succ := Nat.succ_pos'
LEAN
lake env lean VerifierSmoke.lean -o .lake/build/lib/lean/VerifierSmoke.olean
lake env lean4export VerifierSmoke -- verifierSmoke > /tmp/verifier-smoke.ndjson
test -s /tmp/verifier-smoke.ndjson
BASH
