# The Lean verifier

The official Lean 4 verifier of [proofexchange.org](https://github.com/theproofnetwork/proofexchange.org): a manifest
and two container images that decide whether a submission proves a challenge's theorem. How a verifier works in general
is in [Writing a verifier](https://github.com/theproofnetwork/proofexchange.org/blob/main/verifiers/README.md).

- [`lean-v2/`](lean-v2/README.md): the verifier. Its folder is what a registration names.
- `toolchain/`: the pinned Lean toolchain and checker binaries it is built from (`toolchain.lock`).

## Releasing

A tag `lean-v2-*` (or running the workflow by hand on `main`) tests, publishes `ghcr.io/theproofnetwork/lean-build` and
`lean-check` by digest, and prints the manifest and `versions` to register with `POST /api/v1/verifiers` as an admin:
the repository URL, the commit, and the folder `lean-v2`.

## History

Moved from `verifiers/lean-v2` and `verifiers/lean` of proofexchange.org on 2026-11-29 (proofexchange.org#167), with
their history. Issue and pull request numbers in the code and in commits up to then (`#45`, `#111`, ...) are
proofexchange.org's.
