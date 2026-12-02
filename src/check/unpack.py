#!/usr/bin/env python3
"""unpack.py: the export a submitter uploaded (/in/job.export, zstd), unpacked to /out/export for the checks
that judge it as they judge one built from the commit. The file is hostile bytes, written by whoever submits.
Nothing of it runs: zstd decompresses it with a memory limit (the window the platform allows, --long=30), the
node limits what is written to the output's maxBytes, and each line must be one JSON object, as lean4export
writes them, so that the checks only parse what looks like an export.

A file that can't be read is `decline` (`export_unreadable`, `export_invalid`): the submission couldn't be
judged, which is not proof that it is wrong."""
import json
import subprocess
import sys

sys.path.insert(0, "/opt/px")
import px  # noqa: E402

UPLOAD = px.IN / "job.export"
EXPORT = px.OUT / "export"
# The platform refuses a zstd file whose first frame asks for more (MAX_ZSTD_WINDOW_BYTES); later frames, here.
MEMORY = "--memory=1024MB"
# Longer lines than lean4export writes for any real proof: the checks would need too much memory for them anyway.
MAX_LINE = 256 * 1024 * 1024


def unpack():
    with open(EXPORT, "wb") as out:
        p = subprocess.run(["zstd", "-d", "-q", MEMORY, "-c", str(UPLOAD)], stdout=out, stderr=subprocess.PIPE,
                           cwd="/tmp", env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"})
    err = p.stderr.decode("utf-8", "replace")[-2000:]
    print(err, f"zstd exit {p.returncode}", sep="\n", flush=True)
    # A truncated or corrupt file ends with an error, never as if it were complete: its exit status counts.
    if p.returncode != 0:
        return f"zstd could not decompress it (exit {p.returncode}): {err.strip()[:500]}"
    return None


def lines_are_objects():
    count = 0
    with open(EXPORT, "rb") as f:
        while True:
            line = f.readline(MAX_LINE + 1)
            if not line:
                break
            count += 1
            if len(line) > MAX_LINE:
                return f"line {count} is longer than {MAX_LINE} bytes"
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except ValueError:
                return f"line {count} isn't JSON"
            if not isinstance(value, dict):
                return f"line {count} isn't a JSON object"
    if count == 0:
        return "it is empty"
    print(f"{count} lines, {EXPORT.stat().st_size} bytes", flush=True)
    return None


def decline(reason, message):
    # Without the output, no check reads half a file: a kernel's rejection of it would outweigh this decline.
    EXPORT.unlink(missing_ok=True)
    px.verdict("decline", reason, message)


def main():
    problem = unpack()
    if problem:
        return decline("export_unreadable", f"The uploaded export can't be read: {problem}.")
    problem = lines_are_objects()
    if problem:
        return decline("export_invalid", f"The uploaded export isn't one from lean4export: {problem}.")
    px.verdict("accept", "ok")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # Ours, never the submitter's.
        px.fault(repr(e))
