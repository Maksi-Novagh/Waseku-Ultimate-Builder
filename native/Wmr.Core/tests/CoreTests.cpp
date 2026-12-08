#include <wmr/Core.h>
#include <chrono>
#include <fstream>
#include <functional>
#include <iostream>
#include <string>
#include <stdexcept>

namespace fs = std::filesystem;
using wmr::Json;

namespace {
    void Require(bool condition, const char* message) {
        if (!condition) throw std::runtime_error(message);
    }

    template<typename Fn>
    void ShouldFail(Fn action, const char* label) {
        try {
            action();
        } catch (const wmr::Error&) {
            return;
        }
        throw std::runtime_error(label);
    }

    void Write(const fs::path& path, const std::string& data) {
        fs::create_directories(path.parent_path());
        std::ofstream out(path, std::ios::binary);
        Require(static_cast<bool>(out), "fixture create failed");
        out << data;
        Require(static_cast<bool>(out), "fixture write failed");
    }

    struct Fixture {
        fs::path root;
        fs::path game;
        fs::path workshop;
        explicit Fixture() {
            root = fs::temp_directory_path() /
                 ("wmr-cpp-test-" + std::to_string(
                     std::chrono::steady_clock::now().time_since_epoch().count()));
            game = root / "Data Center";
            workshop = root / "steamapps/workshop/content/4170200";
            fs::create_directories(game / "UserData");
            fs::create_directories(game / "Mods");
            fs::create_directories(game / "Plugins");
            fs::create_directories(workshop);
            Write(game / "Data Center.exe", "fixture, never executed");
            Write(game / "MelonLoader/net6/MelonLoader.dll", "fixture, never loaded");
        }
        ~Fixture() {
            std::error_code ec;
            fs::remove_all(root, ec);
        }

        fs::path Managed(const std::string& itemId = "1001") const {
            auto dir = workshop / itemId;
            fs::create_directories(dir);
            Write(dir / "wmr.mod.json", Json({
                {"schema", "wmr.mod.v1"},
                {"id", "example.hello"},
                {"name", "Hello Data Center"},
                {"version", "0.1.0"},
                {"runtime_api", 1},
                {"entry_assembly", "Hello.dll"},
                {"entry_type", "Wmr.Sample.HelloMod"},
                {"capabilities", Json::array({"logging", "events.scene"})}
            }).dump());
            Write(dir / "Hello.dll", "not a real DLL, no execution");
            return dir;
        }
        fs::path Events(const std::string& itemId = "2001") const {
            auto dir = workshop / itemId;
            fs::create_directories(dir);
            Write(dir / "wmr.mod.json", Json({
                {"schema", "wmr.events.v1"},
                {"id", "example.events"},
                {"name", "No-code events"},
                {"version", "0.1.0"},
                {"runtime_api", 1},
                {"entry_data", "events.json"},
                {"capabilities", Json::array({"logging", "events.scene"})}
            }).dump());
            Write(dir / "events.json", Json({
                {"schema", "wmr.events.v1"},
                {"on_load", Json::array({"Hello!"})},
                {"on_scene_loaded", Json::array({"Scene: {scene}"})},
                {"on_interval", Json::array()},
                {"interval_seconds", 60}
            }).dump());
            return dir;
        }
    };

    void TestScanner() {
        Fixture f;
        f.Managed();
        f.Events();
        Write(f.workshop / "3001/LegacyMelon.dll", "not a WMR mod");
        auto inventory = wmr::Scan(f.workshop);
        Require(inventory.inspectedFolders == 3, "Workshop item count");
        Require(inventory.packages.size() == 2, "WMR package count");
        Require(inventory.rejected.empty(), "unexpected rejections");
        Require(wmr::InventoryJson(inventory)["code_execution_enabled"] == false,
                "discovery must never execute packages");
        Require(inventory.sourceType == "steam-workshop-folder", "Steam source type");
        ShouldFail([&] { wmr::Scan(f.root); }, "unrelated folder accepted");
    }

