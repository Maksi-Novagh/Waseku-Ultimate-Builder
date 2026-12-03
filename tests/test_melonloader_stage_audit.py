"""Synthetic-only tests for safe Waseku MelonLoader stage inspection."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile


MODULE = Path(__file__).resolve().parents[1] / "compat" / "melonloader" / "audit_stage.py"
SPEC = importlib.util.spec_from_file_location("waseku_melon_stage_audit", MODULE)
auditmod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(auditmod)


def fake_pe() -> bytes:
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\x00\x00"
    return bytes(data)


def make_fixture(path: Path) -> None:
    stage = path / "stage"
    feed = path / "local-nuget"
    stage.mkdir()
    feed.mkdir()
    for relative in auditmod.STAGED_PE:
        file = stage / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(fake_pe())
    for name, tfm in auditmod.PACKAGES:
        file = feed / f"{name}.{auditmod.VERSION}.nupkg"
        with zipfile.ZipFile(file, "w") as archive:
            archive.writestr(f"lib/{tfm}/{name}.dll", fake_pe())
    manifest = {
        **auditmod.EXPECTED_PINS,
        "Status": "EXPERIMENTAL COMPILED SOURCE CANDIDATE - NOT RUNTIME VERIFIED",
        "UnityExpected": "6000.6.10f1",
        "MetadataExpected": 108,
        "Il2CppInteropPackage": auditmod.VERSION,
        "DSInteropFixDependency": False,
        "GameFilesModified": False,
        "GameSavesWritten": False,
        "OutputDirectory": "C:/private/person-specific/workspace",
    }
    (stage / "waseku-build-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class StageAuditTests(unittest.TestCase):
    def test_synthetic_components_present_but_runtime_never_approved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            output = auditmod.audit(root)
            self.assertTrue(output["compiled_component_artifacts_verified"])
            self.assertFalse(output["installation_approved"])
            self.assertEqual(output["go_no_go_for_game_install"], "NO_GO")
            self.assertFalse(output["native_bootstrap_packaging_verified"])
            self.assertFalse(output["game_startup_verified"])
            self.assertEqual(len(output["packages"]), 4)
            self.assertEqual(len(output["components"]), 5)

    def test_missing_cpp2il_executable_blocks_component_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            target = root / "stage" / auditmod.STAGED_PE[3]
            target.unlink()
            report = auditmod.audit(root)
            self.assertFalse(report["compiled_component_artifacts_verified"])
            self.assertIn("missing_or_symlink",
                          [x.get("problem") for x in report["components"]])

    def test_bad_pe_signature_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            target = root / "stage" / auditmod.STAGED_PE[0]
            target.write_bytes(b"bad" * 100)
            report = auditmod.audit(root)
            self.assertFalse(report["compiled_component_artifacts_verified"])
            self.assertIn("invalid_pe_signature",
                          [x.get("problem") for x in report["components"]])

    def test_wrong_framework_in_package_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            name, _ = auditmod.PACKAGES[1]
            target = root / "local-nuget" / f"{name}.{auditmod.VERSION}.nupkg"
            with zipfile.ZipFile(target, "w") as archive:
                archive.writestr(f"lib/net472/{name}.dll", fake_pe())
            report = auditmod.audit(root)
            self.assertFalse(report["compiled_component_artifacts_verified"])
            self.assertEqual(report["packages"][1].get("problem"),
                             "expected_framework_dll_missing")

    def test_broken_nupkg_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            target = root / "local-nuget" / (
                f"{auditmod.PACKAGES[0][0]}.{auditmod.VERSION}.nupkg"
            )
            target.write_bytes(b"wrong zip format" * 20)
            report = auditmod.audit(root)
            self.assertFalse(report["compiled_component_artifacts_verified"])

    def test_external_plugin_filename_marks_no_go(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            (root / "stage" / "DS-InteropFix_v1.0.0.dll").write_bytes(fake_pe())
            report = auditmod.audit(root)
            self.assertFalse(report["compiled_component_artifacts_verified"])
            self.assertEqual(report["forbidden_external_fix_filenames"],
                             ["DS-InteropFix_v1.0.0.dll"])

    def test_mismatched_source_pin_blocks_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            path = root / "stage" / "waseku-build-manifest.json"
            info = json.loads(path.read_text())
            info["Cpp2ILSource"] = "some-other-commit"
            path.write_text(json.dumps(info))
            report = auditmod.audit(root)
            self.assertFalse(report["manifest"]["source_pin_check"])
            self.assertFalse(report["compiled_component_artifacts_verified"])

    def test_no_workspace_paths_or_manifest_private_fields_in_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_fixture(root)
            before = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in root.rglob("*") if p.is_file()}
            report = auditmod.audit(root)
            output = json.dumps(report)
            after = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            self.assertNotIn(str(root), output)
            self.assertNotIn("person-specific", output)
            self.assertFalse(report["auditor_wrote_to_game"])
            self.assertFalse(report["auditor_wrote_to_stage"])


if __name__ == "__main__":
    unittest.main()
