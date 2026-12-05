"""Shared by the steps of the Lean verifier. Only the Python standard library."""
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

IN, OUT, TMP = Path("/in"), Path("/out"), Path("/tmp")
LAKE_SEARCH_PATH = Path(".lake/px-lean-path")
COMMIT = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
MODULE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
DECLARATION = re.compile(r"[A-Za-z_][A-Za-z0-9_'!?]*(\.[A-Za-z_][A-Za-z0-9_'!?]*)*")
URL = re.compile(r"^https://[a-z0-9.-]+(:443)?/[A-Za-z0-9._~%/-]+$")
# As in the contract: below an archive.
SUBDIR = re.compile(r"^[A-Za-z0-9_.@+-]+(/[A-Za-z0-9_.@+-]+)*$")
PACKAGE = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9_][A-Za-z0-9_.«»-]*$")
_MODULE_DIR = Path(__file__).resolve().parent
if _MODULE_DIR == Path("/opt/px"):
    TOOLCHAIN = (_MODULE_DIR / "lean-version").read_text().strip()
else:
    TOOLCHAIN = json.loads((_MODULE_DIR.parent / "toolchain/toolchain.lock").read_text())["lean"]["version"]
LEAN4 = "leanprover/lean4:"
AXIOMS = ["propext", "Quot.sound", "Classical.choice"]


def lean_version(text):
    """The Lean version a `lean-toolchain` names, written one way (`v4.34.0-rc2`), or None for none.
    Versions compare exactly; only how they are written is evened out: the `leanprover/lean4:`
    prefix, and a missing `v`."""
    version = (text or "").strip()
    if version.startswith(LEAN4):
        version = version[len(LEAN4):]
    if version[:1].isdigit():
        version = "v" + version
    return version[:100] or None


class Bad(Exception):
    """The package breaks a rule."""


def allowed(constructive):
    """The axioms a proof may use: all of AXIOMS, or without Classical.choice for a constructive
    challenge (#45). propext and Quot.sound always: Lean's own library rests on them."""
    if constructive is None or constructive is False:
        return AXIOMS
    if constructive is True:
        return [a for a in AXIOMS if a != "Classical.choice"]
    raise Bad("the parameter constructive is true or false")


def answer_holes(value, theorem):
    if value is None:
        return []
    if not isinstance(value, str) or not value or len(value) > 2000:
        raise Bad("answer holes must be a comma-separated list of declaration names")
    names = [name.strip() for name in value.split(",")]
    if any(len(name) > 200 or not DECLARATION.fullmatch(name) for name in names):
        raise Bad("each answer hole must be a dotted Lean declaration name")
    if theorem in names or len(set(names)) != len(names):
        raise Bad("answer holes must be distinct from each other and the theorem")
    return names


def comparison_config(params, solution_module, solution_export):
    theorem = params["theorem"]
    return {
        "challenge_module": params["module"],
        "solution_module": solution_module,
        "theorem_names": [theorem],
        "definition_names": answer_holes(params.get("holes"), theorem),
        "permitted_axioms": allowed(params.get("constructive")),
        "challenge_export": "/in/job.challenge_export",
        "solution_export": solution_export,
    }


def job():
    return json.loads((IN / "job.json").read_text())


def verdict(status, reason, message=""):
    # executor/src/job.rs reads at most 64 KiB, including JSON escaping.
    message = message[:15000]

    def encode(preview):
        return json.dumps({"status": status, "reason": reason, "message": preview},
                          ensure_ascii=False).encode("utf-8", errors="backslashreplace")

    encoded = encode(message)
    if len(encoded) > 64 * 1024:
        low, high = 0, len(message)
        while low < high:
            mid = (low + high + 1) // 2
            if len(encode(message[:mid] + "…")) <= 64 * 1024:
                low = mid
            else:
                high = mid - 1
        encoded = encode(message[:low] + "…")
    (OUT / "verdict.json").write_bytes(encoded)


def git(*args, cwd=None, text=True):
    env = {
        "PATH": os.environ["PATH"],
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ATTR_NOSYSTEM": "1",
    }
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, env=env, check=True,
                          stdout=subprocess.PIPE, text=text).stdout


def clone(bundle, commit, to):
    """The commit of a bundle, without a working tree."""
    if not COMMIT.match(commit):
        raise Bad("not a commit")
    git("init", "-q", "--object-format=" + ("sha256" if len(commit) == 64 else "sha1"), str(to))
    # A bundle has no history.
    (Path(to) / ".git" / "shallow").write_text(commit + "\n")
    git("fetch", "-q", "--no-tags", str(bundle), "+refs/*:refs/px/*", cwd=to)
    git("cat-file", "-e", commit + "^{commit}", cwd=to)


