#!/usr/bin/env python3
"""compile.py <challenge|submission>: compiles the module on the archives of its
dependencies. The package's own directory is an archive, so a run that had to
stop goes on later. Exits with 1 when the package itself doesn't compile, with
126 for anything else, also when it is made for another Lean: that was never
judged (pen-test BL-6, issue #45).

It calls `lean` for the package's own modules itself, as Lake would (#22): Lake
would first check that each of the dependencies' modules is up to date, more than
8,000 for Mathlib, which the archives' keys already say. How Lake would call it
comes from the plan step (`plan.own`), which is untrusted like this step: what it
says is checked, and whatever Lake would do beyond calling `lean` (plugins,
precompiled modules, extra targets), or anything odd, is left to
`lake build`, as before."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, "/opt/px")
import px  # noqa: E402

LIB, IR = ".lake/build/lib/lean", ".lake/build/ir"
MAX_MODULES = 1000
LEAN = "/opt/lean/bin/lean"
MODULE_ARTIFACTS = ("olean.server", "olean.private", "ir.sig", "ir")


class Lake(Exception):
    """Calling `lean` directly might not do what Lake does: Lake compiles the package."""


def relative(path):
    """A path below the package, in plain parts."""
    if not isinstance(path, str) or len(path) > 1000 or not path.isascii() or not px.SUBDIR.match(path) \
            or any(p in (".", "..") for p in path.split("/")):
        raise Lake(f"not a path in the package: {str(path)[:200]!r}")
    return path


def regular(ws, path):
    """A file of the package, not through a link."""
    at = ws
    for part in relative(path).split("/"):
        at = at / part
        if at.is_symlink():
            raise Lake(f"{path} is reached through a link")
    if not at.is_file():
        raise Lake(f"{path} is not a file")
    return at


def scalar(v):
    return isinstance(v, (str, bool, int, float)) and not (isinstance(v, str) and len(v) > 1000)


def modules_of(own, ws):
    """The package's modules to compile, each after those it imports: [{name, src, olean, …, imports}]."""
    if not isinstance(own, dict):
        raise Lake("no plan")
    if own.get("lake"):
        raise Lake("; ".join(str(r)[:200] for r in own["lake"][:5]) if isinstance(own["lake"], list) else "the plan says so")
    found = own.get("modules")
    if not isinstance(found, list) or not 0 < len(found) <= MAX_MODULES:
        raise Lake("no modules, or too many")
    by_name = {}
    for m in found:
        if not isinstance(m, dict):
            raise Lake("not a module")
        name = m.get("name")
        if not isinstance(name, str) or len(name) > 500 or not px.MODULE.match(name):
            raise Lake(f"a module named {str(name)[:200]!r}")
        if name in by_name:
            raise Lake(f"{name} twice")
        path = name.replace(".", "/")
        # Where Lake puts its files, as dep.py and drop_unfinished expect them.
        where = {"olean": f"{LIB}/{path}.olean", "ilean": f"{LIB}/{path}.ilean", "trace": f"{LIB}/{path}.trace",
                 "c": f"{IR}/{path}.c", "setup": f"{IR}/{path}.setup.json"}
        if any(m.get(k) != v for k, v in where.items()):
            raise Lake(f"{name} is compiled to another place")
        src = relative(m.get("src"))
        if src != f"{path}.lean" and not src.endswith(f"/{path}.lean"):
            raise Lake(f"{name} is read from {src[:200]}")
        regular(ws, src)
        args, options, package, imports = m.get("args"), m.get("options"), m.get("package"), m.get("imports")
        is_module = m.get("isModule", False)
        if not isinstance(is_module, bool):
            raise Lake(f"the module flag of {name}")
        if not isinstance(args, list) or len(args) > 100 or not all(isinstance(a, str) and len(a) < 1000 and "\0" not in a for a in args):
            raise Lake(f"the arguments for {name}")
        if not isinstance(options, dict) or len(options) > 100 or not all(isinstance(k, str) and scalar(v) for k, v in options.items()):
            raise Lake(f"the options of {name}")
        if package is not None and not (isinstance(package, str) and len(package) < 200):
            raise Lake(f"the package of {name}")
        if not isinstance(imports, list) or not all(isinstance(i, str) for i in imports):
            raise Lake(f"the imports of {name}")
        by_name[name] = {**where, "name": name, "src": src, "args": args, "options": options, "package": package,
                         "isModule": is_module, "imports": sorted(set(imports))}
    order, placed = [], set()

    def add(name, path=()):
        if name in placed:
            return
        if name in path or name not in by_name:
            raise Lake(f"{name} imports itself, or a module the plan lacks")
        for i in by_name[name]["imports"]:
            add(i, path + (name,))
        placed.add(name)
        order.append(by_name[name])

    for name in sorted(by_name):
        add(name)
    return order


