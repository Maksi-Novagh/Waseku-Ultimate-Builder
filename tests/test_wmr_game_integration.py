"""Data Center native bridge source and safety regression guards.

No filesystem changes to the game, Steam launch, Unity injection or mod
execution. MSVC/.NET6/actual game integration must still be validated on
the user's Windows Steam installation.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class WmrGameBridgeContracts(unittest.TestCase):
    def test_dotnet_host_heartbeat_is_bounded_and_versioned(self):
        bridge = source("runtime/Wmr.Host/StudioBridge.cs")
        for marker in (
            'private const long BridgeIntervalMs = 1000',
            '"wmr.bridge.status.v1"',
            '"wmr.bridge.command.v1"',
            '[JsonPropertyName("game_app_id")]',
            '[JsonPropertyName("utc_ms")]',
            '[JsonPropertyName("pid")]',
            '[JsonPropertyName("managed_mods")]',
            '[JsonPropertyName("event_packs")]',
            '[JsonPropertyName("last_request_id")]',
            '[JsonPropertyName("last_request_result")]',
            'File.Move(temporary, path, true)',
            'BridgeWriteStatus("RUNNING")',
            'BridgeWriteStatus("STOPPED")',
        ):
            self.assertIn(marker, bridge)

    def test_runtime_hook_runs_on_main_thread_and_reports_shutdown(self):
        host = source("runtime/Wmr.Host/Loader.cs")
        trainer = source("runtime/Wmr.Host/Trainer.cs")
        self.assertIn("public override void OnUpdate()", host)
        self.assertIn("BridgeTick();", host)
        self.assertIn("public override void OnDeinitializeMelon()", trainer)
        self.assertIn("BridgeShutdown();", trainer)

    def test_bridge_commands_do_not_bypass_approval_or_allow_trainer_actions(self):
        bridge = source("runtime/Wmr.Host/StudioBridge.cs")
        self.assertIn('parsed.Action != "refresh_approved_mods"', bridge)
        self.assertIn("UNSUPPORTED_ACTION", bridge)
        self.assertIn("RefreshApprovedMods();", bridge)
        self.assertIn("if (_wmrSafeMode)", bridge)
        self.assertIn("INVALID_JSON", bridge)
        self.assertIn("File.Delete(commandFile)", bridge)
        self.assertNotIn("TrainerSetSpeed(", bridge)
        self.assertNotIn("SaveGame", bridge)
        self.assertNotIn("GameAssembly.dll", bridge)
        self.assertNotIn("Process.Start(", bridge)
        self.assertNotIn("Assembly.Load", bridge)
        self.assertNotIn("Instantiate(", bridge)

    def test_cplusplus_bridge_requires_real_data_center_process(self):
        native = source("native/Wmr.Core/src/GameBridge.cpp")
        for marker in (
            "QueryFullProcessImageNameW",
            "PROCESS_QUERY_LIMITED_INFORMATION",
            "_wcsicmp(image, expected.c_str()) == 0",
            "MaxHeartbeatAgeMs = 7000",
            "MaxFutureSkewMs = 2000",
            'state == "RUNNING" && recent && processVerified',
            '"GAME_PROCESS_NOT_VERIFIED"',
            '"STALE_HEARTBEAT"',
            '"UNSAFE_GAME_BRIDGE_DIRECTORY"',
            '"wmr.bridge.status.v1"',
        ):
            self.assertIn(marker, native)
        self.assertNotIn("PROCESS_ALL_ACCESS", native)
        self.assertNotIn("WriteProcessMemory", native)

    def test_hot_reload_command_requires_explicit_consent_and_hash_lock(self):
        native = source("native/Wmr.Core/src/GameBridge.cpp")
        for marker in (
            "EXPLICIT_HOT_RELOAD_REQUEST_REQUIRED",
            "DATA_CENTER_HOST_NOT_CONNECTED",
            "WMR_SAFE_MODE_BLOCKS_HOT_RELOAD",
            "NO_APPROVED_WMR_LOCK",
            "hash_match_required",
            "GAME_BRIDGE_COMMAND_PENDING",
            '"refresh_approved_mods"',
            'detail::AtomicWriteNew(commandFile',
            '"new_code_approved", false',
            '"game_saves_changed", false',
        ):
            self.assertIn(marker, native)
        self.assertNotIn("CreateRemoteThread", native)

    def test_studio_exposes_connection_and_manual_hot_reload(self):
        ui = source("native/Wmr.Studio/main.cpp")
        self.assertIn("static constexpr int tabs=10;", ui)
        self.assertIn('L"Connexion au jeu"', ui)
        self.assertIn("void GameConnection()", ui)
        self.assertIn("wmr::ReadGameBridgeStatus", ui)
        self.assertIn("wmr::RequestGameApprovedRefresh", ui)
        self.assertIn("reloadButton.IsEnabled(connected && !safeMode)", ui)
        self.assertIn("MB_YESNO|MB_ICONWARNING|MB_DEFBUTTON2", ui)
        self.assertIn("Mods C#", ui)
        self.assertIn("Packs JSON", ui)
        self.assertIn("Installer WMR Host", source("docs/WMR_DATA_CENTER_INTEGRATION.md"))

    def test_bridge_commands_cannot_overwrite_an_existing_request(self):
        util = source("native/Wmr.Core/src/Util.cpp")
        bridge = source("native/Wmr.Core/src/GameBridge.cpp")
        self.assertIn("void AtomicWriteNew(", util)
        self.assertIn("OUTPUT_ALREADY_EXISTS_OR_UNSAFE", util)
        self.assertIn("MOVEFILE_WRITE_THROUGH", util)
        self.assertIn("ATOMIC_CREATE_NEW_FAILED", util)
        self.assertIn("detail::AtomicWriteNew(commandFile", bridge)
        self.assertNotIn("detail::AtomicWrite(commandFile", bridge)

    def test_native_cli_and_cmake_include_game_bridge(self):
        cmake = source("native/CMakeLists.txt")
        cli = source("native/Wmr.Cli/main.cpp")
        tests = source("native/Wmr.Core/tests/CoreTests.cpp")
        self.assertIn("Wmr.Core/src/GameBridge.cpp", cmake)
        self.assertIn('if (command == "game-bridge")', cli)
        self.assertIn('if (command == "game-reload")', cli)
        self.assertIn("TestGameBridgeRejectsMissingStaleAndUnverifiedProcess()", tests)
        self.assertIn("8 regression suites PASS", tests)

    def test_host_installer_is_once_and_rollback_protected(self):
        install = source("runtime/Install-Wmr.ps1")
        self.assertIn("[string]$Mode = 'Preview'", install)
        self.assertIn("'Install', 'Restore'", install)
        self.assertIn("EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL", install)
        self.assertIn("REQUIRED_REVERSIBLE_LOADER_FILE_MISSING", install)
        self.assertIn("$target = Join-Path $mods 'Wmr.Host'", install)
        self.assertIn("'manifest.json'", install)
        self.assertIn("WMR_HOST_FILE_CHANGED_REFUSE_DELETION", install)
        self.assertIn("Get-FileHash", install)
        self.assertNotIn("GameAssembly.dll", install)
        self.assertNotIn("global-metadata.dat", install)

if __name__ == "__main__":
    unittest.main()
