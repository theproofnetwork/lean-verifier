# Architecture

How the verifier checks a submission, why you can trust its verdict, and what you still have to trust.

[Back to the overview](../README.md) · [Challenges and submissions](challenges-and-submissions.md) · [Tricks and exploits](tricks-and-exploits.md)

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

**An uploaded export** (`verify_export`) skips the untrusted steps: the prover ran them on their own machine, with
the build image's pinned tools (`make_export.py`). Instead, **`unpack`** decompresses the upload with limits on size,
memory and line length. It checks that every line is JSON and that the first line names the same exporter, Lean and
format as the verifier's own. A file that fails any of that ends as *couldn't finish*, never as a rejection. Then
comparator and the three kernels run on it exactly as on a build's export. This needs no extra trust: the checks
already treat the export as hostile input, because a build's export is written by the submission's code too.

A challenge goes through the same steps once, before its first market (`check_challenge`). That run also confirms the
statement can be judged at all: it compiles, the theorem exists, the kernels accept it (with its `sorry`), and its
allowed axioms really are Lean's own.

## Why you can trust it

**You can see exactly what runs.** This repository is the verifier. The platform records, for every verifier it lists,
the commit of this repository and the container images by their sha256 digest. The verifier's page shows both.
Images are built from that commit by the public [workflow](../.github/workflows/lean-verifier.yml) and published on
`ghcr.io`, and the platform keeps its own copy, so a listed verifier can't be swapped out later. The toolchain is pinned
in [`toolchain/toolchain.lock`](../toolchain/toolchain.lock). The image build verifies the SHA-256 hashes of the Lean,
Rust and GHC archives, then builds comparator, nanoda, eink0rn and lean4export from their fixed upstream commits.

**The submitter's code can't decide.** The design assumes the submission is hostile, and an uploaded export is no
different. Its code runs only in the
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
([details](challenges-and-submissions.md#limits)).

**Known attacks are tested.** [`src/test/test_verifier.py`](../src/test/test_verifier.py) runs whole verifications on
hostile inputs: `sorry`, axioms, `native_decide`, a proof added while skipping the kernel, redefined definitions,
planted compiled files, tools replaced while compiling, a challenge that redefines Lean's axioms, decoy commits,
symlinks and more. CI runs the suite on every change. The platform and this verifier have been through several
rounds of penetration testing (reports in
[proofexchange.org/pen-test](https://github.com/theproofnetwork/proofexchange.org/tree/main/pen-test)).
[Tricks and exploits](tricks-and-exploits.md#part-2-a-proof-that-isnt-one) lists the attacks and what stops each.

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
