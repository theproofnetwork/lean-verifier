#!/usr/bin/env python3
"""make_manifest.py <build image> <check image>: the manifest to publish, with images by digest."""
import json
import sys

BUILD_IMAGE, CHECK_IMAGE = sys.argv[1:3]
MB = 1_000_000
BUILD = {"cpus": 2, "memoryMb": 6000, "diskMb": 20000}
CHECK = {"cpus": 1, "memoryMb": 4096, "diskMb": 4000}
SMALL = {"cpus": 1, "memoryMb": 2048, "diskMb": 4000}


def group(resources, least=None):
    return {"min": least or resources, "default": resources}


def step(name, command, inputs, outputs=(), image=BUILD_IMAGE, **more):
    return {"name": name, "group": more.pop("group", name), "image": image, "command": ["/usr/bin/python3", *command],
            "inputs": inputs, "outputs": list(outputs), "limits": {"pids": 1000}, **more}


def out(name, mb, **kind):
    return {"name": name, "maxBytes": int(mb * MB), **kind}


def compiled(side):
    """Dependencies, build and export, of the challenge or the submission."""
    fails = {"rejectOnFailure": "build_failed"} if side == "submission" else {}
    outputs = [out("wanted", 0.2, json=True), out("config", 0.1), out("targets", 0.1)]
    if side == "challenge":
        outputs.append(out("preview", 0.15, json=True))
    return [
        step("ask", ["/opt/px/ask.py", side], [f"job.{side}"],
             outputs, image=CHECK_IMAGE, check=True),
        step("plan", ["/opt/px/plan.py", side], [f"job.{side}", "src.lock", "src.bundle"],
             [out("items", 1, json=True), out("packages", 1, json=True), out("own", 1, json=True)], untrusted=True),
        # Before anything is compiled: a package fixed to another Lean stops the run here (#45).
        step("toolchain", ["/opt/px/toolchain.py", side], [f"job.{side}", "src.lock", "src.bundle", "plan.items"],
             [out("items", 1, json=True)], image=CHECK_IMAGE, check=True),
        # Over the list as the toolchain check passed it on: none when it stopped the run.
        step("deps", ["/opt/px/dep.py"], [], [out("archive", 20000, grows=True)],
             forEach={"list": "toolchain.items", "max": 100, "sources": "src"}, untrusted=True),
        step("compile", ["/opt/px/compile.py", side], [f"job.{side}", "plan.packages", "plan.own", "deps.archive"],
             [out("archive", 10000, grows=True)], group="build", untrusted=True, **fails),
        step("build", ["/opt/px/export.py", side],
             [f"job.{side}", "ask.targets", "plan.packages", "plan.own", "deps.archive", "compile.archive"],
             [out("export", 2000)], untrusted=True),
    ]


def check(name, inputs, *more, group=None):
    return step(name, ["/opt/px/check.py", name, *more], inputs, image=CHECK_IMAGE, check=True, group=group or name)


def entry(inputs, steps, evidence, **more):
    return {"inputs": inputs, "fetches": [{"name": "src", "list": "ask.wanted", "max": 100}],
            "evidence": ["ask.wanted", *evidence], "steps": steps, **more}