def outputs(ws, m):
    files = [ws / m[k] for k in ("olean", "ilean", "c")]
    if m["isModule"]:
        files.extend(files[0].with_suffix(f".{ext}") for ext in MODULE_ARTIFACTS)
    return files


def done(ws, m):
    return px.finished(ws / m["trace"]) and all(p.is_file() for p in outputs(ws, m))


def clear(ws, m):
    """What a module that wasn't finished left, as Lake clears before it compiles."""
    for path in [ws / m["trace"], ws / m["setup"], *outputs(ws, m)]:
        path.unlink(missing_ok=True)


def jobs():
    """As many at a time as the CPUs it may use."""
    try:
        quota, period = open("/sys/fs/cgroup/cpu.max").read().split()
        if quota != "max":
            return max(1, min(os.cpu_count() or 1, -(-int(quota) // int(period))))
    except (OSError, ValueError):
        pass
    return max(1, len(os.sched_getaffinity(0)))


def report(log, src):
    """Lean's messages (`--json`), for the log; and whether one of them is an error, which Lake counts as failing too."""
    failed = False
    for line in log.splitlines():
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict) or "severity" not in msg:
                raise ValueError
        except ValueError:
            if line.strip():
                print(line[:5000])
            continue
        failed |= msg.get("severity") == "error"
        pos = msg.get("pos") if isinstance(msg.get("pos"), dict) else {}
        print(f"{msg.get('severity')}: {src}:{pos.get('line')}:{pos.get('column')}: {str(msg.get('data'))[:5000]}")
    return failed


def direct(ws, modules, path):
    """Run `lean` for each unfinished module once its imports are ready."""
    env = {**px.lake_env(), "LEAN_PATH": path}
    finished = {m["name"] for m in modules if done(ws, m)}
    for m in modules:
        if m["name"] not in finished:
            clear(ws, m)
    left = [m for m in modules if m["name"] not in finished]
    running, failure, at_once = {}, 0, jobs()

    def kill():
        for p, *_ in running.values():
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def save(*_):
        px.Saving.asked = True
        kill()
    signal.signal(signal.SIGTERM, save)
    print(f"{len(finished)} of {len(modules)} modules compiled before; calling lean for the others", flush=True)
    while left or running:
        while left and not failure and not px.Saving.asked and len(running) < at_once:
            m = next((m for m in left if set(m["imports"]) <= finished), None)
            if m is None:
                break
            left.remove(m)
            for k in ("olean", "c", "setup"):
                (ws / m[k]).parent.mkdir(parents=True, exist_ok=True)
            # Lean can find the complete olean and IR parts through LEAN_PATH.
            setup = {"name": m["name"], "package": m["package"], "isModule": m["isModule"], "importArts": {},
                     "dynlibs": [], "plugins": [], "options": m["options"]}
            (ws / m["setup"]).write_text(json.dumps(setup, indent=2))
            command = [LEAN, *m["args"], str(ws / m["src"]), "-o", str(ws / m["olean"]), "-i", str(ws / m["ilean"]),
                       "-c", str(ws / m["c"]), "--setup", str(ws / m["setup"]), "--json"]
            print("+", " ".join(command)[:500], flush=True)
            # To a file: a pipe nobody reads while it waits could fill up.
            log = open(px.TMP / f"lean-{m['name']}.log", "w+")
            p = subprocess.Popen(command, cwd=ws, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            running[p.pid] = (p, m, log, time.monotonic())
            if px.Saving.asked:
                kill()
        if not running:
            break
        # Also when it is told to save: what it killed is waited for before its files are cleared.
        pid, status = os.wait()
        if pid not in running:
            continue
        p, m, log, started = running.pop(pid)
        p.returncode = os.waitstatus_to_exitcode(status)
        log.seek(0)
        errors = report(log.read(), m["src"])
        log.close()
        if failure or px.Saving.asked:
            clear(ws, m)
        elif p.returncode or errors:
            # As Lake: a module that doesn't compile fails the build. The others are of no use then.
            print(f"✖ {m['name']}: lean exited with {p.returncode}", flush=True)
            clear(ws, m)
            failure = 1
            kill()
        elif m["isModule"] and not all(p.is_file() for p in outputs(ws, m)):
            print(f"Lean did not produce all artifacts for {m['name']}", flush=True)
            clear(ws, m)
            failure = 126
            kill()
        else:
            # Last, as Lake writes it: a module without it is unfinished (px.drop_unfinished).
            (ws / m["trace"]).write_text(json.dumps({"compiledBy": "lean", "module": m["name"]}))
            finished.add(m["name"])
            print(f"✔ Built {m['name']} ({time.monotonic() - started:.1f}s)", flush=True)
    if px.Saving.asked:
        for m in modules:
            if m["name"] not in finished:
                clear(ws, m)
        px.clean(ws)
        print("told to save what is there", flush=True)
        px.again()
    return failure or int(bool(left))


def main(side):
    ws, module = px.OUT / "archive", px.job()[side]["params"]["module"]
    px.source(side, ws)
    try:
        own = json.loads((px.IN / "plan.own").read_text())
        modules, path = modules_of(own, ws), px.lean_path(own, ws, root_lib=LIB)
        if module not in {m["name"] for m in modules}:
            raise Lake(f"the plan lacks {module}")
    except (Lake, px.Bad, OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        print(f"Lake compiles the package: {str(e)[:500]}", flush=True)
        overrides = px.deps()
        code = px.build(["lake", "build", "--no-cache", overrides, f"+{module}"], ws)
        if not code:
            # A Lake configuration can depend on the directory in which it was loaded.
            with tempfile.TemporaryFile(mode="w+t", dir=px.TMP) as path_output:
                if px.run_saving(["lake", overrides, "env", "/usr/bin/printenv", "LEAN_PATH"], ws, stdout=path_output):
                    px.fault("Lake could not resolve the search path")
                path_output.seek(0)
                search = path_output.read().rstrip("\n")
            saved_path = ws / px.LAKE_SEARCH_PATH
            saved_path.parent.mkdir(exist_ok=True)
            saved_path.write_text(search)
    else:
        code = direct(ws, modules, path)
        if code == 126:
            sys.exit(code)
        (ws / px.LAKE_SEARCH_PATH).unlink(missing_ok=True)
    if code:
        # Only its own code is its fault.
        for i, p in enumerate(json.loads((px.IN / "plan.packages").read_text())):
            for path in p["wants"]:
                if path != "unlisted" and not (px.IN / f"deps-{p.get('item', i)}.archive" / path).exists():
                    px.fault(f"the dependency {p['name']} lacks {path}")
        toolchain = ws / "lean-toolchain"
        version = px.lean_version(toolchain.read_text(errors="replace")[:1000]
                                  if toolchain.is_file() and not toolchain.is_symlink() else None)
        if version and version != px.TOOLCHAIN:
            px.fault(f"the module doesn't compile, and the {side} is made for Lean {version}, this verifier is Lean {px.TOOLCHAIN}")
        print("the module doesn't compile")
        sys.exit(1)
    px.clean(ws)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as e:  # A fault of ours must not look like a failed build.
        px.fault(repr(e))
