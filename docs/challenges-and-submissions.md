# Challenges and submissions

What this verifier expects. A **challenge** is the theorem a market is about, stated in Lean with `sorry` as its proof.
A **submission** is a proof of it. Both are Lean 4 packages in public GitHub repositories, pinned to a commit.

[Back to the overview](../README.md) · [Tricks and exploits](tricks-and-exploits.md)

The published manifest declares the market’s Lean statement preview and the instructions for the repository
and export submission methods. The challenge check extracts the preview from the pinned module.

## Rules for both

A challenge or a submission is a repository at one commit. The platform copies it when it is submitted, so later
pushes, force-pushes or deleting the repository change nothing.

**The package**
- **A public repository on github.com**, at a full commit id (not a branch or a tag).
- **A Lake package at the repository's root**: a `lakefile.toml` or `lakefile.lean`, and a committed
  `lake-manifest.json`. Run `lake update` and commit the manifest it writes. Without one, the package is refused.
- **Lean `v4.34.0-rc2`.** That is the version this verifier checks with: write `leanprover/lean4:v4.34.0-rc2` in
  `lean-toolchain`. A package (or a dependency) that fixes another version stops the run before anything is compiled.
  Mathlib fixes its version this way. A challenge is then refused with the version it needs, and a submission ends as
  *couldn't finish*. A package written for another version that happens to compile is fine.
- **Module names** are dotted ASCII identifiers (`Foo.Bar_2`), at most 200 characters.
- **No compiled files.** Nothing under `.lake/` and no `.olean`, `.ilean` or `.ir` files. The verifier compiles
  everything itself. In a submission or a challenge such files are refused. In a dependency they are deleted
  before compiling. (Add `.lake/` to `.gitignore`.)
- **Files count exactly as committed.** `.gitattributes` filters, line-ending conversion and `$Id$` expansion are
  ignored. The lakefile and the manifest must be regular files, not links.
- **No git submodules.** A challenge or a submission with one is refused when it is copied. A dependency may have
  them: their content isn't copied, so their folders are empty, as Lake leaves them in a dependency anyway.

**Dependencies**
- Every dependency in `lake-manifest.json` must be a git repository with an `https://` address, pinned to a commit
  (`lake update` does that). Local `path` dependencies, `http://`, addresses with user names and branch names are
  refused.
- At most 100 dependencies, each named once.
- The platform copies each one at its commit and pins it by a digest of its files. Only the modules your module
  actually imports are compiled.
- **Mathlib works**, any version made for Lean `v4.34.0-rc2`. It is compiled from source, never from Mathlib's
  prebuilt cache. Compiled packages are kept and shared between runs that need exactly the same thing, so a
  popular Mathlib commit is usually compiled already.

## A challenge

**Parameters** (given when the challenge is created on the platform):

| Parameter | Meaning |
|---|---|
| `module` | The module that states the theorem, e.g. `Challenge` |
| `theorem` | The theorem's full name, e.g. `Challenge.goldbach` |
| `holes` | Optional comma-separated full names of definitions that a submission must fill |
| `constructive` | Optional. If true, `Classical.choice` is not allowed, neither in the proof nor in anything the statement stands on |

**What it must satisfy.** Before the first market on it, the challenge goes through the verifier once
(`check_challenge`). It is refused as `challenge_invalid` unless all of these hold:

- It compiles, and `theorem` exists in `module` and is a theorem.
- What the statement stands on uses no axioms beyond the allowed ones. The challenge's own proof may be `sorry`.
- The statement doesn't use a `private` declaration of `module` itself, because no submission could state that.
  Private declarations in *other* modules of the challenge are fine.
- Its allowed axioms are Lean's own. A challenge written with `prelude` could declare its own `propext` (say,
  `axiom propext : False`). The verifier compares the challenge's axioms, and everything Lean's axioms and built-in
  constants stand on, with Lean's real ones.
- All three kernels accept its export, with the `sorry`.

What that check exports, the statement and everything it stands on, is stored. Every submission is compared with
that export, for good.

**The verifier doesn't check that the statement is the right one.** It doesn't check that it is true, provable, or
what the market's title says either. A challenge that is already proven is fine.

**Recommended layout.** Put the definitions in a module of their own and the theorem in another. Submissions can
then import the definitions without importing the `sorry`.

```
lakefile.toml
lake-manifest.json        # from `lake update`
lean-toolchain            # leanprover/lean4:v4.34.0-rc2
Challenge/Defs.lean       # definitions the statement uses
Challenge.lean            # import Challenge.Defs; the theorem with `sorry`
```

