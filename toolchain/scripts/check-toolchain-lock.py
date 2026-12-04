#!/usr/bin/env python3
"""Check the source recipes and archive pins before building verifier images."""

import json
import re
import sys
from pathlib import Path


def check(lock):
    data = json.loads(lock.read_text(encoding="utf-8"))
    errors = []

    if not re.fullmatch(r"[a-f0-9]{40}", data["mathlib_fixture"]["commit"]):
        errors.append("mathlib_fixture.commit must be a full lowercase Git SHA-1")

    archives = {
        "lean": data["lean"],
        "build_toolchains.rust": data["build_toolchains"]["rust"],
        "build_toolchains.ghc": data["build_toolchains"]["ghc"],
    }
    for label, entry in archives.items():
        if not entry.get("version"):
            errors.append(f"{label}.version is required")
        if not re.fullmatch(r"https://[^\s\x00-\x1f@]+", entry.get("url", "")):
            errors.append(f"{label}.url must be an HTTPS URL")
        sha = entry.get("sha256", "")
        if not re.fullmatch(r"[a-f0-9]{64}", sha) or sha == "0" * 64:
            errors.append(f"{label}.sha256 must be a nonzero lowercase SHA-256")

    names = set()
    for tool in data["tools"]:
        name = tool["name"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or name in names:
            errors.append(f"Invalid or duplicate tool name: {name!r}")
        names.add(name)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", tool.get("repo", "")):
            errors.append(f"{name}.repo must be a GitHub owner/repository")
        if not re.fullmatch(r"[a-f0-9]{40}", tool.get("commit", "")):
            errors.append(f"{name}.commit must be a full lowercase Git SHA-1")

        build = tool.get("build")
        if build not in ("lake", "cargo", "script"):
            errors.append(f"{name}.build is unsupported: {build!r}")
        if build == "lake" and not tool.get("target"):
            errors.append(f"{name}.target is required for Lake")
        if build == "script" and not tool.get("script"):
            errors.append(f"{name}.script is required for a script build")
        artifact = tool.get("artifact", "")
        if not artifact or Path(artifact).is_absolute() or ".." in Path(artifact).parts:
            errors.append(f"{name}.artifact must be relative to the source directory")

        patches = tool.get("patches", [])
        if not isinstance(patches, list):
            errors.append(f"{name}.patches must be a list")
            continue
        for patch in patches:
            if not patch.startswith("patches/") or ".." in patch or not (lock.parent / patch).is_file():
                errors.append(f"{name}.patches must name existing patches: {patch!r}")
    return errors


def main():
    lock = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "toolchain.lock"
    try:
        errors = check(lock)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        errors = [str(exc)]
    for error in errors:
        print(f"{lock}: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"{lock}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
