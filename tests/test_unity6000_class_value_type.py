"""Synthetic tests for the pinned Unity 6000.6 native class compatibility patch."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "compat/melonloader/fix_unity6000_class_value_type.py"
spec = importlib.util.spec_from_file_location("waseku_native_corlib_fix", SCRIPT)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


class NativeCorlibTests(unittest.TestCase):
    def test_only_switches_to_native_class_value_api_for_unity_6000(self):
        original = "before\n" + fix.OLD_CLASS + "\nafter"
        new, changed = fix.patch_class(original)
        self.assertTrue(changed)
        self.assertIn("UnityVersion.Major >= 6000", new)
        self.assertIn("IL2CPP.il2cpp_class_is_valuetype(Pointer)", new)
        self.assertIn("ByValArg.ValueType && ThisArg.ValueType", new)
        self.assertNotIn("return false;", new)
        self.assertNotIn("catch", new)

    def test_only_probes_real_system_object_before_coroutine_injection(self):
        initial = "before\n" + fix.OLD_MAIN + "\nafter"
        new, changed = fix.patch_main(initial)
        self.assertTrue(changed)
        self.assertIn("Il2CppClassPointerStore<Il2CppSystem.Object>", new)
        self.assertIn("il2cpp_class_get_name_", new)
        self.assertIn("il2cpp_class_get_namespace_", new)
        self.assertIn("il2cpp_class_is_valuetype", new)
        self.assertIn('className != "Object"', new)
        self.assertIn('classNamespace != "System"', new)
        self.assertIn("|| nativeValueType", new)
        self.assertLess(new.index("native corlib"), new.index(fix.OLD_MAIN))

    def test_source_patches_idempotent(self):
        for method, original in ((fix.patch_main, fix.OLD_MAIN),
                                 (fix.patch_class, fix.OLD_CLASS)):
            with self.subTest(method=method.__name__):
                first, changed = method(original)
                second, again = method(first)
                self.assertTrue(changed)
                self.assertFalse(again)
                self.assertEqual(first, second)

    def test_unknown_upstream_source_refused(self):
        for method in (fix.patch_class, fix.patch_main):
            with self.subTest(method=method.__name__):
                with self.assertRaisesRegex(fix.FixError, "UPSTREAM_SOURCE_ANCHOR_CHANGED"):
                    method("unknown code")

    def test_package_version_upgrade_idempotent(self):
        new, changed = fix.patch_version(fix.OLD_VERSION)
        self.assertTrue(changed)
        self.assertEqual(new, fix.NEW_VERSION)
        self.assertEqual(fix.patch_version(new), (new, False))

    def test_rejects_mixed_or_unknown_package_versions(self):
        for source in (fix.OLD_VERSION + fix.NEW_VERSION,
                       "<Il2CppInteropVersion>1.6.0-waseku.4</Il2CppInteropVersion>"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(fix.FixError, "UNRECOGNIZED_LOCAL_PACKAGE_VERSION"):
                    fix.patch_version(source)

    def test_pins_are_independent_source_and_file_hashes(self):
        self.assertEqual(len(fix.CLASS_BLOB), 40)
        self.assertEqual(len(fix.MAIN_BLOB), 40)
        self.assertEqual(len(fix.INTEROP_COMMIT), 40)
        self.assertEqual(len(fix.MELON_COMMIT), 40)
        self.assertNotEqual(fix.MELON_COMMIT, fix.MAIN_BLOB)

    def test_build_scripts_invoke_fixes_in_correct_order(self):
        root = SCRIPT.parent
        compiler = (root / "Build-Compat.ps1").read_text(encoding="utf-8")
        native = (root / "Build-Native.ps1").read_text(encoding="utf-8")
        stage = (root / "audit_stage.py").read_text(encoding="utf-8")
        self.assertLess(compiler.index('fix_generic_method_store_collisions.py'),
                        compiler.index('fix_unity6000_class_value_type.py'))
        self.assertLess(compiler.index('fix_unity6000_class_value_type.py'),
                        compiler.index('if ($Mode -eq "Prepare")'))
        self.assertIn('$PackageVersion = "1.6.0-waseku.3"', compiler)
        self.assertIn('-p:Il2CppInteropVersion=1.6.0-waseku.3', native)
        self.assertIn('VERSION = "1.6.0-waseku.3"', stage)

    def test_first_fix_is_idempotent_after_new_patch(self):
        other = SCRIPT.parent / "fix_generic_method_store_collisions.py"
        other_spec = importlib.util.spec_from_file_location("generic_helper_fix", other)
        mod = importlib.util.module_from_spec(other_spec)
        other_spec.loader.exec_module(mod)
        self.assertEqual(mod.patch_version(fix.NEW_VERSION), (fix.NEW_VERSION, False))

    def test_sources_do_not_edit_live_game_or_saves(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for banned in ("GameAssembly.dll", "global-metadata.dat", "SteamLibrary",
                       "rmtree(", "live_loader_smoke", "sys.exit(-"):
            self.assertNotIn(banned, src)


if __name__ == "__main__":
    unittest.main()