```toml
# lakefile.toml
name = "challenge"
defaultTargets = ["Challenge"]

[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4"
rev = "…"   # a Mathlib commit made for Lean v4.34.0-rc2

[[lean_lib]]
name = "Challenge"
```

```lean
-- Challenge.lean
import Challenge.Defs

namespace Challenge

theorem target : ∀ n : ℕ, 2 < n → Even n → IsSumOfTwoPrimes n := by
  sorry

end Challenge
```

## Questions with an explicit answer

Leave a definition for each answer and list its full name in `holes`. The theorem's statement must use every
listed definition. For example, set `holes` to `answer` for this challenge.

```lean
def answer : Nat := sorry

theorem target : 20 ≤ answer * answer ∧ ∀ n : Nat, 20 ≤ n * n → answer ≤ n := sorry
```

In the submission, give `answer` the value `5` and prove the same theorem. The verifier checks the original
expression, so an arithmetic expression, a helper definition, or a program that searches for the answer cannot
fill the hole even if it computes `5`.

Use plain inductive data such as `Bool`, `List (Nat × Int)`, or a custom inductive type whose fields are also
data. The checker accepts constructor applications, natural and integer numerals, and string literals. Answer
types must be written directly and have no indices, proof fields, or function fields. A hole declared directly
as `Prop` accepts exactly `True` or `False`. Use a data representation for other answers, such as a pair of
integers for a rational or a custom expression type for a symbolic value.

A passing submission supplies all the answers and proves the theorem. Its verdict includes a plain-text
preview of the answers. The verifier uses the same verification limits for questions as for theorem proofs.

## A submission

**Parameters:**

| Parameter | Meaning |
|---|---|
| `module` | The module that contains the proof, e.g. `Proof`. It may not be the challenge's `module` or below it (`Challenge.Proof` is refused). |

**What it must contain.** A theorem with **the same full name** as the challenge's (`Challenge.target` above) and
**the same statement**. Every definition the statement uses must be the same as in the challenge: same name, same
type, same body. comparator compares them constant by constant, so:

- **Use the same dependencies at the same commits as the challenge,** above all the same Mathlib. If `Real` or
  `Nat.Prime` is defined differently in your Mathlib commit, the statement is a different one (`statement_mismatch`).
- **Get the challenge's own definitions by depending on the challenge's repository** at the challenge's commit and
  importing its definitions module (`import Challenge.Defs`). Don't import the module with the `sorry`. Its `target`
  would clash with yours, or its `sorry` would be your proof (`disallowed_axiom`). If the challenge keeps its
  definitions in the same module as the theorem, copy them exactly, in the same namespace.
- **The proof** may use only `propext`, `Quot.sound` and `Classical.choice` (not `Classical.choice` for a constructive
  challenge). Not `sorry`, not an `axiom` of your own, not `native_decide`. `decide`, `norm_num`, `simp`, `omega` and the
  rest of Lean's and Mathlib's tactics are fine: they produce ordinary proof terms.
- Only what the theorem depends on is checked. Other theorems in the module, even with `sorry`, don't matter.

```toml
# lakefile.toml of a submission
name = "proof"
defaultTargets = ["Proof"]

[[require]]
name = "challenge"
git = "https://github.com/someone/challenge"
rev = "<the challenge's commit>"

[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4"
rev = "<the same Mathlib commit as the challenge>"

[[lean_lib]]
name = "Proof"
```

```lean
-- Proof.lean
import Challenge.Defs

namespace Challenge

theorem target : ∀ n : ℕ, 2 < n → Even n → IsSumOfTwoPrimes n := by
  …

end Challenge
```

Before you submit, check locally that `lake build Proof` works with Lean `v4.34.0-rc2` and that
`#print axioms Challenge.target` lists nothing beyond the three allowed axioms.

## An export instead of a repository

A proof can also be submitted as an **export** you built on your own machine, instead of a repository: for a proof
whose build is too large or too slow for the platform's machines, or that you don't want to publish yet. The export
is judged by the same checks as a repository's (comparator and the three kernels). Only the compiling happens on your
side, so none of your code runs on the platform's machines.

**Make it with the verifier's own build image**, the one the verifier's page lists by digest
(`ghcr.io/theproofnetwork/lean-build@sha256:…`). It has the pinned Lean and `lean4export`. An export made with other
versions isn't judged. In your package's directory, with the challenge's module, theorem and `constructive` from the
problem's page:

