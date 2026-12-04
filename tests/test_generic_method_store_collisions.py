"""Synthetic tests for the pinned Il2CppInterop overload-helper collision fix.

Only source-text transformations are exercised; the game is never launched.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "compat/melonloader/fix_generic_method_store_collisions.py"
spec = importlib.util.spec_from_file_location("waseku_generic_collision_fix", SCRIPT)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


class GenericMethodStoreCollisionFixTests(unittest.TestCase):
    def test_patch_inserts_unique_store_and_field_name_checks(self):
        initial = "before\n" + fix.ANCHOR + "\nafter\n"
        updated, changed = fix.patch_context(initial)
        self.assertTrue(changed)
        self.assertIn("NativeMethodInfoPtr_", updated)
        self.assertIn("MethodInfoStoreGeneric_", updated)
        self.assertIn("_WasekuOverload_", updated)
        self.assertIn("syntheticCollisionIndex++", updated)
        self.assertIn("NewMethod.Name = UnmangledName;", updated)
        self.assertNotIn("NestedTypes.Remove", updated)
        self.assertNotIn("Fields.Remove", updated)
        self.assertNotIn("Skip(", updated)

    def test_idempotent_on_second_run(self):
        initial = "prefix\n" + fix.ANCHOR + "\nsuffix\n"
        first, changed = fix.patch_context(initial)
        second, again = fix.patch_context(first)
        self.assertTrue(changed)
        self.assertFalse(again)
        self.assertEqual(second, first)

    def test_refuses_unrecognized_method_context(self):
        with self.assertRaisesRegex(fix.FixError, "UPSTREAM_METHOD_CONTEXT_PATTERN_CHANGED"):
            fix.patch_context("unrelated upstream changes")

    def test_refuses_partial_malicious_or_broken_prior_patch(self):
        with self.assertRaisesRegex(fix.FixError, "EXISTING_COLLISION_PATCH_NOT_RECOGNIZED"):
            fix.patch_context("// " + fix.MARKER)

    def test_upgrade_older_package_pin(self):
        source = "head " + fix.OLD_VERSION + " tail"
        updated, changed = fix.patch_version(source)
        self.assertTrue(changed)
        self.assertIn(fix.NEW_VERSION, updated)
        self.assertNotIn(fix.OLD_VERSION, updated)
        self.assertEqual(fix.patch_version(updated), (updated, False))

    def test_version_refuses_unknown_or_mixed_pins(self):
        for version in ("1.6.0-waseku.5", "1.5.1-ci.845"):
            with self.subTest(version=version):
                with self.assertRaisesRegex(fix.FixError, "PACKAGE_VERSION_UNEXPECTED"):
                    fix.patch_version(f"<Il2CppInteropVersion>{version}</Il2CppInteropVersion>")
        with self.assertRaises(fix.FixError):
            fix.patch_version(fix.OLD_VERSION + fix.NEW_VERSION)

    def test_requires_exact_upstream_blob_and_commit(self):
        self.assertEqual(len(fix.METHOD_CONTEXT_BLOB), 40)
        self.assertEqual(len(fix.IL2CPP_INTEROP_PIN), 40)
        self.assertNotEqual(fix.METHOD_CONTEXT_BLOB, fix.IL2CPP_INTEROP_PIN)
        self.assertEqual(fix.blob_id(b"x"),
                         "c1b0730e0133447badcfd47fd144e254807b06e1")

    def test_compiler_and_stage_audit_use_new_version(self):
        root = SCRIPT.parent
        compiler = (root / "Build-Compat.ps1").read_text(encoding="utf-8")
        native = (root / "Build-Native.ps1").read_text(encoding="utf-8")
        patch = (root / "patch_source.py").read_text(encoding="utf-8")
        stage = (root / "audit_stage.py").read_text(encoding="utf-8")
        self.assertIn('fix_generic_method_store_collisions.py', compiler)
        self.assertLess(compiler.index('fix_generic_method_store_collisions.py'),
                        compiler.index('if ($Mode -eq "Prepare")'))
        self.assertIn('$PackageVersion = "1.6.0-waseku.4"', compiler)
        self.assertIn('"-p:Il2CppInteropVersion=1.6.0-waseku.4"', native)
        self.assertIn('INTEROP_VERSION = "1.6.0-waseku.2"', patch)
        self.assertIn('VERSION = "1.6.0-waseku.4"', stage)

    def test_source_patches_do_not_touch_game_or_saves(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("shutil.rmtree", source)
        self.assertNotIn("GameAssembly.dll", source)
        self.assertNotIn("global-metadata.dat", source)
        self.assertNotIn("SteamLibrary", source)


if __name__ == "__main__":
    unittest.main()
