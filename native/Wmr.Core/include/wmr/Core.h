#pragma once
#include <filesystem>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

namespace wmr {
    namespace fs = std::filesystem;
    using Json = nlohmann::json;

    inline constexpr const char* AppId = "4170200";
    inline constexpr const char* ManagedSchema = "wmr.mod.v1";
    inline constexpr const char* EventsSchema = "wmr.events.v1";
    inline constexpr const char* LockSchema = "wmr.enabled.v1";

    struct Error final : std::runtime_error {
        explicit Error(const std::string& code) : std::runtime_error(code) {}
    };

    struct Package {
        std::string itemId;
        std::string id;
        std::string name;
        std::string version;
        std::string kind;
        std::string entry;
        std::string entryType;
        std::string sha256;
        std::vector<std::string> capabilities;
    };

    struct Inventory {
        fs::path root;
        std::string sourceType;
        std::vector<Package> packages;
        Json rejected = Json::array();
        int inspectedFolders = 0;
    };

    // Paths are native fs::path. JSON surfaces always use UTF-8.
    std::string Utf8(const fs::path& path);
    fs::path PathFromUtf8(const std::string& value);
    Json ReadJson(const fs::path& file, std::uintmax_t maxBytes = 65536);
    std::string HashFile(const fs::path& file, std::uintmax_t maxBytes = 20 * 1024 * 1024);
    bool IsUnsafePath(const fs::path& path);
    fs::path ValidateGame(const fs::path& game);
    fs::path ValidatePackageRoot(const fs::path& root);
    void ValidateEvents(const Json& value);
    Package ValidatePackage(const fs::path& folder);
    Inventory Scan(const fs::path& root);
    Json InventoryJson(const Inventory& inventory);
    Json Preflight(const fs::path& game, const std::optional<fs::path>& workshop = std::nullopt);
    // Pure, read-only rendering decision from the native preflight and
    // process-verified status readers. No install or license claims.
    Json ExplainGameIntegrationGate(const Json& bootstrap,
                                    const Json& probe, const Json& bridge);
    Json PreviewApproval(const Inventory& inventory, const std::vector<std::string>& selected);
    Json ApplyApproval(const fs::path& game, const Inventory& inventory,
                       const std::vector<std::string>& selected, bool explicitConsent);
    Json SafeMode(const fs::path& game, bool enabled, bool explicitConsent);
    Json InspectExistingLegacy(const fs::path& game);
    // Read-only Steam install discovery for first-run public onboarding.
    Json DiscoverDataCenterFromSteamRoot(const fs::path& steamRoot);
    Json DiscoverLocalDataCenter();
    // Offline map only; never reads player state, calls into Data Center or writes saves.
    Json ValidateMapSnapshot(const Json& snapshot);
    Json InspectMapSnapshot(const fs::path& file);
    Json SyncDeveloperPackage(const fs::path& game, const fs::path& manifest,
                              const fs::path& payload, const std::string& itemId);
    // Read-only profile/coop analysis and explicit local snapshot export.
    Json ExportProfile(const fs::path& game, const fs::path& output);
    Json CompareProfiles(const fs::path& left, const fs::path& right);
    Json DiagnoseStartup(const fs::path& game);

    // Data Center running-game integration. A valid status requires a fresh
    // heartbeat AND the exact Data Center.exe process path on Windows.
    Json ReadGameBridgeStatus(const fs::path& game);
    // Separate probe status: read-only callback evidence, not the WMR Host.
    Json ReadGameProbeStatus(const fs::path& game);
    // User gesture only. Asks the running Host to re-read approved.json;
    // never approves a new DLL, injects a process, or touches a game save.
    Json RequestGameApprovedRefresh(const fs::path& game, bool explicitConsent);
}
