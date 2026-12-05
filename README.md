# The Lean verifier

This is the official verifier for Lean 4 markets on [qedmarket.com](https://qedmarket.com).
A market there asks whether someone will prove a theorem by a date. This verifier decides whether a submitted proof
counts. When it passes a proof, the market resolves YES.

If you are about to bet, this page explains what this verifier checks and why you can trust its verdict. Three companion pages go deeper:

- [Tricks and exploits](docs/tricks-and-exploits.md): **Read this before betting** so that a challenge can't mislead you.
- [Challenges and submissions](docs/challenges-and-submissions.md) explains the challenge and submission format.
- [Architecture](docs/architecture.md) goes into the implementation details for those interested.

## Verifying untrusted submissions

The submission is build in an isolated sandbox so that it cannot maliciously influence the other verification steps. Then the built challenge and submission is fed to [lean-comparator](#link-missing) which ensures:

- The submission proves exactly the challenge's statement down to each definition.
- No illegal assumptions/axioms are used. Only `propext`, `Quot.sound` and `Classical.choice` are allowed. (For constructive challenges `Classical.choice` is denied too.)
- Sorries and native decides are refused.
- Three independent kernel implementations accept it (lean4, nanoda, eink0rn). It is very unlikely that a submission exploits a bug in each of them.

A prover may also build the export on their own machine with the verifier's build image and upload it ([how](docs/challenges-and-submissions.md#an-export-instead-of-a-repository)). It goes through the same checks.

## Beware of untrusted challenges

The verifier doesn't check the source challenge since that is literally the market definition you are betting on.
This leads to some [tricks](docs/tricks-and-exploits.md#part-1-a-statement-that-isnt-what-it-seems) that can fool traders:

- There might be trivial statements or unprovable ones.
- The market page shows an excerpt of the pinned challenge declaration and links to the full source. However the other lines may contain redefinitions (e.g of the + operator) that alter the statements meaning.
- Only the lean statement counts so title and description outright lie to you.

If you encounter one of the last two, please report it as we are quick to ban such behaviour.

## Check it yourself

You can run the same verification on your own machine. You need Docker, Python 3 and bubblewrap.

```sh
git clone https://github.com/theproofnetwork/lean-verifier && cd lean-verifier
git checkout <the commit the verifier's page shows>
git clone https://github.com/theproofnetwork/proofexchange.org ../proofexchange.org   # the platform's local runner
# The images, by the digests the verifier's page shows; unpack each into a directory.
docker pull ghcr.io/theproofnetwork/lean-build@sha256:…   # and lean-check
```

Then follow [Trying it](https://github.com/theproofnetwork/proofexchange.org/blob/main/verifiers/README.md#trying-it)
with the manifest that `src/make_manifest.py` prints. To build the images from source instead:
`docker build -f src/Dockerfile --target build .` (and `--target check`).

## For developers

- [`src/`](src/README.md): the verifier itself (the manifest, the steps, the Dockerfile and the tests). The technical
  reference is [`src/README.md`](src/README.md).
- [`toolchain/toolchain.lock`](toolchain/toolchain.lock) pins the compiler archives and source commits for the verifier tools.
- `notes/`: measurements behind design decisions.
- How verifiers work on the platform in general:
  [Writing a verifier](https://github.com/theproofnetwork/proofexchange.org/blob/main/verifiers/README.md).

**Releasing:** a tag `lean-v2-*` (or running the workflow by hand on `main`) tests and then publishes
`ghcr.io/theproofnetwork/lean-build` and `lean-check` by digest. Both images are built from the same toolchain lock
used by the tests. The workflow prints the manifest and the `versions` to register:
the repository URL, the commit, and the folder `src`.

### Dependency updates

The [dependency update workflow](.github/workflows/update-toolchain.yml) runs weekly and on demand from the default
branch. It proposes one lockfile PR for Lean, comparator, its pinned lean4export, and the matching Mathlib test
fixture. It prefers stable Lean releases. Set the repository variable `LEAN_UPDATE_ALLOW_RC` to `true` to also
consider Lean release candidates. The workflow proposes separate PRs for stable nanoda and eink0rn tags that descend
from their current pins. Renovate handles the Ubuntu 24.04 image digest and the GitHub Actions it finds in workflows.

Install Renovate for the repository to enable its PRs. For toolchain PRs, install a GitHub App on this repository
with write access to contents and pull requests. Set the Actions variable `TOOLCHAIN_UPDATE_APP_CLIENT_ID` and the
Actions secret `TOOLCHAIN_UPDATE_APP_PRIVATE_KEY` from that App. The App token lets the generated PRs trigger CI.
Without the App variable, the workflow reports candidates in its logs and job summary.

Review the candidate's upstream changes and the CI results before merging. Update the comparator patches in the PR
if upstream changes prevent them from applying. The updater leaves open PRs available for these edits. CI builds both
images, checks verdicts through all three kernels, and compiles and exports a module that imports the pinned Mathlib
fixture. Challenge and submission dependencies are still resolved by their own Lake manifests. After merging, use the
normal release workflow to publish and register a new verifier version.