# What Lake would take for its own work. (`.trace` isn't one: ProofWidgets commits a trace of its scripts.)
COMPILED = re.compile(r"(^|/)\.lake(/|$)|\.(olean|ilean|ir)(\.[a-z]+)?$")


def unpack(bundle, commit, to):
    """The files of a commit, byte for byte, without git's and without anything compiled."""
    clone(bundle, commit, to)
    # Over the repository's own attributes, which could change what is checked out.
    (Path(to) / ".git" / "info").mkdir(exist_ok=True)
    (Path(to) / ".git" / "info" / "attributes").write_text("* -text -ident -filter -working-tree-encoding !eol\n")
    git("checkout", "-q", "--detach", commit, cwd=to)
    subprocess.run(["rm", "-rf", str(to / ".git")], check=True)
    for path in sorted(to.rglob("*")):
        if COMPILED.search(str(path.relative_to(to))):
            subprocess.run(["rm", "-rf", "--", str(path)], check=True)


def show(repo, commit, path, limit=5_000_000):
    """A file of a commit: regular, and not through a link. None when there is none."""
    entry = git("ls-tree", commit, "--", path, cwd=repo).split()
    if not entry:
        return None
    if entry[0] not in ("100644", "100755"):
        raise Bad(path + " is not a regular file")
    if int(git("cat-file", "-s", entry[2], cwd=repo)) > limit:
        raise Bad(path + " is too large")
    return git("cat-file", "blob", entry[2], cwd=repo, text=False).decode("utf-8", "replace")


def plain_dir(path):
    """A path below a package, or ''."""
    path = path or ""
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not isinstance(path, str) or path.startswith("/") or ".." in parts or len(path) > 200 or not path.isprintable():
        raise Bad("not a directory of the package: " + repr(path)[:200])
    return "/".join(parts)


def packages(text):
    """The dependencies in a lake-manifest.json: [{name, url, commit, subDir, configFile, manifestFile, inherited}]."""
    try:
        manifest = json.loads(text)
        entries = manifest.get("packages") or []
        if not isinstance(entries, list) or len(entries) > 100:
            raise Bad("lake-manifest.json lists too many packages")
        found = []
        for e in entries:
            name = e.get("name")
            if not isinstance(name, str) or not PACKAGE.match(name) or len(name) > 100:
                raise Bad("lake-manifest.json has a package with the name " + repr(name)[:200])
            if e.get("type") != "git":
                raise Bad(f"the dependency {name} isn't a git repository")
            url, rev = e.get("url"), e.get("rev")
            if not isinstance(url, str) or len(url) > 400 or not URL.match(url):
                raise Bad(f"the dependency {name} has no https address")
            if not isinstance(rev, str) or not COMMIT.match(rev):
                raise Bad(f"the dependency {name} isn't pinned to a commit")
            found.append({
                "name": name, "url": url, "commit": rev,
                "subDir": plain_dir(e.get("subDir")),
                "configFile": plain_dir(e.get("configFile")) or "lakefile",
                "manifestFile": plain_dir(e.get("manifestFile")) or "lake-manifest.json",
                "inherited": bool(e.get("inherited")),
            })
    except (ValueError, AttributeError, TypeError, RecursionError) as e:
        raise Bad("lake-manifest.json can't be read: " + str(e)[:300])
    if len({p["name"] for p in found}) != len(found):
        raise Bad("lake-manifest.json lists a package twice")
    return found


def overrides(entries, to):
    """What tells Lake where the packages are: [(package, directory)]. It finds them by name; a scope is only for its registry."""
    text = {"schemaVersion": "1.2.0", "packages": [
        {"type": "path", "dir": str(d), "name": p["name"], "scope": "", "inherited": p["inherited"],
         "configFile": p["configFile"], "manifestFile": p["manifestFile"]} for p, d in entries]}
    to.write_text(json.dumps(text))


def ensure_manifest(package_dir, manifest_file="lake-manifest.json"):
    """Without a manifest Lake would look for dependencies itself."""
    path = package_dir / manifest_file
    if not path.exists():
        path.write_text(json.dumps({"version": "1.2.0", "packagesDir": ".lake/packages", "packages": []}))


def lake_env():
    return {"PATH": "/opt/lean/bin:/usr/bin:/bin", "HOME": "/tmp", "LEAN_ABORT_ON_PANIC": "1", "LANG": "C.UTF-8"}


def run(command, **kw):
    """Output goes to the log."""
    print("+", " ".join(command)[:500], flush=True)
    return subprocess.run(command, env=lake_env(), stderr=subprocess.STDOUT if "stdout" not in kw else None, **kw).returncode


