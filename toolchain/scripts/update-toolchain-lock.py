#!/usr/bin/env python3
"""Find newer upstream toolchain pins and write one dependency update to the lock."""

import argparse
import base64
import json
import os
import re
import sys
from itertools import count
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


LOCK = Path(__file__).resolve().parents[1] / "toolchain.lock"
LEAN = "leanprover/lean4"
MATHLIB = "leanprover-community/mathlib4"
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-rc(\d+))?")
COMMIT = re.compile(r"[a-f0-9]{40}")
DIGEST = re.compile(r"sha256:([a-f0-9]{64})")


def github(path, *, optional=False):
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"https://api.github.com/repos/{path}", headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        if optional and exc.code == 404:
            return None
        raise


def version(tag):
    match = VERSION.fullmatch(tag)
    if match:
        major, minor, patch, rc = match.groups()
        return int(major), int(minor), int(patch), rc is None, int(rc or 0)


def tags(repo):
    """Release-style tags, newest first. Ignore nightly and other named tags."""
    found = {}
    for page in count(1):
        batch = github(f"{repo}/tags?per_page=100&page={page}")
        for entry in batch:
            tag = entry["name"]
            if version(tag) and COMMIT.fullmatch(entry["commit"]["sha"]):
                found[tag] = entry["commit"]["sha"]
        if len(batch) < 100:
            break
    return sorted(found.items(), key=lambda entry: version(entry[0]), reverse=True)


def upstream_file(repo, commit, file):
    data = github(f"{repo}/contents/{file}?ref={commit}", optional=True)
    if data is not None:
        return base64.b64decode(data["content"]).decode("utf-8").strip()


def compare(repo, old, new):
    return github(f"{repo}/compare/{old}...{new}?per_page=1")["status"]


def lean_asset(tag):
    release = github(f"{LEAN}/releases/tags/{quote(tag, safe='')}", optional=True)
    if not release or release["draft"]:
        return None
    name = f"lean-{tag.removeprefix('v')}-linux.tar.zst"
    url = f"https://github.com/{LEAN}/releases/download/{tag}/{name}"
    for asset in release["assets"]:
        if asset["name"] == name and asset["browser_download_url"] == url:
            digest = DIGEST.fullmatch(asset.get("digest") or "")
            if digest:
                return {"version": tag, "url": url, "sha256": digest[1]}


def update_lean(lock, tools, allow_rc):
    current = version(lock["lean"]["version"])
    comparator, exporter = tools["comparator"], tools["lean4export"]
    candidates = [(tag, commit) for tag, commit in tags(comparator["repo"])
                  if version(tag) > current and (allow_rc or version(tag)[3])]
    # Prefer a stable release when both channels have a compatible upgrade.
    candidates.sort(key=lambda entry: version(entry[0])[3], reverse=True)
    for tag, commit in candidates:
        if upstream_file(comparator["repo"], commit, "lean-toolchain") != f"{LEAN}:{tag}":
            continue
        if compare(comparator["repo"], comparator["commit"], commit) != "ahead":
            continue
        manifest = upstream_file(comparator["repo"], commit, "lake-manifest.json")
        packages = json.loads(manifest)["packages"] if manifest else []
        export_commit = next(
            (p["rev"] for p in packages if p["name"] == "lean4export"
             and p["type"] == "git" and p["url"].removesuffix(".git") == f"https://github.com/{exporter['repo']}"
             and COMMIT.fullmatch(p["rev"])),
            None,
        )
        if not export_commit or upstream_file(exporter["repo"], export_commit, "lean-toolchain") != f"{LEAN}:{tag}":
            continue
        asset = lean_asset(tag)
        if not asset:
            continue
        mathlib = github(f"{MATHLIB}/commits/{quote(f'refs/tags/{tag}', safe='')}", optional=True)
        if not mathlib or not COMMIT.fullmatch(mathlib["sha"]):
            continue
        if upstream_file(MATHLIB, mathlib["sha"], "lean-toolchain") != f"{LEAN}:{tag}":
            continue

        lock["lean"].update(asset)
        lock["mathlib_fixture"]["commit"] = mathlib["sha"]
        comparator["commit"] = commit
        exporter["commit"] = export_commit
        return f"Lean {tag}, comparator {commit[:12]}, lean4export {export_commit[:12]}, Mathlib {mathlib['sha'][:12]}"


def update_kernel(tool):
    for tag, commit in tags(tool["repo"]):
        if not version(tag)[3]:
            continue
        if commit == tool["commit"]:
            break
        # A manually pinned snapshot can be newer than the latest release.
        if compare(tool["repo"], tool["commit"], commit) == "ahead":
            tool["commit"] = commit
            return f"{tool['name']} {tag} ({commit[:12]})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=("lean", "nanoda_bin", "eink0rn"))
    parser.add_argument("--allow-rc", action="store_true", help="Consider Lean release candidates if no stable update is available.")
    parser.add_argument("--lock", type=Path, default=LOCK)
    args = parser.parse_args()
    lock = json.loads(args.lock.read_text())
    tools = {tool["name"]: tool for tool in lock["tools"]}
    if args.component == "lean":
        update = update_lean(lock, tools, args.allow_rc)
    else:
        update = update_kernel(tools[args.component])
    if update:
        args.lock.write_text(json.dumps(lock, indent=2, ensure_ascii=False) + "\n")
        print(f"Proposed {update}")
    else:
        print(f"No eligible update for {args.component}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, URLError, ValueError, KeyError) as exc:
        sys.exit(f"Could not update the toolchain lock: {exc}")