    void TestEventsValidation() {
        Fixture f;
        const auto folder = f.Events();
        auto events = wmr::ReadJson(folder / "events.json");
        wmr::ValidateEvents(events);
        events["on_load"] = Json::array({"{eval()}"});
        ShouldFail([&] { wmr::ValidateEvents(events); },
                   "unsafe event placeholder accepted");
        events["on_load"] = Json::array({"okay"});
        events["interval_seconds"] = 1;
        ShouldFail([&] { wmr::ValidateEvents(events); },
                   "sub-10-second interval accepted");
        events["interval_seconds"] = 60;
        events["unknown_action"] = "run DLL";
        ShouldFail([&] { wmr::ValidateEvents(events); },
                   "unknown event action accepted");
    }

    void TestExplicitApprovals() {
        Fixture f;
        f.Managed();
        f.Events();
        auto scanned = wmr::Scan(f.workshop);
        auto lock = wmr::PreviewApproval(scanned, {"1001", "2001"});
        Require(lock["hash_match_required"] == true, "approval hash missing");
        Require(lock["enabled"].size() == 2, "approval count");
        Require(lock["enabled"][0]["kind"].is_string(), "kind missing");
        ShouldFail([&] {
            wmr::ApplyApproval(f.game, scanned, {"1001"}, false);
        }, "approval without consent accepted");
        const auto result = wmr::ApplyApproval(f.game, scanned, {"1001"}, true);
        Require(result["no_dlls_copied"] == true, "approval copied DLL");
        Require(!fs::exists(f.game / "Mods/Hello.dll"), "DLL unexpectedly installed");
        const auto file = f.game / "UserData/Wmr/enabled.json";
        Require(fs::is_regular_file(file), "no lock written");
        Require(wmr::ReadJson(file)["enabled"].size() == 1, "lock did not match selection");
        Write(f.workshop / "1001/Hello.dll", "updated bytes are not approved");
        ShouldFail([&] { wmr::ApplyApproval(f.game, scanned, {"1001"}, true); },
                   "hash change was silently approved");
        auto rescanned = wmr::Scan(f.workshop);
        wmr::ApplyApproval(f.game, rescanned, {"1001"}, true);
        int backups = 0;
        for (auto& entry : fs::directory_iterator(f.game / "UserData/Wmr"))
            if (wmr::Utf8(entry.path().filename()).starts_with("enabled-before-")) ++backups;
        Require(backups == 1, "missing explicit prior lock backup");
    }

    void TestSafeMode() {
        Fixture f;
        const auto initial = wmr::Preflight(f.game);
        Require(initial["reversible_loader_ready"] == false,
                "missing native proxy/state incorrectly marked ready");
        Require(initial["blocker"] == "NATIVE_PROXY_DLL_MISSING",
                "missing native proxy not reported");
        Write(f.game / "version.dll", "fixture only");
        Write(f.game / ".waseku-live-loader-backup/state.json",
              Json({{"schema", 1}, {"phase", "installed"}}).dump());
        const auto loader = wmr::Preflight(f.game);
        Require(loader["reversible_loader_ready"] == true,
                "reversible fixture state was not recognized");
        Require(loader["blocker"] == "WMR_HOST_NOT_INSTALLED",
                "Host absence should remain independent of loader presence");
        for (const auto* proxyName : {"winhttp.dll", "winmm.dll"}) {
            const auto proxyFile = f.game / proxyName;
            Write(proxyFile, "synthetic alternate loader proxy");
            const auto conflict = wmr::Preflight(f.game);
            Require(conflict["alternate_proxy_conflict"] == true,
                    "alternate proxy conflict not detected");
            Require(conflict["reversible_loader_ready"] == false,
                    "clean loader reported with conflicting proxy");
            Require(conflict["blocker"] == "ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW",
                    "alternate proxy blocker not reported");
            Require(conflict["launcher_can_boot_wmr"] == false,
                    "unsafe launcher preflight accepted alternate proxy");
            fs::remove(proxyFile);
        }
        for (const auto* marker : {"winmm.dllk", "OnlineFix64.dll",
                                   "OnlineFix.ini", "dlllist.txt"}) {
            const auto path = f.game / marker;
            Write(path, "synthetic dormant loader artifact, never executed");
            const auto report = wmr::Preflight(f.game);
            Require(report["alternate_proxy_conflict"] == false,
                    "dormant artifact misrepresented as active proxy");
            Require(report["third_party_loader_conflict"] == true,
                    "third-party loader artifact was missed");
            Require(report["third_party_loader_artifacts"].size() == 1,
                    "wrong artifact inventory size");
            Require(report["reversible_loader_ready"] == false,
                    "third-party remnant allowed loader to appear ready");
            Require(report["blocker"] == "THIRD_PARTY_LOADER_FILES_REQUIRES_REVIEW",
                    "third-party loader remnant was not a hard stop");
            Require(report["launcher_can_boot_wmr"] == false,
                    "third-party loader remnant allowed a bootstrap");
            fs::remove(path);
        }
        ShouldFail([&] { wmr::SafeMode(f.game, true, false); },
                   "safe mode enabled without consent");
        auto result = wmr::SafeMode(f.game, true, true);
        Require(result["legacy_melon_mods_may_still_load"] == true,
                "claimed to disable old Melon mods");
        Require(wmr::Preflight(f.game)["safe_mode"] == true, "safe mode marker missing");
        wmr::SafeMode(f.game, false, true);
        Require(wmr::Preflight(f.game)["safe_mode"] == false, "safe marker still present");
        Write(f.game / "UserData/Wmr/safe-mode.flag", "somebody else's marker");
        ShouldFail([&] { wmr::SafeMode(f.game, false, true); },
                   "unknown marker deleted");
    }

