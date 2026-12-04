"""Offline tests for pinned external Unity 6000.6 metadata108 struct patch.

No game installation, live Steam files, third-party download or saves accessed.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch as mock_patch

SCRIPT = Path(__file__).resolve().parents[1] / "compat/melonloader/apply_unity6000_metadata108_layout.py"
spec = importlib.util.spec_from_file_location("waseku_metadata108_layout", SCRIPT)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


class Unity6000Metadata108LayoutTests(unittest.TestCase):
    def test_pinned_external_patch_and_lgpl_attribution(self):
        self.assertEqual(len(fix.UPSTREAM_BLOB), 40)
        self.assertEqual(len(fix.UPSTREAM_COMMIT), 40)
        self.assertIn(fix.UPSTREAM_COMMIT, fix.UPSTREAM_URL)
        self.assertIn("itsRevela/Moon-Sweeper-Mahjong", fix.UPSTREAM_URL)
        self.assertIn("LGPL-3.0", SCRIPT.read_text(encoding="utf-8"))
        self.assertEqual(len(fix.ALLOWED_PATHS), 5)

    def test_only_allows_known_pinned_patch_files(self):
        def fake_patch(paths=None):
            names = list(fix.ALLOWED_PATHS) if paths is None else paths
            return ("\n".join(f"diff --git a/{path} b/{path}" for path in names) +
                    '\nApplicableToUnityVersionsSince("6000.6.0")\n'
                    "SetupInterfaceDataTable\n").encode()
        with mock_patch.object(fix, "git_blob_id", return_value=fix.UPSTREAM_BLOB):
            fix.validate_patch(fake_patch())
            with self.assertRaisesRegex(fix.FixError, "FILE_SET_CHANGED"):
                fix.validate_patch(fake_patch(list(fix.ALLOWED_PATHS)[:-1]))
            with self.assertRaisesRegex(fix.FixError, "PATHS_NOT_ALLOWED"):
                fix.validate_patch(fake_patch(["../Data Center/evil.dll"] +
                    list(fix.ALLOWED_PATHS)[1:]))

    def test_fails_closed_on_wrong_git_blob(self):
        with self.assertRaisesRegex(fix.FixError, "BLOB_CHECK_FAILED"):
            fix.validate_patch(b"unverified remote patch")
        self.assertEqual(fix.git_blob_id(b"x"),
                         "c1b0730e0133447badcfd47fd144e254807b06e1")

    def test_new_package_version_only_from_old_or_idempotent(self):
        self.assertEqual(fix.patch_version(fix.OLD_VERSION),
                         (fix.NEW_VERSION, True))
        self.assertEqual(fix.patch_version(fix.NEW_VERSION),
                         (fix.NEW_VERSION, False))
        with self.assertRaises(fix.FixError):
            fix.patch_version("<Il2CppInteropVersion>1.6.0-waseku.3</Il2CppInteropVersion>")

    def test_metadata108_handler_guard_before_object_probe(self):
        src = "before\n" + fix.MAIN_ANCHOR + "\nMonoEnumeratorWrapper.Register();\n"
        updated, changed = fix.patch_support_main(src)
        self.assertTrue(changed)
        self.assertIn("NativeClassStructHandler_108_0", updated)
        self.assertIn("NativeAssemblyStructHandler_108_0", updated)
        self.assertIn("refusing injection", updated)
        self.assertLess(updated.index(fix.GATE_MARKER), updated.index(fix.MAIN_ANCHOR))
        self.assertLess(updated.index(fix.MAIN_ANCHOR),
                        updated.index("MonoEnumeratorWrapper.Register"))
        self.assertEqual(fix.patch_support_main(updated), (updated, False))

    def test_incomplete_guards_and_missing_prerequisites_refused(self):
        with self.assertRaisesRegex(fix.FixError, "MISSING_WASEKU_NATIVE_IDENTITY_PROBE"):
            fix.patch_support_main("unpatched source")
        with self.assertRaisesRegex(fix.FixError, "UNRECOGNIZED_LAYOUT_HANDLER_GUARD"):
            fix.patch_support_main("// " + fix.GATE_MARKER)

    def test_previous_fix_versions_do_not_downgrade_v5(self):
        for file in (
            "fix_generic_method_store_collisions.py",
            "fix_unity6000_class_value_type.py",
            "fix_unity6000_enum_type.py",
        ):
            with self.subTest(file=file):
                src = SCRIPT.parent / file
                module_spec = importlib.util.spec_from_file_location(file.replace(".py",""), src)
                mod = importlib.util.module_from_spec(module_spec)
                module_spec.loader.exec_module(mod)
                self.assertEqual(mod.patch_version(fix.NEW_VERSION), (fix.NEW_VERSION, False))

    def test_build_scripts_wired_for_v5(self):
        root = SCRIPT.parent
        compiler = (root / "Build-Compat.ps1").read_text(encoding="utf-8")
        native = (root / "Build-Native.ps1").read_text(encoding="utf-8")
        audit = (root / "audit_stage.py").read_text(encoding="utf-8")
        self.assertLess(compiler.index("fix_unity6000_enum_type.py"),
                        compiler.index("apply_unity6000_metadata108_layout.py"))
        self.assertLess(compiler.index("apply_unity6000_metadata108_layout.py"),
                        compiler.index('if ($Mode -eq "Prepare")'))
        self.assertIn('$PackageVersion = "1.6.0-waseku.5"', compiler)
        self.assertIn('Il2CppInteropVersion=1.6.0-waseku.5', native)
        self.assertIn('VERSION = "1.6.0-waseku.5"', audit)

    def test_git_apply_idempotent_in_synthetic_repo(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "interop"
            folder.mkdir()
            try:
                subprocess.run(["git", "init", "-q", str(folder)], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            except (OSError, subprocess.SubprocessError):
                self.skipTest("git unavailable")
            (folder / "test.txt").write_text("before\n", encoding="utf-8")
            patch_file = Path(d) / "synthetic.patch"
            patch_file.write_text(
                "diff --git a/test.txt b/test.txt\n"
                "--- a/test.txt\n+++ b/test.txt\n"
                "@@ -1 +1 @@\n-before\n+after\n", encoding="utf-8")
            self.assertTrue(fix.git_apply(folder, patch_file, ["--check"]))
            self.assertFalse(fix.git_apply(folder, patch_file, ["--reverse", "--check"]))
            self.assertTrue(fix.git_apply(folder, patch_file, []))
            self.assertEqual((folder / "test.txt").read_text(), "after\n")
            self.assertTrue(fix.git_apply(folder, patch_file, ["--reverse", "--check"]))

    def test_no_game_and_saves_writes(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for banned in ("GameAssembly.dll", "global-metadata.dat", "SteamLibrary",
                       "shutil.rmtree", "version.dll"):
            self.assertNotIn(banned, source)


if __name__ == "__main__":
    unittest.main()