print(json.dumps({
    "version": 1,
    "name": "lean",
    "parameters": {
        "challenge": {"source": "required", "fields": {
            "module": {"type": "string", "label": "Module", "format": "lean_module", "example": "Challenges.Collatz"},
            "theorem": {"type": "string", "label": "Theorem", "format": "lean_name", "example": "Challenges.Collatz.goal"},
            "holes": {"type": "string", "label": "Answer holes", "optional": True, "maxLength": 2000,
                      "description": "Comma-separated Lean definitions left as sorry. A submission must fill each with explicit data."},
            "constructive": {"type": "boolean", "label": "Constructive", "optional": True,
                             "description": "A proof may not use Classical.choice, nor may the statement's definitions (so no real numbers or Mathlib's classical instances). Otherwise propext, Quot.sound and Classical.choice are allowed."},
        }},
    },
    "submissionMethods": {
        "repository": {
            "source": "repository", "entrypoint": "verify",
            "fields": {"module": {"type": "string", "label": "Proof module", "format": "lean_module",
                                  "example": "Proofs.Main"}},
        },
        "export": {"source": "upload", "entrypoint": "verify_export"},
    },
    "presentation": {
        "challenge": {
            "titleFrom": "theorem",
            "titleStyle": "identifier",
            "moduleFromLink": {"field": "module", "extension": ".lean"},
            "statement": {"label": "Lean statement", "language": "lean4",
                          "source": {"kind": "checkOutput", "ref": "ask.preview"}},
            "rules": {
                "text": "The verifier compares the exact challenge declaration and its definitions. Its allowed axioms depend on whether the challenge is constructive.",
                "docsPath": "docs/tricks-and-exploits.md",
            },
        },
        "submissionMethods": {
            "repository": {
                "label": "Build from a Lean repository",
                "instructions": "Prove the challenge declaration under its full name. Use a module distinct from the challenge’s module and its descendants.",
                "docsPath": "docs/challenges-and-submissions.md",
            },
            "export": {
                "label": "Upload a Lean export",
                "instructions": "Use make_export.py in the build image for this verifier release to create the zstd-compressed lean4export file.",
                "docsPath": "docs/challenges-and-submissions.md",
                "upload": {"extensions": [".zst"], "mediaTypes": ["application/zstd"]},
            },
        },
    },
    "groups": {"ask": group(SMALL), "plan": group(SMALL), "toolchain": group(SMALL), "deps": group(BUILD), "build": group(BUILD),
               # Decompressing an upload: zstd's window (1 GiB at most) beside the stream it checks.
               "unpack": group({"cpus": 1, "memoryMb": 2048, "diskMb": 4000}),
               **{g: group(CHECK) for g in ("challenge", "comparator", "lean", "nanoda", "eink0rn")}},
    "entrypoints": {
        # Once for each challenge. What it exports is what submissions are compared with, for good.
        "check_challenge": entry(["challenge"], [
            *compiled("challenge"),
            check("challenge", ["ask.config", "build.export"]),
            # A statement no kernel accepts would make every proof of it fail.
            check("lean", ["build.export"], "of_challenge"),
            check("nanoda", ["ask.config", "build.export"], "of_challenge"),
            check("eink0rn", ["build.export"], "of_challenge"),
        ], ["build.export", "ask.preview"], results={"challenge_export": "build.export"}),
        "verify": entry(["submission", "challenge_export"], [
            *compiled("submission"),
            check("comparator", ["ask.config", "job.challenge_export", "build.export"]),
            check("answers", ["ask.config", "build.export"], group="comparator"),
            check("lean", ["build.export"]),
            check("nanoda", ["ask.config", "build.export"]),
            check("eink0rn", ["build.export"]),
            # Of a submission, its source is kept; the export's hash is in the report.
        ], []),
        # An export its submitter built and uploaded, zstd-compressed (proofexchange.org#33): no code of theirs runs, and the same
        # checks judge it. `unpack` only lets through a whole file of our exporter's versions.
        "verify_export": {"inputs": ["export", "challenge_export"], "steps": [
            step("unpack", ["/opt/px/unpack.py"], ["job.export"],
                 [out("export", 2000), out("config", 0.1)], image=CHECK_IMAGE, check=True),
            check("comparator", ["unpack.config", "job.challenge_export", "unpack.export"]),
            check("answers", ["unpack.config", "unpack.export"], group="comparator"),
            check("lean", ["unpack.export"]),
            check("nanoda", ["unpack.config", "unpack.export"]),
            check("eink0rn", ["unpack.export"]),
        ]},
    },
}, indent=1))