    void TestLocalDeveloperSync() {
        Fixture f;
        const auto source = f.Managed();
        auto created = wmr::SyncDeveloperPackage(
            f.game, source / "wmr.mod.json", source / "Hello.dll", "9001");
        Require(created["approved"] == false, "dev sync silently approved code");
        const auto root = f.game / "UserData/Wmr/DevMods";
        Require(wmr::Scan(root).packages.size() == 1, "local package unreadable");
        Require(!fs::exists(f.game / "Mods/Hello.dll"), "dev sync installed a Melon mod");
        Write(source / "Hello.dll", "new version to hot reload");
        auto changed = wmr::SyncDeveloperPackage(
            f.game, source / "wmr.mod.json", source / "Hello.dll", "9001");
        Require(created["sha256"] != changed["sha256"], "dev update was not replaced");
        // Malformed ownership journals must be refused without overwriting files.
        // This is a regression for the MSVC C7692 JSON-vs-string comparison.
        const auto stateFile = root / "9001/wmr.devstate.json";
        const auto originalState = wmr::ReadJson(stateFile);
        auto invalidState = originalState;
        invalidState["manifest_sha256"] = 42;
        Write(stateFile, invalidState.dump());
        ShouldFail([&] {
            wmr::SyncDeveloperPackage(
                f.game, source / "wmr.mod.json", source / "Hello.dll", "9001");
        }, "non-string manifest hash was accepted");
        Require(wmr::ReadJson(stateFile)["manifest_sha256"] == 42,
                "corrupt state was overwritten instead of refused");
        Write(stateFile, originalState.dump());
        Write(root / "9001/user.txt", "a user-owned extra");
        ShouldFail([&] {
            wmr::SyncDeveloperPackage(
                f.game, source / "wmr.mod.json", source / "Hello.dll", "9001");
        }, "edited user directory was overwritten");
        Require(fs::exists(root / "9001/user.txt"), "user file destroyed");
    }

