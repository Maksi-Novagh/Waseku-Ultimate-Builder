"""Migration guardrails for native WMR Studio source.

These are structural regression checks; they do NOT replace CTest/MSVC.
Existing Python tools are retained until their native replacements pass
behavioral parity on the user's own Windows machine.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native"


def read(path):
    return (NATIVE / path).read_text(encoding="utf-8")


class NativeWmrStudioSourceTests(unittest.TestCase):
    def test_pinned_windows_sdk_and_json_release(self):
        manifest = read("Wmr.Studio/winapp.yaml")
        cmake = read("CMakeLists.txt")
        self.assertIn("version: 2.7.0", manifest)
        self.assertIn("Microsoft.Windows.CppWinRT", manifest)
        self.assertIn("3.0.260818.1", manifest)
        self.assertIn("nlohmann/json/releases/download/v3.12.0/json.tar.xz", cmake)
        self.assertIn("SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa", cmake)

    def test_bcrypt_used_for_native_windows_sha256(self):
        implementation = read("Wmr.Core/src/Util.cpp")
        self.assertIn("BCryptOpenAlgorithmProvider", implementation)
        self.assertIn("BCRYPT_SHA256_ALGORITHM", implementation)
        self.assertIn("BCryptHashData", implementation)
        self.assertIn("BCryptFinishHash", implementation)
        self.assertIn("MOVEFILE_REPLACE_EXISTING", implementation)
        self.assertNotIn("system(", implementation)

    def test_workshop_scanner_rejects_bad_manifests_and_never_loads_assemblies(self):
        src = read("Wmr.Core/src/Packages.cpp")
        for marker in ("ValidateEvents", "HashFile", "INVALID_MANIFEST_FIELDS",
                       "NOT_DATA_CENTER_WORKSHOP_OR_DEV_ROOT", "DUPLICATE_WMR_MOD_ID",
                       "EVENT_CAPABILITY_NOT_DECLARED", "code_execution_enabled"):
            self.assertIn(marker, src)
        self.assertNotIn("LoadLibrary(", src)
        self.assertNotIn("Assembly.Load", src)
        self.assertNotIn("ShellExecute", src)

    def test_native_approvals_require_consent_and_compare_fresh_package_hashes(self):
        src = read("Wmr.Core/src/Operations.cpp")
        for marker in ("EXPLICIT_MOD_APPROVAL_REQUIRED",
                       "WORKSHOP_PACKAGE_CHANGED_RESCAN_REQUIRED",
                       "enabled-before-", "hash_match_required",
                       "WMR_NATIVE_APPROVAL_UPDATED", "steam_subscription_verified"):
            self.assertIn(marker, src)
        self.assertIn("SafeMode", src)
        self.assertIn("only_wmr_packages_blocked", src)
        self.assertIn("legacy_melon_mods_may_still_load", src)

    def test_dev_sync_compares_typed_sha256_strings(self):
        src = read("Wmr.Core/src/DevSync.cpp")
        self.assertIn('state.at("manifest_sha256").get<std::string>()', src)
        self.assertIn('state.at("payload_sha256").get<std::string>()', src)
        self.assertIn('!state.at("manifest_sha256").is_string()', src)
        self.assertIn('!state.at("payload_sha256").is_string()', src)
        self.assertNotIn('HashFile(folder / "wmr.mod.json", 16384) != state.at("manifest_sha256")', src)

    def test_dev_sync_refuses_unowned_or_changed_folders(self):
        src = read("Wmr.Core/src/DevSync.cpp")
        for marker in ("DEV_MOD_NOT_OWNED_BY_WMR", "DEV_MOD_FILES_CHANGED",
                       "DEV_STAGE_HASH_MISMATCH", "wmr.devstate.json",
                       "SyncDeveloperPackage", "fs::rename(backup, target"):
            self.assertIn(marker, src)
        self.assertNotIn("GameAssembly.dll", src)
        self.assertNotIn(".save", src)

    def test_native_studio_focuses_on_mod_management(self):
        src = read("Wmr.Studio/main.cpp")
        for marker in ("Windows App SDK", "WinUI 3", "Vue générale", "Mes mods",
                       "Workshop", "Developer Center",
                       "Paramètres", "À propos", "WMR Studio", "Card("):
            self.assertIn(marker, src)
        self.assertIn("wmr::Scan", src)
        self.assertIn("wmr::ApplyApproval", src)
        self.assertIn("wmr::SafeMode", src)
        self.assertIn('L"Connexion au jeu"', src)
        self.assertIn("static constexpr int tabs=8;", src)
        self.assertNotIn('L"Ultimate Builder"', src)
        self.assertNotIn('L"Trainer"', src)
        self.assertIn("SaveSettings()", src)
        self.assertNotIn("subprocess", src)
        self.assertNotIn("CreateProcessW(", src)

    def test_winui_cppwinrt_primitives_events_and_error_string_types(self):
        src = read("Wmr.Studio/main.cpp")
        # These are the exact MSVC errors from the first Studio-only build:
        # C3779 for Button.Click / CheckBox.IsChecked/Checked/Unchecked.
        self.assertIn('#include <winrt/Microsoft.UI.Xaml.Controls.Primitives.h>', src)
        self.assertIn('hstring SafeError(std::exception const& error)', src)
        self.assertIn('return hstring{message};', src)
        self.assertIn('#undef GetCurrentTime', src)
        self.assertNotIn('std::wstring SafeError(', src)
        self.assertIn('toggle.Checked(', src)
        self.assertIn('toggle.Unchecked(', src)

    def test_winui_application_implementation_must_not_be_final(self):
        src = read("Wmr.Studio/main.cpp")
        # MSVC C2338: C++/WinRT implementation classes are extended by winrt::make.
        self.assertRegex(src, r"struct\s+StudioApp\s*:\s*x::ApplicationT<StudioApp,")
        self.assertNotRegex(src, r"struct\s+StudioApp\s+final\b")

    def test_winui_startup_tracing_tracks_each_window_stage(self):
        src = read("Wmr.Studio/main.cpp")
        for marker in (
            "void StartupTrace(std::wstring const& stage) noexcept",
            'L"startup.log"',
            'L"wWinMain.enter"',
            'L"wWinMain.COM-initialized"',
            'L"wWinMain.Application.Start.enter"',
            'L"StudioApp.OnLaunched.enter"',
            'L"StudioApp.window-created"',
            'L"StudioApp.shell-built"',
            'L"StudioApp.dashboard-rendered"',
            'L"StudioApp.window-activated"',
            'L"StudioApp.OnLaunched.WinRT-failure."',
        ):
            self.assertIn(marker, src)
        self.assertIn("OutputDebugStringW", src)
        self.assertIn("GetCurrentProcessId()", src)
        self.assertIn("MddBootstrapInitialize2(", src)

    def test_winui_diagnostic_script_checks_gui_process_before_declaring_crash(self):
        ps = read("Diagnose-Studio.ps1")
        self.assertIn("Get-Process -Name 'WMR-Studio'", ps)
        self.assertIn("Start-Process -FilePath $exe", ps)
        self.assertIn("$process.MainWindowHandle", ps)
        self.assertIn("$process.HasExited", ps)
        self.assertIn("$process.ExitCode", ps)
        self.assertIn("Get-WinEvent", ps)
        self.assertIn("WMR\\Studio\\startup.log", ps)
        self.assertNotIn("Stop-Process", ps)
        self.assertNotIn("Install-Wmr.ps1 -Mode Install", ps)

    def test_winui_single_instance_reactivates_only_same_executable_window(self):
        src = read("Wmr.Studio/main.cpp")
        self.assertIn("class SingleStudioInstance final", src)
        self.assertIn("SingleStudioInstance singleInstance;", src)
        self.assertIn("singleInstance.AlreadyRunning()", src)
        self.assertIn("RaiseExistingStudioWindow()", src)
        self.assertIn("QueryFullProcessImageNameW", src)
        self.assertIn("GetWindowThreadProcessId", src)
        self.assertIn("_wcsicmp(path, state->imagePath.c_str()) == 0", src)
        self.assertIn("ShowWindowAsync(lookup.handle, SW_RESTORE)", src)
        self.assertIn("SetForegroundWindow(lookup.handle)", src)
        self.assertIn("FlashWindowEx(&flash)", src)
        self.assertIn("wWinMain.second-instance-detected", src)
        self.assertNotIn("TerminateProcess(", src)

    def test_native_builder_refuses_game_mutations(self):
        src = read("Wmr.Core/src/Operations.cpp")
        self.assertIn("designer_room_protected", src)
        self.assertIn('{"placement_enabled", false}', src)
        self.assertIn("current_occupancy_verified", src)
        self.assertIn("legacy_plugins_may_remain_active", src)
        self.assertNotIn("CheatInsertRack(", src)
        self.assertNotIn("InstantiateRack(", src)

    def test_build_only_script_has_ctest_and_winapp_restore(self):
        script = read("Build-Native.ps1")
        self.assertIn("winapp restore", script)
        self.assertIn("Visual Studio 18 2026", script)
        self.assertIn("ctest --test-dir", script)
        self.assertIn("NATIVE_TESTS_FAILED", script)
        self.assertNotIn("Install-Wmr.ps1 -Mode Install", script)
        self.assertNotIn("GameAssembly.dll", script)

    def test_native_profiles_are_private_and_not_coop_proof(self):
        profiles = read("Wmr.Core/src/Profiles.cpp")
        cli = read("Wmr.Cli/main.cpp")
        ui = read("Wmr.Studio/main.cpp")
        self.assertIn('"REDACTED_PORTABLE_PROFILE"', profiles)
        self.assertIn('"profile_paths_redacted", true', profiles)
        self.assertIn('"automatic_online_compatibility_proven", false', profiles)
        self.assertIn('"actual_melon_mods_compared", false', profiles)
        self.assertIn('"cannot_attribute_native_crash_from_log_alone", true', profiles)
        self.assertIn('if (command == "profile-export")', cli)
        self.assertIn('if (command == "profile-compare")', cli)
        self.assertIn('if (command == "crash-check")', cli)
        self.assertIn('L"Profils & Coop"', ui)
        self.assertIn('m_peerProfile', ui)
        self.assertIn('wmr::ExportProfile', ui)
        self.assertIn('wmr::DiagnoseStartup', ui)

    def test_cpp_core_includes_profile_suite_and_no_game_write(self):
        cmake = read("CMakeLists.txt")
        tests = read("Wmr.Core/tests/CoreTests.cpp")
        self.assertIn("Wmr.Core/src/Profiles.cpp", cmake)
        self.assertIn("TestProfilesAndCrashDiagnostics()", tests)
        self.assertIn("8 regression suites PASS", tests)
        self.assertNotIn("GameAssembly.dll", read("Wmr.Core/src/Profiles.cpp"))
        self.assertNotIn("InstantiateRack(", read("Wmr.Core/src/Profiles.cpp"))

    def test_native_cpp_test_suites_cover_all_safety_workflows(self):
        src = read("Wmr.Core/tests/CoreTests.cpp")
        for marker in ("TestScanner()", "TestEventsValidation()",
                       "TestExplicitApprovals()", "TestSafeMode()",
                       "TestLocalDeveloperSync()", "TestLegacyAndAtlasReadOnly()"):
            self.assertIn(marker, src)
        self.assertIn("wmr::Scan", src)

    def test_migration_document_admits_partial_python_parity(self):
        doc = (ROOT / "docs/WMR_NATIVE_STUDIO.md").read_text(encoding="utf-8")
        self.assertIn("À migrer", doc)
        self.assertIn("NRBF", doc)
        self.assertIn("compat/melonloader/*.py", doc)
        self.assertIn("Ne supprime pas les programmes Python", doc)


if __name__ == "__main__":
    unittest.main()
