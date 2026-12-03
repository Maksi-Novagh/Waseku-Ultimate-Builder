"""Synthetic-only Windows PE import audit tests: no native DLLs or games run."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat" / "melonloader" / "audit_native_imports.py"
SPEC = importlib.util.spec_from_file_location("waseku_native_imports", SCRIPT)
auditmod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(auditmod)


def fake_pe(modules=("kernel32.dll",), *, delayed=()):
    data = bytearray(4096)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    pe = 0x80
    data[pe:pe+4] = b"PE\x00\x00"
    struct.pack_into("<HH", data, pe+4, 0x8664, 1)
    struct.pack_into("<H", data, pe+20, 240)
    struct.pack_into("<H", data, pe+22, 0x2000)
    opt = pe+24
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<I", data, opt+108, 16)
    section = opt+240
    data[section:section+8] = b".idata\x00\x00"
    for pos, value in ((8,0x800),(12,0x1000),(16,0x800),(20,0x200)):
        struct.pack_into("<I", data, section+pos, value)
    if modules:
        struct.pack_into("<II", data, opt+120, 0x1100, 20*(len(modules)+1))
        for i, name in enumerate(modules):
            desc = 0x300 + i*20
            struct.pack_into("<I", data, desc+12, 0x1200+i*40)
            encoded = name.encode("ascii")+b"\0"
            data[0x400+i*40:0x400+i*40+len(encoded)] = encoded
    if delayed:
        struct.pack_into("<II", data, opt+112+13*8, 0x1300, 32*(len(delayed)+1))
        for i, name in enumerate(delayed):
            desc=0x500+i*32
            struct.pack_into("<II", data, desc, 1, 0x1400+i*40)
            encoded = name.encode("ascii")+b"\0"
            data[0x600+i*40:0x600+i*40+len(encoded)] = encoded
    return bytes(data)


def setup(root: Path, *, modules=("kernel32.dll",), delayed=()):
    dll = root/auditmod.NATIVE_FILE
    dll.parent.mkdir(parents=True, exist_ok=True)
    dll.write_bytes(fake_pe(modules, delayed=delayed))
    sources = {
        "MelonLoader.Bootstrap/Proxy/ProxyResolver.cs":
            'LoadModuleFromLocalCopy(basePath, ourName, "_original"; '
            'LoadModuleFromSystemCopy(ourName; Environment.SpecialFolder.System; '
            'NativeFunc.TryGetExport(ourHandle, export; '
            'NativeFunc.TryGetExport(ogHandle, export; '
            'VirtualProtect(ourExport; AssembleJump(theirExport);',
        "MelonLoader.Bootstrap/Proxy/ProxyMap.cs":
            'FileName = "version"; ProxyFuncs = typeof(VersionExports);',
        "MelonLoader.Bootstrap/Exports.cs": 'ProxyResolver.Init(hModule);',
    }
    pins = {}
    for rel, text in sources.items():
        path=root/"MelonLoader"/rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        pins[rel]=auditmod.git_blob_id(text.encode("utf-8"))
    return pins


class NativeImportTests(unittest.TestCase):
    def test_reads_import_module_and_optional_delay_import_names(self):
        names = auditmod.pe_imports(fake_pe(
            ("kernel32.dll", "ntdll.dll"), delayed=("user32.dll",)))
        self.assertEqual(names["ordinary"], ["kernel32.dll", "ntdll.dll"])
        self.assertEqual(names["delayed"], ["user32.dll"])

    def test_valid_synthetic_imports_are_only_source_static_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            pins=setup(root)
            output=auditmod.audit(root, source_pins=pins)
            self.assertTrue(output["x64_import_tables_parsed"])
            self.assertTrue(output["pinned_upstream_proxy_forwarding_SOURCE_verified"])
            self.assertFalse(output["import_name_inventory_requires_review"])
            self.assertFalse(output["proxy_jump_forwarding_runtime_verified"])
            self.assertFalse(output["windows_dll_search_order_verified"])
            self.assertFalse(output["installation_approved"])
            self.assertEqual(output["go_no_go_for_game_install"], "NO_GO")

    def test_documented_dbghelp_and_ncrypt_names_are_recognized(self):
        # Both modules are Microsoft-documented Windows DLLs. We deliberately
        # recognize their exact names, not prefixes or arbitrary vendor DLLs.
        for name in ("dbghelp.dll", "ncrypt.dll"):
            with self.subTest(name=name):
                self.assertTrue(auditmod.is_system_name_candidate(name))
        self.assertFalse(auditmod.is_system_name_candidate("fake-dbghelp.dll"))
        self.assertFalse(auditmod.is_system_name_candidate("somevendor.dll"))

    def test_documented_import_modules_do_not_imply_runtime_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pins = setup(root, modules=("kernel32.dll", "dbghelp.dll", "ncrypt.dll"))
            report = auditmod.audit(root, source_pins=pins)
            self.assertTrue(report["x64_import_tables_parsed"])
            self.assertEqual(report["ordinary_import_module_count"], 3)
            self.assertEqual(report["non_allowlisted_import_module_candidates"], [])
            self.assertFalse(report["import_name_inventory_requires_review"])
            # This is static name classification, NOT trusted module loading.
            self.assertFalse(report["native_import_bindings_verified"])
            self.assertFalse(report["windows_dll_search_order_verified"])
            self.assertFalse(report["proxy_jump_forwarding_runtime_verified"])
            self.assertFalse(report["installation_approved"])
            self.assertEqual(report["go_no_go_for_game_install"], "NO_GO")

    def test_unknown_module_marks_review_without_guessing_resolvability(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            pins=setup(root,modules=("kernel32.dll","SomeVendor.dll"))
            report=auditmod.audit(root,source_pins=pins)
            self.assertTrue(report["import_name_inventory_requires_review"])
            self.assertIn("somevendor.dll",report["non_allowlisted_import_module_candidates"])
            self.assertFalse(report["native_import_bindings_verified"])

    def test_self_import_of_version_dll_is_flagged(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            pins=setup(root,modules=("kernel32.dll","version.dll"))
            report=auditmod.audit(root,source_pins=pins)
            self.assertTrue(report["contains_version_dll_self_import"])
            self.assertTrue(report["import_name_inventory_requires_review"])

    def test_corrupted_import_name_rva_fails_closed(self):
        pe=bytearray(fake_pe())
        struct.pack_into("<I",pe,0x300+12,0xF0000000)
        with self.assertRaisesRegex(auditmod.PEImportError,"invalid_import_rva"):
            auditmod.pe_imports(bytes(pe))

    def test_invalid_pe_or_unterminated_descriptor_is_rejected(self):
        with self.assertRaises(auditmod.PEImportError):
            auditmod.pe_imports(b"not PE")
        data=bytearray(fake_pe())
        struct.pack_into("<I",data,0x98+120,0x1100)
        struct.pack_into("<I",data,0x98+124,20)
        with self.assertRaisesRegex(auditmod.PEImportError,"unterminated_import_descriptors"):
            auditmod.pe_imports(bytes(data))

    def test_tampered_pinned_proxy_source_fails_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            pins=setup(root)
            target=root/"MelonLoader/MelonLoader.Bootstrap/Proxy/ProxyResolver.cs"
            target.write_bytes(target.read_bytes()+b"\nUNPINNED")
            report=auditmod.audit(root,source_pins=pins)
            self.assertFalse(report["pinned_upstream_proxy_forwarding_SOURCE_verified"])
            self.assertTrue(report["import_name_inventory_requires_review"])

    def test_read_only_and_no_private_details_in_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            pins=setup(root)
            private=root/"native-candidate/Human_secret.txt"
            private.write_text("C:/Users/Human/secret")
            before={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob("*") if p.is_file()}
            report=auditmod.audit(root,source_pins=pins)
            after={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before,after)
            self.assertNotIn(str(root),json.dumps(report))
            self.assertNotIn("Human",json.dumps(report))
            self.assertFalse(report["wrote_to_game"])
            self.assertFalse(report["wrote_to_workspace"])

    def test_audit_mode_invokes_static_import_audit_with_no_copy(self):
        script=(ROOT/"compat/melonloader/Build-Native.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn('Join-Path $repoScriptDir "audit_native_imports.py"',script)
        body=script.split('if ($Mode -eq "Audit") {',1)[1].split(
            'Test-WasekuMSVC -Activate',1
        )[0]
        self.assertIn('Invoke-Verified py @("-3", $importAudit, "--workspace", $Workspace)',
                      body)
        self.assertNotIn("Copy-Item",body)
        self.assertEqual(script.count('Invoke-Verified py @("-3", $importAudit'),2)


if __name__ == "__main__":
    unittest.main()
