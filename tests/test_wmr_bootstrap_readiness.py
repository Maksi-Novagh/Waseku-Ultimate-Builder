"""Read-only WMR bootstrap preflight and loader restoration guardrails.

Synthetic/source tests; actual Windows loader provenance must be checked
with live_loader_smoke.py preflight, not assumed from file existence.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class BootstrapReadinessGuards(unittest.TestCase):
    def test_powershell_diagnostic_read_only_and_reports_both_states(self):
        src = read("runtime/Test-WmrBootstrap.ps1")
        for marker in (
            "wmr.bootstrap.preflight.v1",
            "game_loader_dll_present",
            "game_loader_proxy_present",
            "loader_state_phase",
            "loader_state_valid",
            "reversible_loader_ready",
            "workspace_staged_melonloader_dll_present",
            "workspace_native_proxy_present",
            "candidate_files_present_unverified",
            "may_review_reversible_prepare",
            "wmr_host_install_journal_present",
            "INCOMPLETE_OR_CONFLICTING_LOADER_SESSION_REVIEW_MANUALLY",
            "game_files_changed=$false",
            "data_center_saves_read_or_written=$false",
        ):
            self.assertIn(marker, src)
        for forbidden in (
            "Remove-Item", "Copy-Item", "Move-Item",
            "New-Item", "Set-Content", "Start-Process", "Invoke-Expression",
        ):
            self.assertNotIn(forbidden, src)

    def test_bootstrap_diagnostic_avoids_powershell_reserved_host_variable(self):
        src = read("runtime/Test-WmrBootstrap.ps1")
        self.assertIn("$wmrHostDllPresent = OneFile", src)
        self.assertIn("wmr_host_present=$wmrHostDllPresent", src)
        self.assertNotRegex(src, r"(?im)^\s*\$host\s*=")
        self.assertIn("error_phase=$phase", src)
        self.assertIn("exception_type=$exceptionType", src)
        self.assertIn("script_line=$errorLine", src)
        # Never echo exception text, which could contain private paths.
        self.assertNotIn("exception_message=$_.Exception.Message", src)

    def test_host_installer_preview_read_only_without_loader(self):
        src = read("runtime/Install-Wmr.ps1")
        preview_at = src.index("if ($Mode -eq 'Preview') {")
        # Install/Restore now share a mode-dependent $required list.
        required_loader_at = src.index("foreach($file in $required) {")
        self.assertLess(preview_at, required_loader_at)
        self.assertIn("exit 0", src[preview_at:required_loader_at])
        self.assertIn("$required = if ($Mode -eq 'Restore') { @($exe) }", src)
        self.assertIn("BLOCKED: no MelonLoader.dll", src)
        self.assertIn("runtime/Test-WmrBootstrap.ps1", src)
        self.assertIn("EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL", src)

    def test_conflicting_proxy_guard_is_consistent_across_tools(self):
        diagnostic = read("runtime/Test-WmrBootstrap.ps1")
        smoke = read("compat/melonloader/live_loader_smoke.py")
        installer = read("runtime/Install-Wmr.ps1")
        native = read("native/Wmr.Core/src/Operations.cpp")
        for name in ("winhttp.dll", "winmm.dll"):
            for src in (diagnostic, smoke, installer, native):
                self.assertIn(name, src)
        self.assertIn("ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW", diagnostic)
        self.assertIn("alternate_proxy_conflict=$alternateProxyConflict", diagnostic)
        self.assertIn("conflicting_proxy_files=$alternateProxies", diagnostic)
        self.assertIn("Get-FileHash -LiteralPath $path -Algorithm SHA256", diagnostic)
        self.assertIn("Get-AuthenticodeSignature -LiteralPath $path", diagnostic)
        self.assertIn("(-not $alternateProxyConflict)", diagnostic)
        self.assertIn("OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW", installer)
        self.assertIn('if ($Mode -eq \'Install\') {', installer)
        self.assertIn("OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW", smoke)
        self.assertIn('"conflicting_proxy_names"', smoke)
        self.assertIn('{"alternate_proxy_conflict", alternateProxyConflict}', native)
        self.assertIn('{"conflicting_proxy_names", alternateProxyNames}', native)
        self.assertIn("!alternateProxyConflict;", native)

    def test_hash_protected_host_restore_allowed_after_loader_removed(self):
        src = read("runtime/Install-Wmr.ps1")
        self.assertIn("$required = if ($Mode -eq 'Restore') { @($exe) }", src)
        self.assertIn("if ($Mode -eq 'Install') {", src)
        self.assertIn("WMR_HOST_FILE_CHANGED_REFUSE_DELETION", src)
        self.assertIn("WMR_HOST_FOLDER_CHANGED_REFUSE_DELETION", src)
        self.assertIn("Get-FileHash", src)
        self.assertNotIn("GameAssembly.dll", src)

    def test_host_build_explains_missing_reversible_loader(self):
        src = read("runtime/Build-Wmr.ps1")
        self.assertIn("MELONLOADER_NOT_DEPLOYED_IN_DATA_CENTER", src)
        self.assertIn("runtime\\Test-WmrBootstrap.ps1", src)
        self.assertIn('if (-not (Test-Path -LiteralPath $loaderDll -PathType Leaf))', src)

    def test_original_smoke_has_strict_read_only_provenance_preflight(self):
        src = read("compat/melonloader/live_loader_smoke.py")
        self.assertIn('choices=("preflight", "prepare", "report", "restore", "debug")', src)
        self.assertIn('if args.mode == "preflight":', src)
        self.assertIn("verify_candidate(workspace)", src)
        self.assertIn("PINNED_LOADER_CANDIDATE_VERIFIED_READ_ONLY", src)
        self.assertIn("WMR_HOST_PRESENT_USE_HOST_RESTORE_FIRST", src)
        self.assertIn("def restore_payload(game: Path) -> None:\n    refuse_live_wmr_host(game)", src)
        self.assertIn("def prepare_payload(game: Path, stage: Path, native: Path) -> None:", src)
        self.assertIn('BACKUP_ALREADY_PRESENT_REVIEW_BEFORE_RETRY', src)

    def test_native_cli_reports_presence_but_no_artifact_provenance(self):
        src = read("native/Wmr.Core/src/Operations.cpp")
        for marker in (
            '"melonloader_native_proxy_present"',
            '"reversible_loader_backup_present"',
            '"reversible_loader_state_phase"',
            '"reversible_loader_ready"',
            '"MELONLOADER_DLL_MISSING"',
            '"NATIVE_PROXY_DLL_MISSING"',
            '"REVERSIBLE_LOADER_STATE_UNVERIFIED"',
        ):
            self.assertIn(marker, src)
        tests = read("native/Wmr.Core/tests/CoreTests.cpp")
        self.assertIn('initial["blocker"] == "NATIVE_PROXY_DLL_MISSING"', tests)
        self.assertIn('loader["reversible_loader_ready"] == true', tests)

    def test_integration_docs_start_with_bootstrap_recovery_preflight(self):
        docs = read("docs/WMR_DATA_CENTER_INTEGRATION.md")
        self.assertIn("Test-WmrBootstrap.ps1", docs)
        self.assertIn("live_loader_smoke.py preflight", docs)
        self.assertIn("NE PAS", docs)
        self.assertIn("Install-Wmr.ps1 -Mode Restore", docs)


if __name__ == "__main__":
    unittest.main()
