#!/usr/bin/env python3
"""export.py <challenge|submission>: exports what a verdict needs from the compiled module."""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/opt/px")
import px  # noqa: E402


def search_path(ws):
    saved = ws / px.LAKE_SEARCH_PATH
    if not saved.is_file():
        return px.lean_path(json.loads((px.IN / "plan.own").read_text()), ws)

    # Lake resolved this path in compile. The dependency mounts keep their names.
    archive = px.OUT / "archive"
    paths = []
    for entry in saved.read_text().split(os.pathsep):
        path = Path(entry)
        paths.append(str(ws / path.relative_to(archive)) if path.is_relative_to(archive) else entry)
    return os.pathsep.join(paths)


def main(side):
    ws, module = px.TMP / "ws", px.job()[side]["params"]["module"]
    subprocess.run(["cp", "-r", "--no-preserve=mode", f"{px.IN}/compile.archive", str(ws)], check=True)
    px.source(side, ws)
    path = search_path(ws)
    targets = [t for t in (px.IN / "ask.targets").read_text().splitlines() if t]
    env = {"PATH": "/opt/lean/bin", "HOME": "/tmp", "LEAN_ABORT_ON_PANIC": "1", "LEAN_SYSROOT": "/opt/lean",
           "LEAN_PATH": path}
    # A declaration the module lacks is left out: comparator says then what is missing.
    while targets:
        with open(px.OUT / "export", "wb") as out:
            p = subprocess.run(["/opt/lean/bin/lean4export", module, "--", *targets], env=env, stdout=out,
                               stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            print(f"exported {(px.OUT / 'export').stat().st_size} bytes")
            return
        print(p.stderr[-5000:], flush=True)
        missing = [t for t in targets if f"Constant {t} not found in environment." in p.stderr]
        if not missing:
            px.fault(f"the export failed with {p.returncode}")
        targets = [t for t in targets if t not in missing]
    px.fault("nothing to export")


try:
    main(sys.argv[1])
except Exception as e:  # A fault of ours must not look like a failed build.
    px.fault(repr(e))
