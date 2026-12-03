"""Synthetic tests for the pinned native MelonLoader bootstrap build gate."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat" / "melonloader" / "Build-Native.ps1"
MOD = ROOT / "compat" / "melonloader" / "audit_native.py"
spec = importlib.util.spec_from_file_location("waseku_native_auditor", MOD)
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def synthetic_pe(*, machine: int = 0x8664, exported: bool = True,
                 native_dll: bool = True) -> bytes:
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    o = 0x80
    data[o:o+4] = b"PE\x00\x00"
    struct.pack_into("<H", data, o+4, machine)
    struct.pack_into("<H", data, o+20, 240)
    struct.pack_into("<H", data, o+22, 0x2000 if native_dll else 0)
    struct.pack_into("<H", data, o+24, 0x20B if machine == 0x8664 else 0x10B)
    if machine == 0x8664:
        struct.pack_into("<I", data, o+24+108, 16)
        struct.pack_into("<II", data, o+24+112,
                         0x2000 if exported else 0, 0x100 if exported else 0)
    return bytes(data)


def make_fixture(workspace: Path) -> None:
    candidate = workspace / "native-candidate"
    (candidate / "MelonLoader/net6").mkdir(parents=True)
    (candidate / "version.dll").write_bytes(synthetic_pe())
    (candidate / "MelonLoader/net6/MelonLoader.NativeHost.dll").write_bytes(
        synthetic_pe(machine=0x14C)
    )
    manifest = {
        "Status": "NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED",
        "MelonLoaderSource": native.SOURCE_PIN,
        "TargetArchitecture": "win-x64",
        "NativeHostFramework": "net6",
        "BootstrapFramework": "net9",
        "DSInteropFixDependency": False,
        "GameFilesModified": False,
        "GameSavesWritten": False,
        "DeploymentApproved": False,
        "AbsolutePrivatePath": "C:\\FakeUser\\DataCenterSave",
    }
    (candidate / native.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")


class NativeCandidateTests(unittest.TestCase):
    def test_synthetic_valid_pe_still_no_go_for_installation(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            report = native.audit_native(workspace)
            self.assertTrue(report["native_candidate_file_inventory_verified"])
            self.assertFalse(report["installation_approved"])
            self.assertEqual(report["go_no_go_for_game_install"], "NO_GO")
            self.assertFalse(report["native_exports_correctness_verified"])
            self.assertFalse(report["game_launch_verified"])

    def test_missing_native_bootstrap_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            (workspace / "native-candidate/version.dll").unlink()
            report = native.audit_native(workspace)
            self.assertFalse(report["native_candidate_file_inventory_verified"])

    def test_wrong_machine_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            (workspace / "native-candidate/version.dll").write_bytes(
                synthetic_pe(machine=0x14C))
            report = native.audit_native(workspace)
            self.assertEqual(report["components"][0]["problem"],
                             "not_native_x64_pe32plus")

    def test_export_directory_missing_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            (workspace / "native-candidate/version.dll").write_bytes(
                synthetic_pe(exported=False))
            report = native.audit_native(workspace)
            self.assertEqual(report["components"][0]["problem"],
                             "missing_native_exports_directory")

    def test_failed_manifest_or_external_fix_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            path = workspace / "native-candidate" / native.MANIFEST
            data = json.loads(path.read_text())
            data["DeploymentApproved"] = True
            path.write_text(json.dumps(data))
            (workspace / "native-candidate/DS-InteropFix.dll").write_bytes(
                synthetic_pe())
            report = native.audit_native(workspace)
            self.assertFalse(report["manifest"]["ok"])
            self.assertFalse(report["native_candidate_file_inventory_verified"])
            self.assertEqual(report["forbidden_external_fix_filenames"],
                             ["DS-InteropFix.dll"])

    def test_audit_reads_only_and_redacts_absolute_paths(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            make_fixture(workspace)
            before = {p.relative_to(workspace).as_posix(): hashlib.sha256(
                p.read_bytes()).hexdigest() for p in workspace.rglob("*") if p.is_file()}
            report = native.audit_native(workspace)
            after = {p.relative_to(workspace).as_posix(): hashlib.sha256(
                p.read_bytes()).hexdigest() for p in workspace.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            self.assertNotIn(str(workspace), json.dumps(report))
            self.assertNotIn("FakeUser", json.dumps(report))
            self.assertFalse(report["game_files_modified"])
            self.assertFalse(report["game_saves_written"])

    def test_native_build_activates_msvc_before_compiling(self):
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('Join-Path $repoScriptDir "MSVCToolchain.ps1"', script)
        self.assertIn('Test-WasekuMSVC -Activate', script)
        self.assertLess(script.index('Test-WasekuMSVC -Activate'),
                        script.index('Invoke-Verified dotnet (@('))
        self.assertIn('if ($Mode -eq "Check") {\n    Test-WasekuMSVC', script)

    def test_msvc_multiline_boolean_operators_continue_after_operator(self):
        # PowerShell only continues multiline expressions after -and, not
        # before it; a leading -and caused its Missing closing ')' error.
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertNotRegex(helper, r"(?m)^\s+-and\b")
        self.assertIn('($existing.Count -eq $requiredTools.Count) -and', helper)
        self.assertIn('(-not [string]::IsNullOrWhiteSpace($env:INCLUDE))', helper)

    def test_msvc_uses_vswhere_require_component_and_vcvarsall(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertIn('Microsoft.VisualStudio.Component.VC.Tools.x86.x64', helper)
        self.assertIn("vswhere.exe", helper)
        self.assertIn("vcvarsall.bat", helper)
        self.assertIn('Get-MsvcToolPaths', helper)
        self.assertIn('"link.exe"', helper)
        self.assertIn('"rc.exe"', helper)
        self.assertIn('Hostx64', helper)

    def test_msvc_discovers_vs2026_without_vswhere_exe(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertIn('$vsVersions = @("18", "2022", "2019", "2017")', helper)
        self.assertIn('"Community", "Professional", "Enterprise", "BuildTools", "Insiders"', helper)
        self.assertIn('Microsoft Visual Studio/$version/$edition/VC/Auxiliary/Build/vcvarsall.bat', helper)
        self.assertIn('foreach ($root in $vsRoots)', helper)
        self.assertIn('VSINSTALLDIR', helper)
        self.assertNotIn("vswhere.exe is also missing", helper)

    def test_msvc_vswhere_failure_is_not_fatal_before_folder_fallback(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertIn('foreach ($vswherePath in ($vswhereCandidates | Select-Object -Unique))', helper)
        self.assertIn('if ($LASTEXITCODE -ne 0) {', helper)
        self.assertLess(helper.index('$vsVersions = @("18"'), helper.index('if (-not $vcvarsall)'))
        self.assertIn('Test-Path -LiteralPath $candidate -PathType Leaf', helper)

    def test_msvc_preflight_does_not_scan_entire_drive_or_download_binaries(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertNotIn('Get-ChildItem -Recurse', helper)
        self.assertNotIn('Invoke-WebRequest', helper)
        self.assertNotIn('Start-BitsTransfer', helper)
        self.assertNotIn('Install-Package', helper)
        self.assertIn('Installed VS x64 compiler/linker/Windows SDK found', helper)

    def test_msvc_changes_only_process_environment_in_build_mode(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertIn('if ($Activate)', helper)
        self.assertIn('SetEnvironmentVariable(', helper)
        self.assertIn('"Process"', helper)
        self.assertNotIn('"Machine"', helper)
        self.assertNotIn('"User"', helper)
        self.assertNotIn('setx ', helper)
        self.assertNotIn('winget ', helper)
        self.assertIn('No output from', helper)

    def test_msvc_missing_workload_has_install_instructions(self):
        helper = SCRIPT.with_name("MSVCToolchain.ps1").read_text(encoding="utf-8")
        self.assertIn('Visual Studio Installer -> Modify', helper)
        self.assertIn('Windows 10/11 SDK', helper)
        self.assertIn('Desktop development with C++', helper)

    def test_msvc_helper_pwsh_ast_parses_when_available(self):
        import shutil
        import subprocess
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("pwsh is unavailable on this test host")
        path = str(SCRIPT.with_name("MSVCToolchain.ps1")).replace("'", "''")
        command = (
            "$tokens=$null; $errors=$null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{path}', "
            "[ref]$tokens,[ref]$errors)|Out-Null; "
            "if($errors.Count){$errors|ForEach-Object{"
            "[Console]::Error.WriteLine($_.ToString())};exit 1};exit 0"
        )
        result = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, timeout=30
        )
        diagnostic = ((result.stderr or b"") + (result.stdout or b"")).decode(
            "utf-8", errors="replace"
        )
        self.assertEqual(result.returncode, 0, diagnostic)

    def test_build_script_targets_only_local_native_candidate(self):
        script = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('Join-Path $Workspace "native-candidate"', script)
        self.assertIn('StartsWith($localPrefix', script)
        self.assertIn('Build-Compat.ps1 -Mode Build', script)
        self.assertIn("MelonLoader.NativeHost/MelonLoader.NativeHost.csproj", script)
        self.assertIn("MelonLoader.Bootstrap/MelonLoader.Bootstrap.csproj", script)
        self.assertIn('"-f", "net9"', script)
        self.assertIn('Join-Path $native "version.dll"', script)
        self.assertNotIn("Copy-Item -Destination $game", script)
        self.assertIn("DeploymentApproved = $false", script)

    def test_build_script_pwsh_ast_parses_when_available(self):
        import shutil
        import subprocess
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("pwsh is unavailable on this test host")
        path = str(SCRIPT).replace("'", "''")
        command = (
            "$tokens=$null; $errors=$null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{path}', "
            "[ref]$tokens,[ref]$errors)|Out-Null; "
            "if($errors.Count){$errors|ForEach-Object{"
            "[Console]::Error.WriteLine($_.ToString())};exit 1};exit 0"
        )
        result = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, timeout=30
        )
        diagnostic = ((result.stderr or b"") + (result.stdout or b"")).decode(
            "utf-8", errors="replace"
        )
        self.assertEqual(result.returncode, 0, diagnostic)


if __name__ == "__main__":
    unittest.main()
