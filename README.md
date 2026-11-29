# The Lean verifier

This is the official verifier for Lean 4 markets on [proofexchange.org](https://github.com/theproofnetwork/proofexchange.org).
A market there asks whether someone will prove a theorem by a date. This verifier decides whether a submitted proof
counts. When it passes a proof, the market resolves YES.

If you are about to bet, this page explains what a "passed" verdict guarantees, what it doesn't, how the check works,
and why you can trust it. Two companion pages go deeper:

- [Challenges and submissions](docs/challenges-and-submissions.md): what a challenge and a proof must look like, with an
  example, and what each verdict means.
- [Tricks and exploits](docs/tricks-and-exploits.md): how a market can mislead you, how a fake proof tries to get
  through, and what the verifier does about each. **Read its first part before betting on a statement you haven't read
  closely.**

## What a "passed" verdict means

A submission passes only if all of this holds:

1. **It proves exactly the challenge's statement.** The theorem has the same name and the same statement. Every definition
   that the statement uses (`Prime`, `Real`, `≤`, a definition of the challenge's own) is the same, constant for constant,
   as in the challenge. Text doesn't count. Notation, macros or a definition of the same name with another meaning
   can't make another statement look like this one.
2. **It uses no assumptions beyond Lean's standard ones.** The proof and everything it stands on use at most `propext`,
   `Quot.sound` and `Classical.choice`. If the challenge is marked *constructive*, `Classical.choice` is not allowed
   either. `sorry`, any `axiom` of the submitter's own, and `native_decide` (which trusts compiled code) are refused.
3. **Three independent proof checkers accept it.** These are Lean's own kernel (C++), nanoda (an independent
   implementation in Rust) and eink0rn (a clean-room implementation in Haskell). They check the same file, each in a
   sandbox of its own, and every one must accept. One rejection is enough to reject.
4. **It was compiled from source by the verifier.** That includes all of its dependencies, Mathlib among them. Nothing
   precompiled is taken from a repository or from a cache.

## What it does not tell you

- **Whether the statement means what the market's title says.** That is the biggest risk in betting, and no verifier
  can check it. A statement can be trivially true, or impossible because of a typo. It can depend on a definition that
  isn't the usual one, or be about Lean's `Nat` subtraction where you assumed the integers. The verifier holds the proof
  to the statement *as written in Lean*. Read the statement, not the title.
  [Tricks and exploits](docs/tricks-and-exploits.md#part-1-a-statement-that-isnt-what-it-seems) lists what to look for.
- **Whether the theorem is true or provable.** A challenge that is already proven, or can't be proven, is accepted as
  a challenge.
- **That every correct proof will pass.** A correct proof can still fail to finish. It can need more than the
  verifier's resources, need a different Lean version, or hit a limit of one of the checkers. Such a run ends as
  *couldn't finish*, never as *rejected*. But it doesn't resolve the market YES either.
  [The details](docs/challenges-and-submissions.md#limits).

## How a check works

Every repository is copied by the platform at the commit you name before anything runs. The platform also copies
every dependency, pinned to a commit and checked by a digest of its files. Then the verifier's steps run, each in its
own sandbox (gVisor) on a machine that is thrown away afterwards. None of them has network access.

```mermaid
flowchart LR
  subgraph untrusted["Runs the package's code (can't decide anything)"]
    plan["plan<br/>which modules are needed"] --> deps["deps<br/>compile dependencies"] --> compile["compile<br/>compile the module"] --> build["build<br/>export the theorem"]
  end
  ask["ask<br/>read the package's files,<br/>enforce the rules"] --> plan
  build --> export[("export:<br/>the theorem and everything<br/>it stands on")]
  export --> comparator["comparator<br/>same statement?<br/>allowed axioms?"]
  export --> lean["Lean kernel"]
  export --> nanoda["nanoda"]
  export --> eink0rn["eink0rn"]
  chal[("the challenge's export,<br/>made once")] --> comparator
```

1. **`ask`** reads the repository's files without running anything. It checks the package rules: a Lake package, every
   dependency pinned to a commit, no compiled files. It also works out which declarations must be exported.
2. **`plan`, `deps`, `compile` and `build`** compile the submission. Compiling Lean runs code, because a `lakefile.lean`,
   a macro or `#eval` can do anything. So these steps are **untrusted**: nothing they write or print can accept a
   proof. They produce one file, the **export**: the theorem and every definition and lemma it stands on, written out
   by Lean's official exporter (`lean4export`) as plain terms.
3. **The checks** read only that export. **comparator** (from the Lean FRO) compares it with the challenge's export,
   which was made once when the challenge was first checked and never changes after. It confirms the statement and
   every definition it uses are identical and that only allowed axioms are used. **The three kernels** each re-check
   every proof in the export from scratch.

A challenge goes through the same steps once, before its first market (`check_challenge`). That run also confirms the
statement can be judged at all: it compiles, the theorem exists, the kernels accept it (with its `sorry`), and its
allowed axioms really are Lean's own.

## Why you can trust it

**You can see exactly what runs.** This repository is the verifier. The platform records, for every verifier it lists,
the commit of this repository and the container images by their sha256 digest. The verifier's page shows both.
Images are built from that commit by the public [workflow](.github/workflows/lean-verifier.yml) and published on
`ghcr.io`, and the platform keeps its own copy, so a listed verifier can't be swapped out later. The toolchain is pinned
by version and hash in [`toolchain/toolchain.lock`](toolchain/toolchain.lock): Lean `v4.34.0-rc2`, comparator, nanoda,
eink0rn and lean4export, each at a fixed commit.

**The submitter's code can't decide.** The design assumes the submission is hostile. Its code runs only in the
untrusted steps, which have no say. The checks are separate programs from a separate image (`check`), which contains
no Lean compiler and runs no package code, and they read nothing but the export. A forged or tampered export doesn't
help either. comparator compares it with the challenge's, and each kernel re-checks every proof in it, so a "proof"
the kernels haven't verified doesn't survive.

**No single checker has to be right.** The three kernels were written independently, in three languages, with
different strategies. A bug that accepts a false proof would have to be in all three at once. They take part in the
[Lean kernel arena](https://arena.lean-lang.org), where they are tested against hand-crafted bad proofs.

**Rejections need evidence.** A submission is *rejected* only for a definite reason: the package breaks the rules, the
module doesn't compile, comparator finds another statement or a forbidden axiom, or a kernel rejects the proof. A
timeout, too little memory, a checker that crashes or a dependency that doesn't build is *couldn't finish*. Such a run
doesn't count against the submitter. One exception is known and tracked: eink0rn wrongly rejects some true statements
that make it compute with very large powers
([details](docs/challenges-and-submissions.md#limits)).

**Known attacks are tested.** [`src/test/test_verifier.py`](src/test/test_verifier.py) runs whole verifications on
hostile inputs: `sorry`, axioms, `native_decide`, a proof added while skipping the kernel, redefined definitions,
planted compiled files, tools replaced while compiling, a challenge that redefines Lean's axioms, decoy commits,
symlinks and more. CI runs the suite on every change. The platform and this verifier have been through several
rounds of penetration testing (reports in
[proofexchange.org/pen-test](https://github.com/theproofnetwork/proofexchange.org/tree/main/pen-test)).
[Tricks and exploits](docs/tricks-and-exploits.md#part-2-a-proof-that-isnt-one) lists the attacks and what stops each.

## What you still have to trust

No verifier removes all trust. This is what's left:

- **Lean's logic and its three axioms.** Classical mathematics rests on them (Mathlib does), and they are widely
  believed to be consistent.
- **The exporter and comparator.** All three kernels read the export that `lean4export` wrote, and comparator decides
  whether two statements are the same. Both are small official Lean FRO tools, but a bug in either would affect all
  three kernels alike.
- **The platform.** It runs the steps, keeps the challenge's export and records the verdict. Its code is public too, in
  [proofexchange.org](https://github.com/theproofnetwork/proofexchange.org).
- **The people who register verifiers.** Only the platform's admins mark a verifier as official, and the commit and
  image digest they registered are public. Anyone can check that the image was built from this repository: the
  workflow run that published it prints its digests.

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
- `toolchain/`: the pinned Lean toolchain and the checkers' builds.
- `notes/`: measurements behind design decisions.
- How verifiers work on the platform in general:
  [Writing a verifier](https://github.com/theproofnetwork/proofexchange.org/blob/main/verifiers/README.md).

**Releasing:** a tag `lean-v2-*` (or running the workflow by hand on `main`) tests and then publishes
`ghcr.io/theproofnetwork/lean-build` and `lean-check` by digest. It prints the manifest and the `versions` to register:
the repository URL, the commit, and the folder `src`.

**History:** moved from `verifiers/lean-v2` and `verifiers/lean` of proofexchange.org on 2026-11-29
(proofexchange.org#167), with its history. Issue and pull request numbers in the code and in commits up to then (`#45`,
`#111`, ...) are proofexchange.org's.