```sh
docker run --rm -v "$PWD:/work" -w /work ghcr.io/theproofnetwork/lean-build@sha256:… \
    python3 /opt/px/make_export.py --module Proof --challenge-module Challenge --theorem Challenge.target [--holes Challenge.answer] [--constructive] [--level 1-19]
```

It compiles your module, exports the theorem with everything it stands on, and writes `export.ndjson.zst`, printing
its sha256 and size. `--level` sets zstd's compression level, 9 by default: higher makes a smaller upload but takes longer. Upload that file on the problem's submit page ("An export you built"), or through the API
(`POST /api/v1/exports`, then a submission with `{"export": {"sha256": …}}`). Optionally, add a link to the source. It is
shown as unverified, because only the export is judged.

The rules for what the proof must contain are the same as for a repository: the same theorem name and statement,
built on the same definitions (the same Mathlib commit as the challenge), and only the allowed axioms. The file may be
at most 1 GB compressed and 2 GB decompressed. The platform keeps it for a few days, and only its hash after the
verdict. A pass on an export is public like any other: the export's sha256 is what was proved.

## Verdicts

A run ends as **passed**, **rejected** or **couldn't finish**. Only *passed* resolves a market YES. Only *rejected*
counts against a submission.

| Verdict | Reason | What happened |
|---|---|---|
| passed | `ok` | Same statement, allowed axioms, all three kernels accept |
| rejected | `invalid_package` | The package breaks a rule above (no manifest, compiled files, an unpinned dependency, a bad module name, ...) |
| rejected | `build_failed` | The submission's own module doesn't compile |
| rejected | `statement_mismatch` | The theorem is missing, is not a theorem, or states something else, or a definition it uses differs from the challenge's |
| rejected | `invalid_answer` | An answer is not explicit data of the allowed form |
| rejected | `disallowed_axiom` | The proof depends on `sorry`, an axiom of its own, `native_decide` or `Classical.choice` in a constructive challenge |
| rejected | `kernel_rejected` | The Lean kernel or eink0rn found the proof wrong |
| couldn't finish | `toolchain_mismatch` | A package is fixed to another Lean version. It wasn't judged |
| couldn't finish | `kernel_unsupported` | A kernel hit a limit (recursion depth, memory, a number too large) or doesn't support something in the proof |
| couldn't finish | `challenge_invalid` | The challenge itself can't be judged. Never the submitter's fault |
| couldn't finish | `export_unreadable`, `export_malformed`, `export_too_large`, `export_version` | Uploaded exports only: the file isn't zstd, isn't whole, has a line that isn't JSON, is too large decompressed, or wasn't made with the pinned Lean and exporter. Nothing about the proof was judged |
| couldn't finish | `verifier_error` | Something broke that isn't the submission's fault: a dependency that doesn't build, a crash of a checker, the module not found, ... |

The platform adds its own reasons for runs that stop before a verdict, for example when the submitter's compute quota
runs out. Those are never rejections either. Each run keeps its logs and evidence, which the submission's page
shows.

## Limits

These limits come from the machines the steps run on and from the platform. A correct proof that exceeds them ends as
*couldn't finish*.

| What | Limit |
|---|---|
| Lean version | `v4.34.0-rc2` |
| Repository | up to 100,000 files and 2 GB, and a git bundle of up to 100 MB |
| Dependencies | 100 |
| Compiling (`deps`, `compile`, `build`) | 2 CPUs, 6,000 MB of memory, 20,000 MB of disk per step |
| Each check (comparator and each kernel) | 1 CPU, 4,096 MB of memory |
| Kernels | their own limits on recursion depth and on the size of numbers they compute with (Lean's kernel refuses to compute with very large numbers) |

A long compile that runs out of compute quota is saved and continues in a later run.

Known gaps, both tracked:
- nanoda can overflow its stack on very deep proof terms. That is *couldn't finish*.
- **eink0rn wrongly rejects some true statements that compute with very large powers**, such as
  `2 ^ 1000000 % 3 = 1` proved by `decide` or `rfl`. That is a *rejection* (`kernel_rejected`) of a valid proof, the
  one known case where a rejection isn't evidence
  ([proofexchange.org#124](https://github.com/theproofnetwork/proofexchange.org/issues/124)). Avoid making a kernel
  compute such numbers. Prove the fact with lemmas instead.

## Running it locally

The [overview](../README.md#check-it-yourself) explains how to run the same verification on your own machine with the
published images.
