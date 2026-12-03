"""Synthetic-only tests: no real game, native DLL execution or game modifications."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat" / "melonloader" / "audit_bootstrap_exports.py"
SPEC = importlib.util.spec_from_file_location("waseku_export_audit", SCRIPT)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
NAMES = sorted(mod.REQUIRED)


def pe_bytes(names: list[str]) -> bytes:
    data = bytearray(4096)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3c, 0x80)
    p = 0x80
    data[p:p+4] = b"PE\x00\x00"
    struct.pack_into("<HH", data, p+4, 0x8664, 1)
    struct.pack_into("<H", data, p+20, 240)
    struct.pack_into("<H", data, p+22, 0x2000)
    opt = p+24
    struct.pack_into("<H", data, opt, 0x20b)
    struct.pack_into("<I", data, opt+108, 16)
    struct.pack_into("<II", data, opt+112, 0x1100, 0x200)
    sec = opt+240
    data[sec:sec+8] = b".edata\x00\x00"
    for k,v in [(8,0x600),(12,0x1000),(16,0x600),(20,0x200)]:
        struct.pack_into("<I", data, sec+k, v)
    ex = 0x300
    struct.pack_into("<IIIII", data, ex+20, len(names), len(names), 0x1150, 0x1200, 0x1240)
    for i, name in enumerate(names):
        struct.pack_into("<I", data, 0x350 + i*4, 0x1500)
        struct.pack_into("<I", data, 0x400 + i*4, 0x1300+i*50)
        struct.pack_into("<H", data, 0x440 + i*2, i)
        encoded = name.encode("ascii")+b"\0"
        data[0x500+i*50:0x500+i*50+len(encoded)] = encoded
    return bytes(data)


def setup(directory: Path, *, names: list[str] | None = None):
    definitions = ("EXPORTS\n; header\n" + "\n".join(NAMES) + "\n").encode()
    def_file = directory / mod.DEF_PATH
    def_file.parent.mkdir(parents=True, exist_ok=True)
    def_file.write_bytes(definitions)
    dll = directory / mod.DLL_PATH
    dll.parent.mkdir(parents=True, exist_ok=True)
    dll.write_bytes(pe_bytes(names if names is not None else NAMES))
    (directory / mod.MANIFEST_PATH).write_text(json.dumps({
        "Status":"NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED",
        "MelonLoaderSource":mod.MELON_PIN,
        "TargetArchitecture":"win-x64",
        "DSInteropFixDependency":False,
        "GameFilesModified":False,
        "GameSavesWritten":False,
        "DeploymentApproved":False,
        "secret_path":"C:/Users/Human/secret"
    }))
    return mod.git_blob_id(definitions)


class TestBootstrapExportAudit(unittest.TestCase):
    def test_native_script_runs_export_audit_without_recompiling_in_audit_mode(self):
        script = (ROOT / "compat" / "melonloader" / "Build-Native.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn('Join-Path $repoScriptDir "audit_bootstrap_exports.py"', script)
        audit_branch = script.split('if ($Mode -eq "Audit") {', 1)[1].split(
            'Test-WasekuMSVC -Activate', 1
        )[0]
        self.assertIn('Invoke-Verified py @("-3", $exportAudit, "--workspace", $Workspace)',
                      audit_branch)
        self.assertIn("exit 0", audit_branch)
        self.assertEqual(script.count('Invoke-Verified py @("-3", $exportAudit'), 2)

    def test_synthetic_PE_export_table_roundtrip(self):
        self.assertEqual(mod.pe_export_names(pe_bytes(NAMES)), set(NAMES))

    def test_export_name_inventory_passes_but_never_approves_install(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git_sha=setup(root)
            result=mod.audit(root,source_blob=git_sha,expected_count=len(NAMES))
            self.assertTrue(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertFalse(result["forwarding_behavior_verified"])
            self.assertFalse(result["installation_approved"])
            self.assertEqual(result["go_no_go_for_game_install"],"NO_GO")
            self.assertEqual(result["details"]["binary_exports"],len(NAMES))

    def test_unexpected_extra_export_is_reported_and_requires_review(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git_sha = setup(root, names=NAMES + ["UnexpectedNativeExport"])
            result = mod.audit(root, source_blob=git_sha, expected_count=len(NAMES))
            self.assertTrue(result["all_pinned_export_names_present"])
            self.assertFalse(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertEqual(result["details"]["missing_count"], 0)
            self.assertEqual(result["details"]["extra_count"], 1)
            self.assertEqual(result["details"]["extra_names"], ["UnexpectedNativeExport"])
            self.assertEqual(result["go_no_go_for_game_install"], "NO_GO")

    def test_linked_nethost_export_is_explained_but_not_exact_match(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git_sha = setup(root, names=NAMES + ["get_hostfxr_path"])
            link = root / mod.BOOTSTRAP_PROJECT_PATH
            link.parent.mkdir(parents=True, exist_ok=True)
            content = (b'<Project><ItemGroup>'
                       b'<NativeLibrary Include="$(AppHostPath)" />'
                       b'</ItemGroup><PropertyGroup>'
                       b'libnethost$(LibExt)'
                       b'Microsoft.NETCore.DotNetAppHost'
                       b'</PropertyGroup></Project>')
            link.write_bytes(content)
            link_sha = mod.git_blob_id(content)
            result = mod.audit(root, source_blob=git_sha,
                               expected_count=len(NAMES),
                               bootstrap_project_blob=link_sha)
            self.assertTrue(result["all_pinned_export_names_present"])
            self.assertFalse(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertTrue(result["bootstrap_export_inventory_explained"])
            self.assertTrue(result["details"]["documented_nethost_extra_export"])
            self.assertFalse(result["installation_approved"])

    def test_nethost_export_is_not_approved_without_exact_pinned_source(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git_sha = setup(root, names=NAMES + ["get_hostfxr_path"])
            result = mod.audit(root, source_blob=git_sha,
                               expected_count=len(NAMES))
            self.assertFalse(result["bootstrap_export_inventory_explained"])
            self.assertFalse(result["details"]["static_nethost_source_link_verified"])
            self.assertFalse(result["installation_approved"])

    def test_exact_match_reports_no_extras(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git_sha = setup(root)
            result = mod.audit(root, source_blob=git_sha, expected_count=len(NAMES))
            self.assertTrue(result["all_pinned_export_names_present"])
            self.assertTrue(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertEqual(result["details"]["extra_count"], 0)
            self.assertEqual(result["details"]["extra_names"], [])

    def test_missing_export_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git_sha=setup(root,names=NAMES[:-1])
            result=mod.audit(root,source_blob=git_sha,expected_count=len(NAMES))
            self.assertFalse(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertEqual(result["details"]["missing_count"],1)

    def test_corrupted_PE_table_rva_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git_sha=setup(root)
            path=root/mod.DLL_PATH
            content=bytearray(path.read_bytes())
            struct.pack_into("<I",content,0x300+32,0xfffff000)
            path.write_bytes(content)
            result=mod.audit(root,source_blob=git_sha,expected_count=len(NAMES))
            self.assertFalse(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertEqual(result["details"]["error"],"export_rva_outside_file_backed_section")

    def test_wrong_git_blob_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            setup(root)
            result=mod.audit(root,source_blob="0"*40,expected_count=len(NAMES))
            self.assertFalse(result["bootstrap_public_export_names_match_pinned_source"])
            self.assertEqual(result["details"]["error"],"source_exports_def_differs_from_pinned_git_blob")

    def test_read_only_no_private_file_paths_in_output(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            git_sha=setup(root)
            before={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob("*") if p.is_file()}
            output=mod.audit(root,source_blob=git_sha,expected_count=len(NAMES))
            after={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before,after)
            self.assertNotIn(str(root),json.dumps(output))
            self.assertNotIn("Human",json.dumps(output))
            self.assertFalse(output["auditor_wrote_to_workspace"])

    def test_def_parse_aliases_and_CRLF(self):
        defs=b"EXPORTS\r\n; comment\r\nDllMain\r\nVerQueryValueW=ImplVerQueryValueW\r\nDotNetRuntimeDebugHeader DATA\r\n"
        self.assertEqual(mod.parse_definitions(defs),{"DllMain","VerQueryValueW","DotNetRuntimeDebugHeader"})

    def test_reject_duplicate_and_unexpected_export_syntax(self):
        for bad in (b"EXPORTS\nA\nA\n",b"EXPORTS\nA=>Other\n",b"A\n",b"EXPORTS\n@invalid\n"):
            with self.subTest(bad=bad):
                with self.assertRaises(mod.ExportAuditError):
                    mod.parse_definitions(bad)


if __name__ == "__main__":
    unittest.main()