    void TestGameBridgeRejectsMissingStaleAndUnverifiedProcess() {
        Fixture f;
        const auto initial = wmr::ReadGameBridgeStatus(f.game);
        Require(initial["connected"] == false, "missing WMR Host was called online");
        Require(initial["status_present"] == false, "missing heartbeat reported as present");
        ShouldFail([&] {
            wmr::RequestGameApprovedRefresh(f.game, false);
        }, "Studio refresh unexpectedly accepted without consent");
        ShouldFail([&] {
            wmr::RequestGameApprovedRefresh(f.game, true);
        }, "Studio refresh unexpectedly accepted with no live Host");

        Write(f.game / "Mods/Wmr.Host/Wmr.Host.dll", "fixture, not executable");
        const auto bridge = f.game / "UserData/Wmr/Bridge/status.json";
        Write(bridge, Json({
            {"schema","wmr.bridge.status.v1"},
            {"game_app_id","4170200"},
            {"host_version","0.2.0"},
            {"pid",1},
            {"utc_ms",1},
            {"status","RUNNING"},
            {"safe_mode",false},
            {"managed_mods",0},
            {"event_packs",0},
            {"hub_gui_ok",true},
            {"last_request_id",""},
            {"last_request_result","NONE"}
        }).dump());

        auto stale = wmr::ReadGameBridgeStatus(f.game);
        Require(stale["host_installed"] == true, "host folder undetected");
        Require(stale["status_present"] == true, "heartbeat file undetected");
        Require(stale["connected"] == false, "stale heartbeat trusted");
        Require(stale["status_reason"] == "STALE_HEARTBEAT", "stale reason missing");
        auto fresh = wmr::ReadJson(bridge);
        const auto now = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        fresh["utc_ms"] = now;
        Write(bridge, fresh.dump());
        auto fake = wmr::ReadGameBridgeStatus(f.game);
        Require(fake["heartbeat_recent"] == true, "fresh fixture incorrectly stale");
        Require(fake["connected"] == false, "unverified process falsely trusted");
        Require(fake["game_process_verified"] == false,
                "fixture PID unexpectedly matched Data Center executable");
        ShouldFail([&] {
            wmr::RequestGameApprovedRefresh(f.game, true);
        }, "queued a hot reload without verified running game process");
        Require(!fs::exists(bridge.parent_path() / "command.json"),
                "unverified process generated executable bridge command");
        fresh["game_app_id"] = "9999";
        Write(bridge, fresh.dump());
        ShouldFail([&] {
            wmr::ReadGameBridgeStatus(f.game);
        }, "wrong Steam AppID was trusted");

        // A leftover JSON heartbeat with the correct AppID must not
        // impersonate an installed Host after its own DLL was removed.
        fresh["game_app_id"] = "4170200";
        Write(bridge, fresh.dump());
        fs::remove(f.game / "Mods/Wmr.Host/Wmr.Host.dll");
        const auto uninstalled = wmr::ReadGameBridgeStatus(f.game);
        Require(uninstalled["host_installed"] == false,
                "missing Host DLL reported as installed");
        Require(uninstalled["connected"] == false,
                "orphan heartbeat reported as connected");
        Require(uninstalled["status_reason"] == "HOST_DLL_NOT_INSTALLED",
                "orphan heartbeat did not report absent Host");
    }

    void TestProfilesAndCrashDiagnostics() {
        Fixture f;
        f.Managed();
        auto inventory = wmr::Scan(f.workshop);
        wmr::ApplyApproval(f.game, inventory, {"1001"}, true);
        const auto first = f.root / "friend-a.json";
        const auto second = f.root / "friend-b.json";
        const auto exported = wmr::ExportProfile(f.game, first);
        Require(exported["profile_paths_redacted"] == true, "private paths not redacted");
        const auto profile = wmr::ReadJson(first);
        Require(profile["approved_lock"]["workshop_root"] == "REDACTED_PORTABLE_PROFILE",
                "profile contains a private Steam path");
        Write(f.workshop / "1001/Hello.dll", "the second user has updated the mod");
        inventory = wmr::Scan(f.workshop);
        wmr::ApplyApproval(f.game, inventory, {"1001"}, true);
        wmr::ExportProfile(f.game, second);
        const auto mismatched = wmr::CompareProfiles(first, second);
        Require(mismatched["difference_count"] == 1, "changed hashes not detected");
        Require(mismatched["automatic_online_compatibility_proven"] == false,
                "profile comparison claims verified coop support");
        const auto equal = wmr::CompareProfiles(first, first);
        Require(equal["difference_count"] == 0, "identical profiles differ");

        Write(f.game / "MelonLoader/Latest.log",
              "[WMR] Host initialized\n[WMR] mod disabled: callback failed\n"
              "System.Exception: synthetic failure\n");
        const auto crash = wmr::DiagnoseStartup(f.game);
        Require(crash["wmr_load_failure_markers"] == 1,
                "WMR failure in logs not detected");
        Require(crash["safe_mode_recommended_for_repeated_wmr_failures"] == true,
                "Safe Mode hint missing");
        Require(crash["cannot_attribute_native_crash_from_log_alone"] == true,
                "falsely attributed a crash");
        Require(crash["game_files_modified"] == false,
                "diagnostic mutated game files");
    }