def source(side, to):
    """The package of a side, beside what is already in the directory. An archive has no links."""
    unpack(IN / f"job.{side}", job()[side]["commit"], TMP / "source")
    to.mkdir(exist_ok=True)
    subprocess.run(["cp", "-rPn", f"{TMP}/source/.", str(to)], check=True)


def deps():
    """The option that tells Lake where the dependencies are."""
    packages = json.loads((IN / "plan.packages").read_text())
    # Several names of one package share its archive (`item`).
    overrides([({**p, "inherited": False}, IN / f"deps-{p.get('item', i)}.archive" / p["subDir"]) for i, p in enumerate(packages)],
              TMP / "overrides.json")
    return f"--packages={TMP}/overrides.json"


def lean_path(own, ws, *, root_lib=None):
    """Lake's workspace search order with library directories rebased onto the mounted archives."""
    def relative(path):
        if not isinstance(path, str) or any(c in path for c in (os.pathsep, "\0")) or os.path.isabs(path):
            raise Bad("a search directory must be relative and usable in LEAN_PATH")
        return Path(path)

    entries = own.get("leanPath") if isinstance(own, dict) else None
    if not isinstance(entries, list):
        raise Bad("no search path")
    packages = {p["name"]: (p.get("item", i), p.get("subDir", ""))
                for i, p in enumerate(json.loads((IN / "plan.packages").read_text()))}
    found, roots = [], 0
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 2:
            raise Bad("not a search path entry")
        name, lib = entry
        if name is None:
            if root_lib is not None and lib != root_lib:
                raise Bad("the package's modules go elsewhere")
            roots += 1
            archive, sub = ws, Path()
        elif isinstance(name, str) and name in packages:
            item, sub = packages[name]
            if type(item) is not int or item < 0:
                raise Bad("invalid dependency archive index")
            archive, sub = IN / f"deps-{item}.archive", relative(sub)
        else:
            raise Bad(f"no archive for {str(name)[:200]!r}")
        # A nested package can place its build directory beside the package, within the archive.
        directory = sub / relative(lib)
        if os.path.normpath(directory).split(os.sep, 1)[0] == "..":
            raise Bad("a search directory is outside its archive")
        found.append(archive / directory)
    if roots != 1:
        raise Bad("expected one search directory for the root package")
    return os.pathsep.join(map(str, found))


def again():
    """Keep what is there, and go on in another run."""
    sys.exit(75)


class Saving:
    """Whether the platform said to stop, as the quota is nearly used up. What runs at that moment is killed."""
    asked, child = False, None


def _save(*_):
    Saving.asked = True
    if Saving.child:
        try:
            os.killpg(Saving.child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def clean(package):
    """Lake's own, of this workspace only."""
    subprocess.run(["rm", "-rf", str(package / ".lake" / "config")], check=True)


def build(command, package, can_save=True):
    """Lake, in a package whose directory is an archive. When it is told to stop, it saves what is there instead."""
    if not can_save:
        return run(command, cwd=package)
    return run_saving(command, package, writes_modules=True)


def run_saving(command, package, *, stdout=None, writes_modules=False):
    """Run a command in the archive and keep completed work if the quota runs low."""
    signal.signal(signal.SIGTERM, _save)
    code = None
    if not Saving.asked:
        print("+", " ".join(command)[:500], flush=True)
        stderr = subprocess.STDOUT if stdout is None else None
        with subprocess.Popen(command, env=lake_env(), stdout=stdout, stderr=stderr, start_new_session=True, cwd=package) as p:
            Saving.child = p
            if Saving.asked:
                _save()
            code = p.wait()
            Saving.child = None
    if Saving.asked:
        if writes_modules and code != 0:
            drop_unfinished(package)
        clean(package)
        print("told to save what is there", flush=True)
        again()
    return code


def drop_unfinished(package):
    """What may have been killed while it was written. Lake writes a module's trace last, and files of an archive stay for good."""
    for kind in ("lib", "ir"):
        for path in (package / ".lake" / "build" / kind).rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            stem = path.name.split(".")[0]
            relative = path.parent.relative_to(package / ".lake" / "build" / kind)
            relative = relative.relative_to("lean") if kind == "lib" and relative.parts[:1] == ("lean",) else relative
            if not finished(package / ".lake" / "build" / "lib" / "lean" / relative / f"{stem}.trace"):
                path.unlink()


def finished(trace):
    try:
        json.loads(trace.read_text())
        return True
    except (OSError, ValueError):
        return False


def fault(message):
    """Neither the submission's fault nor a verdict: the run couldn't finish."""
    print(message, flush=True)
    sys.exit(126)
