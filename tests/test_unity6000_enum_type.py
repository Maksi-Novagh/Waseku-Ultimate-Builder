"""Synthetic tests for Unity 6000 native enum classification.

No game launches, file copies, or save access.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "compat/melonloader/fix_unity6000_enum_type.py"
spec = importlib.util.spec_from_file_location("waseku_enum_6000", SCRIPT)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


class Unity6000EnumTypeTests(unittest.TestCase):
    def test_native_enum_api_used_only_for_unity_6000(self):
        src = "// Waseku: native Unity 6000 class-value classification\n" + fix.OLD_ENUM_GET
        updated, changed = fix.patch_enum(src)
        self.assertTrue(changed)
        self.assertIn("UnityVersion.Major >= 6000", updated)
        self.assertIn("IL2CPP.il2cpp_class_is_enum(Pointer)", updated)
        self.assertIn("this.CheckBit(_bitfield0offset", updated)
        self.assertNotIn("get => false", updated)

    def test_native_probe_observes_both_value_and_enum_flags(self):
        src = "// " + fix.MAIN_MARKER + "\n" + fix.OLD_MAIN
        updated, changed = fix.patch_main(src)
        self.assertTrue(changed)
        self.assertIn("il2cpp_class_is_valuetype(objectClass)", updated)
        self.assertIn("il2cpp_class_is_enum(objectClass)", updated)
        self.assertIn("enumType={nativeEnumType}", updated)
        self.assertIn("|| nativeValueType || nativeEnumType)", updated)

    def test_patches_are_idempotent(self):
        samples = (
            (fix.patch_enum, "// Waseku: native Unity 6000 class-value classification\n" + fix.OLD_ENUM_GET),
            (fix.patch_main, "// " + fix.MAIN_MARKER + "\n" + fix.OLD_MAIN),
            (fix.patch_version, fix.OLD_VERSION),
        )
        for patch, sample in samples:
            with self.subTest(patch=patch.__name__):
                first, done = patch(sample)
                second, again = patch(first)
                self.assertTrue(done)
                self.assertFalse(again)
                self.assertEqual(second, first)

    def test_wrong_source_refused(self):
        for patch, sample in (
            (fix.patch_enum, fix.OLD_ENUM_GET),
            (fix.patch_main, fix.OLD_MAIN),
            (fix.patch_enum, "unknown class wrapper"),
            (fix.patch_main, "unknown support module"),
        ):
            with self.subTest(patch=patch.__name__, sample=sample[:10]):
                with self.assertRaises(fix.FixError):
                    patch(sample)

    def test_no_downgrade_or_reuse_of_old_version(self):
        result, changed = fix.patch_version(fix.OLD_VERSION)
        self.assertTrue(changed)
        self.assertEqual(result, fix.NEW_VERSION)
        self.assertEqual(fix.patch_version(result), (result, False))
        with self.assertRaises(fix.FixError):
            fix.patch_version("<Il2CppInteropVersion>1.6.0-waseku.2</Il2CppInteropVersion>")

    def test_older_source_fixes_accept_new_package(self):
        root = SCRIPT.parent
        for filename, method in (
            ("fix_generic_method_store_collisions.py", "generic"),
            ("fix_unity6000_class_value_type.py", "value"),
        ):
            with self.subTest(filename=filename):
                file = root / filename
                module_spec = importlib.util.spec_from_file_location(method, file)
                module = importlib.util.module_from_spec(module_spec)
                module_spec.loader.exec_module(module)
                self.assertEqual(module.patch_version(fix.NEW_VERSION), (fix.NEW_VERSION, False))

    def test_previous_native_value_fix_accepts_extended_probe(self):
        script = SCRIPT.parent / "fix_unity6000_class_value_type.py"
        spec2 = importlib.util.spec_from_file_location("value6000_fix", script)
        mod2 = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(mod2)
        original = mod2.NEW_MAIN
        extended, _ = fix.patch_main(original)
        self.assertEqual(mod2.patch_main(extended), (extended, False))

    def test_compiler_wires_enum_fix_after_previous_fixes(self):
        compiler = (SCRIPT.parent / "Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertLess(compiler.index('fix_unity6000_class_value_type.py'),
                        compiler.index('fix_unity6000_enum_type.py'))
        self.assertLess(compiler.index('fix_unity6000_enum_type.py'),
                        compiler.index('if ($Mode -eq "Prepare")'))
        self.assertIn('$PackageVersion = "1.6.0-waseku.4"', compiler)

    def test_binary_audit_and_native_build_versions_match(self):
        root = SCRIPT.parent
        stage = (root / "audit_stage.py").read_text(encoding="utf-8")
        native = (root / "Build-Native.ps1").read_text(encoding="utf-8")
        self.assertIn('VERSION = "1.6.0-waseku.4"', stage)
        self.assertIn('Il2CppInteropVersion=1.6.0-waseku.4', native)

    def test_rejects_duplicate_patch_anchor(self):
        for patch, sample in (
            (fix.patch_enum, "// Waseku: native Unity 6000 class-value classification\n" + fix.OLD_ENUM_GET * 2),
            (fix.patch_main, "// " + fix.MAIN_MARKER + "\n" + fix.OLD_MAIN * 2),
            (fix.patch_version, fix.OLD_VERSION * 2),
        ):
            with self.subTest(patch=patch.__name__):
                with self.assertRaises(fix.FixError):
                    patch(sample)

    def test_no_game_or_save_mutations(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for banned in ("GameAssembly.dll", "global-metadata.dat", "SteamLibrary",
                       "shutil.rmtree", "version.dll", "save.save"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, src)


if __name__ == "__main__":
    unittest.main()
