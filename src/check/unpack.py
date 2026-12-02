#!/usr/bin/env python3
"""unpack.py: an export its submitter built and uploaded (proofexchange.org#33), made ready for the checks.

The upload is untrusted bytes, as `build.export` of a repository's own build is. This step only makes sure it is
whole and of our exporter: zstd with a window and a size we allow, every line a JSON object, and the first line
the same exporter, Lean and format as ours (`/opt/px/init.export`, made by this toolchain). What it says is
judged by the same checks as a build's export. Nothing here can reject: a file that isn't whole or isn't ours
says nothing about the proof, so it ends as `couldnt_finish`."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/opt/px")
import px  # noqa: E402

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
# As much as `build.export` may be: the checks' groups are sized for it.
MAX_BYTES = 2_000_000_000
# At most a 2^30 window (`zstd --long=30`), which is 1 GiB of memory to decompress.
WINDOW = "--memory=1024MB"
CHUNK = 1 << 20
# A line of an export is one declaration, name, level or expression; Mathlib's longest are a few MB.
MAX_LINE = 64_000_000
PATH = "/usr/bin:/bin"


class Unfit(Exception):
    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def meta(line):
    """The first line's `meta`, or None."""
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value.get("meta") if isinstance(value, dict) and isinstance(value.get("meta"), dict) else None


def ours(init):
    with open(init, "rb") as f:
        return meta(f.readline())


def describe(m):
    try:
        return f"lean4export {m['exporter']['version']}, Lean {m['lean']['version']}, format {m['format']['version']}"
    except (KeyError, TypeError):
        return json.dumps(m)[:300]


def unpack(src, dst, init, max_bytes=MAX_BYTES):
    """Decompresses src into dst. Raises Unfit for a file that can't be judged."""
    with open(src, "rb") as f:
        if f.read(4) != ZSTD_MAGIC:
            raise Unfit("export_unreadable", "The upload isn't a zstd file. Compress the export with `zstd`.")
    want = ours(init)
    if want is None:
        px.fault("our own export has no meta line")
    p = subprocess.Popen(["zstd", "-d", "-c", "-q", "--no-progress", WINDOW, str(src)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={"PATH": PATH})
    total, first, rest, lines = 0, True, b"", 0
    try:
        with open(dst, "wb") as out:
            while chunk := p.stdout.read(CHUNK):
                total += len(chunk)
                if total > max_bytes:
                    raise Unfit("export_too_large", f"The export is larger than {max_bytes:,} bytes once decompressed.")
                out.write(chunk)
                parts = (rest + chunk).split(b"\n")
                rest = parts.pop()
                if len(rest) > MAX_LINE:
                    raise Unfit("export_malformed", f"A line of the export is longer than {MAX_LINE:,} bytes.")
                for line in parts:
                    lines += 1
                    if first:
                        first = False
                        got = meta(line)
                        if got != want:
                            have = describe(got) if got else "no meta line"
                            raise Unfit("export_version", f"The export must be made by {describe(want)}, the "
                                        f"versions this verifier pins; this one has {have}.")
                        continue
                    check_line(line, lines)
        err = p.stderr.read().decode("utf-8", "replace")
    except BaseException:
        p.kill()
        raise
    finally:
        p.stdout.close()
        p.stderr.close()
        p.wait()
    if p.returncode != 0:
        # Truncated, corrupt, a checksum that doesn't match, or a window larger than we allow.
        raise Unfit("export_unreadable", f"The upload can't be decompressed (zstd exit {p.returncode}): {err.strip()[-1000:]}")
    if rest:
        raise Unfit("export_malformed", "The export doesn't end with a newline, so it may be cut off.")
    if first:
        raise Unfit("export_malformed", "The export is empty.")
    return total


def check_line(line, n):
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        raise Unfit("export_malformed", f"Line {n:,} of the export isn't JSON.")
    if not isinstance(value, dict):
        raise Unfit("export_malformed", f"Line {n:,} of the export isn't a JSON object.")


def config(challenge):
    """What comparator compares, as `ask.config` is for a repository. The solution's module doesn't matter for an
    export: comparator only reads it when it builds the solution itself."""
    params = challenge["params"]
    try:
        axioms = px.allowed(params.get("constructive"))
    except px.Bad as e:
        # The challenge was checked with it, so this is ours, never the submitter's.
        px.fault(f"the challenge's parameters can't be read: {e}")
    return {"challenge_module": params["module"], "solution_module": "Submission", "theorem_names": [params["theorem"]],
            "permitted_axioms": axioms, "challenge_export": "/in/job.challenge_export",
            "solution_export": "/in/unpack.export"}


def main():
    (px.OUT / "config").write_text(json.dumps(config(px.job()["challenge"])))
    try:
        total = unpack(px.IN / "job.export", px.OUT / "export", Path("/opt/px/init.export"))
    except Unfit as e:
        (px.OUT / "export").unlink(missing_ok=True)
        return px.verdict("decline", e.reason, str(e))
    print(f"unpacked {total} bytes", flush=True)
    px.verdict("accept", "ok")


if __name__ == "__main__":
    main()
