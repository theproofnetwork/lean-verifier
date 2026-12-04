#!/usr/bin/env python3
"""compile.py calls `lean` itself on what the plan step (untrusted) says (#22): the order, and what makes it
leave the package to Lake instead."""
import json
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # px.py
sys.path.insert(0, str(HERE.parent / "build"))
import compile  # noqa: E402

LIB, IR = ".lake/build/lib/lean", ".lake/build/ir"


def module(name, imports=(), src=None, **more):
    path = name.replace(".", "/")
    return {"name": name, "src": src or f"{path}.lean", "olean": f"{LIB}/{path}.olean", "ilean": f"{LIB}/{path}.ilean",
            "c": f"{IR}/{path}.c", "setup": f"{IR}/{path}.setup.json", "trace": f"{LIB}/{path}.trace",
            "args": [], "options": {}, "package": "Sub", "imports": list(imports), **more}


class Plan(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.ws = Path(d.name)

    def files(self, *names):
        for n in names:
            (self.ws / n).parent.mkdir(parents=True, exist_ok=True)
            (self.ws / n).write_text("")

    def order(self, *modules, **more):
        return [m["name"] for m in compile.modules_of({"modules": list(modules), **more}, self.ws)]

    def refused(self, *modules, **more):
        with self.assertRaises(compile.Lake):
            self.order(*modules, **more)

    def test_each_module_comes_after_those_it_imports(self):
        self.files("Sub.lean", "Sub/A.lean", "Sub/B.lean", "Sub/C.lean")
        got = self.order(module("Sub", ["Sub.B", "Sub.C"]), module("Sub.C", ["Sub.A"]), module("Sub.B", ["Sub.C", "Sub.A"]), module("Sub.A"))
        self.assertEqual(got, ["Sub.A", "Sub.C", "Sub.B", "Sub"])

    def test_a_source_directory_is_fine(self):
        self.files("src/Sub.lean")
        self.assertEqual(self.order(module("Sub", src="src/Sub.lean")), ["Sub"])

    def test_a_bad_module_name_is_left_to_lake(self):
        for name in ("../x", "a/b", ".x", "Sub.«a b»", "Sub..A", "", "-x", "a b", 1, None):
            self.refused(module("Sub") | {"name": name})

    def test_files_elsewhere_are_left_to_lake(self):
        self.files("Sub.lean", "Other.lean")
        for k, v in (("olean", "build/Sub.olean"), ("ilean", f"{LIB}/../Sub.ilean"), ("c", "/tmp/Sub.c"),
                     ("setup", f"{IR}/x.json"), ("trace", None), ("src", "Other.lean"), ("src", "/abs/Sub.lean"),
                     ("src", "../Sub.lean"), ("src", "./Sub.lean"), ("src", "a//Sub.lean")):
            self.refused(module("Sub") | {k: v})

    def test_a_source_reached_through_a_link_is_left_to_lake(self):
        self.files("real/Sub.lean")
        (self.ws / "Sub.lean").symlink_to("/etc/passwd")
        (self.ws / "link").symlink_to(self.ws / "real")
        self.refused(module("Sub"))
        self.refused(module("Sub", src="link/Sub.lean"))
        # Nor one that isn't there.
        self.refused(module("Sub", src="none/Sub.lean"))

    def test_an_import_the_plan_lacks_or_a_circle_is_left_to_lake(self):
        self.files("Sub.lean", "Sub/A.lean")
        self.refused(module("Sub", ["Sub.Missing"]))
        self.refused(module("Sub", ["Sub.A"]), module("Sub.A", ["Sub"]))
        self.refused(module("Sub", ["Sub"]))

    def test_what_lake_does_beyond_lean_is_left_to_it(self):
        self.files("Sub.lean")
        self.refused(module("Sub", isModule=True), lake=["Sub is precompiled"])
        for plan in (None, [], "x", {"modules": []}, {"modules": "x"}, {"modules": [module("Sub")] * 2},
                     {"modules": [module("Sub")] * (compile.MAX_MODULES + 1)}):
            with self.assertRaises(compile.Lake):
                compile.modules_of(plan, self.ws)

    def test_arguments_and_options_must_be_plain(self):
        self.files("Sub.lean")
        for k, v in (("args", "-Dx=1"), ("args", [1]), ("args", ["a\0b"]), ("options", []), ("options", {"x": {"y": 1}}),
                     ("options", {"x": [1]}), ("package", 1), ("imports", "Sub.A"), ("imports", [1]), ("isModule", "true")):
            self.refused(module("Sub") | {k: v})
        got = compile.modules_of({"modules": [module("Sub", args=["-DmaxHeartbeats=1"], options={"autoImplicit": False})]}, self.ws)
        self.assertEqual((got[0]["args"], got[0]["options"]), (["-DmaxHeartbeats=1"], {"autoImplicit": False}))

    def test_module_resume_requires_all_parts_and_cleanup_removes_them(self):
        self.files("Sub.lean")
        mod, = compile.modules_of({"modules": [module("Sub", isModule=True)]}, self.ws)
        artifacts = compile.outputs(self.ws, mod)
        self.assertEqual({p.name for p in artifacts},
                         {"Sub.olean", "Sub.olean.server", "Sub.olean.private", "Sub.ilean", "Sub.ir", "Sub.ir.sig", "Sub.c"})
        self.files(mod["trace"], mod["setup"], *(str(p.relative_to(self.ws)) for p in artifacts))
        (self.ws / mod["trace"]).write_text("{}")
        self.assertTrue(compile.done(self.ws, mod))
        for path in artifacts:
            path.unlink()
            self.assertFalse(compile.done(self.ws, mod))
            path.touch()
        compile.clear(self.ws, mod)
        self.assertFalse(any(p.exists() for p in [*artifacts, self.ws / mod["trace"], self.ws / mod["setup"]]))


class LeanPath(unittest.TestCase):
    def path(self, entries, packages, root_lib=LIB):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "plan.packages").write_text(json.dumps(packages))
            old, compile.px.IN = compile.px.IN, Path(d)
            try:
                return compile.px.lean_path({"leanPath": entries}, Path("/out/archive"), root_lib=root_lib).replace(d, "/in")
            finally:
                compile.px.IN = old

    def test_in_lakes_order_with_the_archives(self):
        packages = [{"name": "Low", "subDir": "", "item": 0}, {"name": "High", "subDir": "a/b", "item": 1},
                    {"name": "Alias", "subDir": "", "item": 0}]
        got = self.path([["High", LIB], ["Alias", LIB], ["Low", "out/lib"], [None, LIB]], packages)
        self.assertEqual(got, f"/in/deps-1.archive/a/b/{LIB}:/in/deps-0.archive/{LIB}:/in/deps-0.archive/out/lib:/out/archive/{LIB}")

    def test_an_unknown_package_or_a_path_out_is_left_to_lake(self):
        packages = [{"name": "Low", "subDir": "", "item": 0}]
        for entries in ([["Other", LIB], [None, LIB]], [["Low", "../x"], [None, LIB]], [["Low", "/etc"], [None, LIB]],
                        [["Low", LIB]], [[None, LIB], [None, LIB]], [[None, "build/lib"]], "x", [["Low"]]):
            with self.assertRaises(compile.px.Bad):
                self.path(entries, packages)

    def test_export_accepts_custom_library_directories_and_legacy_archive_indices(self):
        packages = [{"name": "Dep", "subDir": "nested"}]
        self.assertEqual(self.path([["Dep", "custom/lib"], [None, "build space/lib"]], packages, root_lib=None),
                         "/in/deps-0.archive/nested/custom/lib:/out/archive/build space/lib")

    def test_export_accepts_a_sibling_library_directory_inside_the_dependency_archive(self):
        packages = [{"name": "Dep", "subDir": "a/nested", "item": 0}]
        path = self.path([["Dep", "../shared build/lib/lean"], [None, LIB]], packages, root_lib=None)
        self.assertEqual(path, f"/in/deps-0.archive/a/nested/../shared build/lib/lean:/out/archive/{LIB}")
        for entries in ([["Dep", "../../../other/lib"], [None, LIB]], [[None, "../other/lib"]]):
            with self.assertRaises(compile.px.Bad):
                self.path(entries, packages, root_lib=None)


class Saving(unittest.TestCase):
    def test_saving_during_search_path_discovery_preserves_compiled_artifacts(self):
        px = compile.px
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode="w+t") as stdout:
            ws = Path(directory)
            native_lib = ws / ".lake/build/lib/libProof.so"
            native_lib.parent.mkdir(parents=True)
            native_lib.write_text("compiled")
            # Interrupt the step only after the subprocess has started.
            lookup = "import os, signal, time; os.kill(os.getppid(), signal.SIGTERM); time.sleep(5)"
            with patch.object(px.Saving, "asked", False), self.assertRaises(SystemExit) as stopped:
                px.run_saving([sys.executable, "-c", lookup], ws, stdout=stdout)
            self.assertEqual(stopped.exception.code, 75)
            self.assertIsNone(px.Saving.child)
            self.assertEqual(native_lib.read_text(), "compiled")
            with patch.object(px.Saving, "asked", False):
                self.assertEqual(px.run_saving([sys.executable, "-c", "print('path')"], ws, stdout=stdout), 0)
            stdout.seek(0)
            self.assertEqual(stdout.read(), "path\n")


if __name__ == "__main__":
    unittest.main()