    void TestLegacyModsReadOnly() {
        Fixture f;
        Write(f.game / "Mods/Existing.dll", "legacy mod fixture");
        Write(f.game / "Plugins/ExistingPlugin.dll", "legacy plugin fixture");
        auto legacy = wmr::InspectExistingLegacy(f.game);
        Require(legacy["mods_file_count"] == 1, "Mods not found");
        Require(legacy["plugins_file_count"] == 1, "Plugins not found");
        Require(legacy["assemblies_executed"] == false, "legacy code execution");
        Require(legacy["melon_metadata_verified"] == false, "false compatibility claim");

    }
    void TestOfflineMapSnapshot() {
        Fixture f;
        const auto snapshotFile = f.root / "wub-synthetic-map.json";
        const Json initial = {
            {"schema", "wub.map.snapshot.v1"},
            {"origin", "synthetic"},
            {"game_build_fingerprint", "synthetic"},
            {"scene_id", "WUB_MapTest"},
            {"captured_utc", "2026-12-07T11:00:00Z"},
            {"coordinate_system", "unity-local-y-up"},
            {"bounds", {{"min", Json::array({-10, -1, -10})},
                        {"max", Json::array({10, 9, 10})}}},
            {"floors", Json::array({
                {{"id", "f0"}, {"label", "Ground floor"}, {"y", 0}},
                {{"id", "f1"}, {"label", "Upper floor"}, {"y", 5}}
            })},
            {"boxes", Json::array({
                {{"id", "floor-a"}, {"floor_id", "f0"}, {"kind", "floor"},
                 {"center", Json::array({0, 0, 0})},
                 {"size", Json::array({16, 0.2, 16})}},
                {{"id", "rack-a"}, {"floor_id", "f0"}, {"kind", "rack"},
                 {"center", Json::array({1, 1, 1})},
                 {"size", Json::array({1, 2, 1})}},
                {{"id", "rack-b"}, {"floor_id", "f1"}, {"kind", "rack"},
                 {"center", Json::array({2, 6, 2})},
                 {"size", Json::array({1, 2, 1})}}
            })}
        };
        Write(snapshotFile, initial.dump());
        const auto result = wmr::InspectMapSnapshot(snapshotFile);
        Require(result["schema"] == "wub.map.summary.v1", "unexpected map summary schema");
        Require(result["box_count"] == 3, "missing map boxes");
        Require(result["floors"].size() == 2, "wrong map floor count");
        Require(result["offline_geometry_only"] == true, "offline-only marker missing");
        Require(result["teleport_available"] == false, "map invented teleport support");
        Require(result["live_player_position_available"] == false,
                "map invented live-player support");
        Require(result["snapshot_sha256"].get<std::string>().size() == 64,
                "snapshot sha256 missing");
        Require(wmr::ReadJson(snapshotFile) == initial, "read-only map check modified file");
        Require(!fs::exists(f.game / "UserData/Wmr/maps"), "map wrote to game");

        auto bad = initial;
        bad["player_position"] = Json::array({0, 0, 0});
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "unsafe player field accepted");
        bad = initial;
        bad["floors"].push_back(bad["floors"][0]);
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "duplicate floor accepted");
        bad = initial;
        bad["boxes"][1]["floor_id"] = "missing";
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "unknown map floor accepted");
        bad = initial;
        bad["boxes"][1]["size"][0] = -1;
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "negative box dimension accepted");
        bad = initial;
        bad["boxes"][1]["center"][0] = 100000;
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "out-of-bounds box accepted");
        bad = initial;
        bad["origin"] = "observed-local";
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "local capture without build fingerprint accepted");
        bad = initial;
        bad["boxes"].push_back(bad["boxes"][0]);
        ShouldFail([&] { wmr::ValidateMapSnapshot(bad); },
                   "duplicate box id accepted");
    }

    void TestSteamDiscoveryIsReadOnly() {
        Fixture f;
        const auto steam = f.root / "SteamFixture";
        const auto library = f.root / "SecondaryLibrary";
        const auto game = library / "steamapps/common/Data Center";
        const auto executable = game / "Data Center.exe";
        Write(executable, "synthetic Data Center executable, never executed");
        fs::create_directories(library / "steamapps/workshop/content/4170200");
        const auto config = steam / "steamapps/libraryfolders.vdf";
        const auto vdf = std::string("\"libraryfolders\"\n{\n"
            "\"1\"\n{\n\"path\" \"") +
            wmr::Utf8(library) + "\"\n}\n}\n";
        Write(config, vdf);
        const auto result = wmr::DiscoverDataCenterFromSteamRoot(steam);
        Require(result["schema"] == "wub.game-discovery.v1", "game discovery schema");
        Require(result["found"] == true, "Steam secondary library missed");
        Require(result["game_dir"] == wmr::Utf8(fs::canonical(game)),
                "wrong Data Center directory");
        Require(result["workshop_dir"] ==
                wmr::Utf8(fs::canonical(library / "steamapps/workshop/content/4170200")),
                "wrong Workshop directory");
        Require(result["searched_libraries"] == 2, "wrong Steam library count");
        Require(result["game_files_modified"] == false, "discovery reported game mutation");
        Require(wmr::Utf8(executable).size() > 0, "test path invalid");
        std::ifstream original(config, std::ios::binary);
        const std::string after{std::istreambuf_iterator<char>{original},
                                std::istreambuf_iterator<char>{}};
        Require(after == vdf, "Steam VDF changed during discovery");
        Require(!wmr::DiscoverDataCenterFromSteamRoot(f.root / "AbsentSteam").value(
                "found", true), "missing Steam directory should not be found");
    }

    void TestGameProbeStatusRejectsSyntheticGameProcess() {
        Fixture f;
        const auto blank = wmr::ReadGameProbeStatus(f.game);
        Require(blank["schema"] == "wub.probe.result.v1",
                "wrong probe status schema");
        Require(blank["connected"] == false, "missing probe connected");
        Require(blank["status_reason"] == "NO_PROBE_HEARTBEAT",
                "missing probe not reported");
        const auto statusFile = f.game / "UserData/Wmr/Probe/status.json";
        Write(f.game / "Mods/Wub.IntegrationProbe.dll", "test fixture never executed");
        auto millis = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        auto status = Json({
            {"schema", "wub.probe.status.v1"},
            {"game_app_id", "4170200"},
            {"probe_version", "0.1.0"},
            {"pid", 1},
            {"utc_ms", millis},
            {"status", "RUNNING"},
            {"update_ticks", 3}
        });
        Write(statusFile, status.dump());
        auto report = wmr::ReadGameProbeStatus(f.game);
        Require(report["status_present"] == true, "probe status file missing");
        Require(report["probe_installed"] == true, "probe DLL missing");
        Require(report["connected"] == false, "fake game process connected");
        Require(report["game_process_verified"] == false,
                "fake game PID verified");
        Require(report["host_connected"] == false,
                "probe mistakenly reported Host as connected");
        Require(report["game_files_modified"] == false,
                "probe reader mutated game");
        status["utc_ms"] = millis - 60000;
        Write(statusFile, status.dump());
        report = wmr::ReadGameProbeStatus(f.game);
        Require(report["status_reason"] == "STALE_PROBE_HEARTBEAT",
                "stale probe incorrectly accepted");
        status["game_app_id"] = "invalid";
        Write(statusFile, status.dump());
        ShouldFail([&] { wmr::ReadGameProbeStatus(f.game); },
                   "wrong game application ID accepted");
    }


    void TestIntegrationGateIsFailClosed() {
        Fixture f;
        const auto blankProbe = wmr::ReadGameProbeStatus(f.game);
        const auto blankBridge = wmr::ReadGameBridgeStatus(f.game);
        const auto initial = wmr::ExplainGameIntegrationGate(
            wmr::Preflight(f.game), blankProbe, blankBridge);
        Require(initial["schema"] == "wmr.studio.integration-gate.v1",
                "integration gate schema mismatch");
        Require(initial["category"] == "BOOTSTRAP_NOT_READY",
                "missing loader was presented as ready");
        Require(initial["can_install_host_automatically"] == false,
                "integration gate authorized code installation");
        Require(initial["steam_entitlement_verified"] == false,
                "native gate pretended to verify Steam license");
        Require(initial["game_files_modified"] == false,
                "native gate incorrectly claimed game changes");

        Write(f.game / "version.dll", "fake native loader never executed");
        Write(f.game / ".waseku-live-loader-backup/state.json",
              Json({{"schema", 1}, {"phase", "installed"}}).dump());
        const auto structurallyReady = wmr::Preflight(f.game);
        Require(structurallyReady["reversible_loader_ready"] == true,
                "synthetic reversible loader not recognized");
        const auto noProbe = wmr::ExplainGameIntegrationGate(
            structurallyReady, blankProbe, blankBridge);
        Require(noProbe["category"] == "PROBE_CALLBACK_NOT_VERIFIED",
                "complete loader layout falsely proved MelonMod callbacks");

        Json simulatedProbe = blankProbe;
        simulatedProbe["connected"] = true;
        const auto probeOnly = wmr::ExplainGameIntegrationGate(
            structurallyReady, simulatedProbe, blankBridge);
        Require(probeOnly["category"] == "INDEPENDENT_PROBE_CONNECTED",
                "independent probe was confused with WMR Host");
        Require(probeOnly["host_live"] == false,
                "probe-only status falsely established a Host connection");

        Json simulatedHost = blankBridge;
        simulatedHost["connected"] = true;
        simulatedHost["host_installed"] = true;
        const auto host = wmr::ExplainGameIntegrationGate(
            structurallyReady, simulatedProbe, simulatedHost);
        Require(host["category"] == "HOST_CONNECTED",
                "verified Host status not reflected in gate");

        Write(f.game / "Mods/Wmr.Host/Wmr.Host.dll",
              "synthetic Host placeholder never executed");
        const auto hostNotLive = wmr::ExplainGameIntegrationGate(
            structurallyReady, blankProbe, wmr::ReadGameBridgeStatus(f.game));
        Require(hostNotLive["category"] == "HOST_NOT_CONNECTED",
                "Host file mistaken for working in-game callbacks");
        Require(hostNotLive["host_live"] == false,
                "installed Host placeholder was reported live");

        for (const auto* proxyName : {"winmm.dll", "winhttp.dll"}) {
            const auto proxy = f.game / proxyName;
            Write(proxy, "synthetic third-party proxy not executed");
            const auto conflicting = wmr::ExplainGameIntegrationGate(
                wmr::Preflight(f.game), simulatedProbe, simulatedHost);
            Require(conflicting["category"] == "BLOCKED_FOREIGN_PROXY",
                    "foreign proxy failed to outrank claimed live status");
            Require(conflicting["host_live"] == false,
                    "foreign proxy did not block claimed in-game Host");
            Require(conflicting["next_gate"] ==
                    "USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL",
                    "foreign proxy did not route to a separate clean game");
            fs::remove(proxy);
        }
        for (const auto* marker : {"winmm.dllk", "OnlineFix64.dll",
                                   "OnlineFix.ini", "dlllist.txt"}) {
            const auto path = f.game / marker;
            Write(path, "synthetic foreign loader remnant, never executed");
            const auto blocked = wmr::ExplainGameIntegrationGate(
                wmr::Preflight(f.game), simulatedProbe, simulatedHost);
            Require(blocked["category"] == "BLOCKED_THIRD_PARTY_LOADER",
                    "dormant loader artifact did not block native Studio");
            Require(blocked["foreign_proxy_conflict"] == false,
                    "artifact incorrectly reported as running DLL proxy");
            Require(blocked["third_party_loader_conflict"] == true,
                    "artifact conflict not reported to Studio");
            Require(blocked["host_live"] == false,
                    "Host connected despite unresolved loader remnant");
            Require(blocked["can_install_host_automatically"] == false,
                    "artifact allowed automatic Host installation");
            fs::remove(path);
        }

        const auto unavailable = wmr::ExplainGameIntegrationGate(
            structurallyReady, Json::object(), blankBridge);
        Require(unavailable["category"] == "STATUS_DIAGNOSTIC_UNAVAILABLE",
                "invalid/missing probe diagnostic was silently accepted");
        ShouldFail([&] {
            wmr::ExplainGameIntegrationGate(Json::object(), blankProbe, blankBridge);
        }, "invalid bootstrap report accepted by native gate");
    }

}

int main() {
    try {
        TestScanner();
        TestEventsValidation();
        TestExplicitApprovals();
        TestSafeMode();
        TestLocalDeveloperSync();
        TestLegacyModsReadOnly();
        TestProfilesAndCrashDiagnostics();
        TestGameBridgeRejectsMissingStaleAndUnverifiedProcess();
        TestOfflineMapSnapshot();
        TestSteamDiscoveryIsReadOnly();
        TestGameProbeStatusRejectsSyntheticGameProcess();
        TestIntegrationGateIsFailClosed();
        std::cout << "WUB Native C++20: 12 regression suites PASS\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "WMR Native C++20 test FAIL: " << e.what() << '\n';
        return 1;
    }
}
