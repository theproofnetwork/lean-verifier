#!/usr/bin/env python3
"""make_export.py: builds, exports and compresses a proof on your own machine, for an upload instead of a
repository (proofexchange.org#33). It runs in the verifier's build image, so the Lean, Lake and lean4export are the versions
the verifier pins; an export made by others is refused. Your package's code runs here, on your machine only.

    docker run --rm -v "$PWD:/work" -w /work <build image> python3 /opt/px/make_export.py \\
        --module MyProof --challenge-module Challenge --theorem target [--constructive] [--holes answer]

It writes `export.ndjson.zst` and prints its sha256 and size, which is what `POST /api/v1/exports` takes. The
challenge's module, theorem and whether it is constructive are on the problem's page (Contract)."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/opt/px")
import px  # noqa: E402

LEAN = {"PATH": "/opt/lean/bin:/usr/bin:/bin", "HOME": os.environ.get("HOME", "/tmp"), "LANG": "C.UTF-8"}


def sh(*command, **kw):
    print("+", " ".join(command)[:300], file=sys.stderr, flush=True)
    return subprocess.run(command, env=LEAN, **kw)


def targets(challenge_module, module, theorem, constructive, holes):
    try:
        config = px.comparison_config({"module": challenge_module, "theorem": theorem,
                                       "constructive": constructive, "holes": holes}, module, "/in/build.export")
    except px.Bad as e:
        sys.exit(str(e))
    path = Path("/tmp/make-export.json")
    path.write_text(json.dumps(config))
    out = sh("/opt/px/comparator", "--print-export-targets", str(path), check=True, stdout=subprocess.PIPE, text=True)
    return [t for t in out.stdout.splitlines() if t]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--module", required=True, help="your module, which proves the theorem")
    parser.add_argument("--challenge-module", required=True, help="the challenge's module")
    parser.add_argument("--theorem", required=True, help="the challenge's theorem")
    parser.add_argument("--constructive", action="store_true", help="the challenge is constructive")
    parser.add_argument("--holes", help="the challenge's comma-separated answer hole names")
    parser.add_argument("--out", default="export.ndjson.zst")
    # Higher is smaller but slower. Up to 19: the levels beyond need --ultra, whose windows can be larger than the
    # verifier decompresses with.
    parser.add_argument("--level", type=int, default=9, choices=range(1, 20), metavar="1-19",
                        help="zstd compression level (default: 9)")
    args = parser.parse_args()
    if not px.MODULE.match(args.module):
        sys.exit("--module: dotted ASCII identifiers only")
    toolchain = Path("lean-toolchain")
    if toolchain.exists() and px.lean_version(toolchain.read_text()) != px.TOOLCHAIN:
        sys.exit(f"lean-toolchain names {toolchain.read_text().strip()}, but the verifier pins {px.TOOLCHAIN}")

    wanted = targets(args.challenge_module, args.module, args.theorem, args.constructive, args.holes)
    if sh("lake", "build", args.module).returncode:
        sys.exit("the module doesn't build")
    path = sh("lake", "env", "/usr/bin/printenv", "LEAN_PATH", check=True, stdout=subprocess.PIPE, text=True)
    env = {**LEAN, "LEAN_SYSROOT": "/opt/lean", "LEAN_PATH": path.stdout.strip()}
    plain = Path(args.out).with_suffix("") if args.out.endswith(".zst") else Path(args.out + ".ndjson")
    # A declaration the module lacks is left out, as in the verifier: comparator says then what is missing.
    while True:
        with open(plain, "wb") as out:
            p = subprocess.run(["/opt/lean/bin/lean4export", args.module, "--", *wanted], env=env, stdout=out,
                               stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            break
        missing = [t for t in wanted if f"Constant {t} not found in environment." in p.stderr]
        if not missing:
            sys.exit(f"lean4export failed ({p.returncode}): {p.stderr[-2000:]}")
        print("not in the module, left out:", *missing, file=sys.stderr)
        wanted = [t for t in wanted if t not in missing]
    # The default window of these levels: the verifier decompresses with at most 2^30.
    sh("zstd", "-q", "-f", f"-{args.level}", "-T0", "--check", str(plain), "-o", args.out, check=True)
    digest = hashlib.sha256()
    with open(args.out, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    size = os.path.getsize(args.out)
    print(f"exported {plain.stat().st_size} bytes, compressed to {size}", file=sys.stderr)
    print(json.dumps({"sha256": digest.hexdigest(), "bytes": size, "file": args.out}))


main()
