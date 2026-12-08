#include "Internal.h"
#include <algorithm>
#include <fstream>
#include <map>
#include <set>
#include <unordered_set>

namespace wmr {
namespace {
    fs::path WmrFolder(const fs::path& game) {
        const auto root = ValidateGame(game);
        const auto userdata = root / "UserData";
        if (!fs::is_directory(userdata) || IsUnsafePath(userdata))
            throw Error("USERDATA_MISSING_INSTALL_LOADER_FIRST");
        const auto target = userdata / "Wmr";
        if (IsUnsafePath(target) || (fs::exists(target) && !fs::is_directory(target)))
            throw Error("UNSAFE_WMR_USERDATA");
        return target;
    }
    void PreservePreviousLock(const fs::path& file) {
        if (!fs::exists(file)) return;
        if (IsUnsafePath(file) || !fs::is_regular_file(file) ||
            fs::file_size(file) > 65536)
            throw Error("UNSAFE_OR_OVERSIZED_EXISTING_APPROVAL");
        const auto backup = file.parent_path() /
            ("enabled-before-" + detail::UniqueTag() + ".json");
        fs::copy_file(file, backup, fs::copy_options::none);
    }
    Json ApprovalFor(const Package& package) {
        Json entry = {
            {"workshop_item_id", package.itemId},
            {"mod_id", package.id},
            {"version", package.version},
            {"kind", package.kind},
            {"capabilities", package.capabilities},
            {"sha256", package.sha256}
        };
        if (package.kind == "managed") {
            entry["entry_assembly"] = package.entry;
            entry["entry_type"] = package.entryType;
        } else entry["entry_data"] = package.entry;
        return entry;
    }
}

fs::path ValidateGame(const fs::path& folder) {
    if (!fs::is_directory(folder) || IsUnsafePath(folder))
        throw Error("INVALID_DATA_CENTER_DIRECTORY");
    const auto game = fs::canonical(folder);
    const auto executable = game / "Data Center.exe";
    if (!fs::is_regular_file(executable) || IsUnsafePath(executable))
        throw Error("NOT_DATA_CENTER_GAME");
    return game;
}

Json Preflight(const fs::path& source, const std::optional<fs::path>& workshop) {
    const auto game = ValidateGame(source);
    const auto installed = game / "Mods/Wmr.Host/Wmr.Host.dll";
    const auto melon = game / "MelonLoader/net6/MelonLoader.dll";
    const auto lock = game / "UserData/Wmr/enabled.json";
    const auto safemode = game / "UserData/Wmr/safe-mode.flag";
    const bool hostOk = detail::IsRegular(installed);
    const bool melonOk = detail::IsRegular(melon);
    const auto proxy = game / "version.dll";
    const auto loaderState = game / ".waseku-live-loader-backup/state.json";
    const auto loaderBackup = game / ".waseku-live-loader-backup";
    const bool proxyPresent = detail::IsRegular(proxy);
    std::vector<std::string> alternateProxyNames;
    for (const char* name : {"winhttp.dll", "winmm.dll"}) {
        const auto candidate = game / name;
        if (fs::exists(candidate) || IsUnsafePath(candidate))
            alternateProxyNames.emplace_back(name);
    }
    const bool alternateProxyConflict = !alternateProxyNames.empty();
    // These are traces of a third-party loader, not necessarily DLLs
    // currently executed by Windows. Their presence means this is NOT a
    // clean test install even if winmm.dll is no longer named that way.
    std::vector<std::string> foreignLoaderArtifacts;
    for (const char* name : {"winmm.dllk", "OnlineFix64.dll",
                             "OnlineFix.ini", "dlllist.txt"}) {
        const auto candidate = game / name;
        if (fs::exists(candidate) || IsUnsafePath(candidate))
            foreignLoaderArtifacts.emplace_back(name);
    }
    const bool thirdPartyLoaderConflict = !foreignLoaderArtifacts.empty();
    const bool backupPresent = fs::is_directory(loaderBackup) && !IsUnsafePath(loaderBackup);
    bool stateVerified = false;
    std::string statePhase = "absent";
    if (detail::IsRegular(loaderState) && fs::file_size(loaderState) <= 65536) {
        try {
            auto state = ReadJson(loaderState, 65536);
            if (state.value("schema", -1) == 1 &&
                state.value("phase", "") == "installed") {
                stateVerified = true;
                statePhase = "installed";
            } else {
                statePhase = "unexpected";
            }
        } catch (const std::exception&) {
            statePhase = "invalid";
        }
    } else if (fs::exists(loaderState)) {
        statePhase = "unsafe";
    }
    const bool reversibleLoaderReady = melonOk && proxyPresent &&
                                       backupPresent && stateVerified &&
                                       !alternateProxyConflict &&
                                       !thirdPartyLoaderConflict;
    Json data = {
        {"category", "WMR_NATIVE_DATA_CENTER_PREFLIGHT"},
        {"game_app_id", AppId},
        {"game_executable_found", true},
        {"melonloader_bootstrap_present", melonOk},
        {"melonloader_native_proxy_present", proxyPresent},
        {"alternate_proxy_conflict", alternateProxyConflict},
        {"conflicting_proxy_names", alternateProxyNames},
        {"third_party_loader_conflict", thirdPartyLoaderConflict},
        {"third_party_loader_artifacts", foreignLoaderArtifacts},
        {"reversible_loader_backup_present", backupPresent},
        {"reversible_loader_state_phase", statePhase},
        {"reversible_loader_ready", reversibleLoaderReady},
        {"wmr_host_installed", hostOk},
        {"safe_mode", detail::IsRegular(safemode)},
        {"approved_lock_present", detail::IsRegular(lock)},
        {"steam_subscription_verified", false},
        {"workshop_scanned", false},
        {"workshop_wmr_candidates", 0},
        {"rejected_wmr_packages", 0},
        {"legacy_plugins_may_remain_active", true},
        {"game_save_changed", false},
        {"launcher_can_boot_wmr", hostOk && reversibleLoaderReady && !fs::exists(safemode)},
        {"blocker", alternateProxyConflict ? "ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW" :
                    thirdPartyLoaderConflict ? "THIRD_PARTY_LOADER_FILES_REQUIRES_REVIEW" :
                    !melonOk ? "MELONLOADER_DLL_MISSING" :
                    !proxyPresent ? "NATIVE_PROXY_DLL_MISSING" :
                    !stateVerified ? "REVERSIBLE_LOADER_STATE_UNVERIFIED" :
                    !hostOk ? "WMR_HOST_NOT_INSTALLED" :
                    fs::exists(safemode) ? "WMR_SAFE_MODE" : "NONE"},
        {"note", "Native preflight inspects local files. Steam subscriptions are not verified."}
    };
    if (workshop && fs::is_directory(*workshop)) {
        const auto inventory = Scan(*workshop);
        data["workshop_scanned"] = true;
        data["workshop_wmr_candidates"] = inventory.packages.size();
        data["rejected_wmr_packages"] = inventory.rejected.size();
    }
    return data;
}

// Translate the existing native preflight, independent MelonMod probe and
// WMR Host reader results into a single Studio-facing decision. This pure
// helper does not read or write any game files, and its output is never a
// permission to install or execute code.
//
// Both read-only status readers require a fresh heartbeat AND a process whose
// image path matches exactly this game's Data Center.exe before reporting
// connected=true. The helper does not weaken those readers.
Json ExplainGameIntegrationGate(const Json& bootstrap,
                                const Json& probe, const Json& bridge) {
    if (!bootstrap.is_object() ||
        bootstrap.value("category", std::string{}) !=
            "WMR_NATIVE_DATA_CENTER_PREFLIGHT")
        throw Error("INVALID_NATIVE_BOOTSTRAP_STATUS");

    const bool foreign = bootstrap.value("alternate_proxy_conflict", false);
    const bool thirdParty = bootstrap.value("third_party_loader_conflict", false);
    const bool loaderLayout = bootstrap.value("reversible_loader_ready", false);
    const bool probeValid = probe.is_object() &&
        probe.value("schema", std::string{}) == "wub.probe.result.v1" &&
        probe.value("read_only", false);
    const bool bridgeValid = bridge.is_object() &&
        bridge.value("schema", std::string{}) == "wmr.bridge.status.v1" &&
        bridge.value("read_only", false);
    const bool probeLive = probeValid && probe.value("connected", false);
    const bool hostLive = bridgeValid && bridge.value("connected", false);
    const bool hostInstalled = bridgeValid &&
        bridge.value("host_installed", false);

    const char* category = nullptr;
    const char* nextGate = nullptr;
    if (foreign) {
        category = "BLOCKED_FOREIGN_PROXY";
        nextGate = "USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL";
    } else if (thirdParty) {
        category = "BLOCKED_THIRD_PARTY_LOADER";
        nextGate = "USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL";
    } else if (!loaderLayout) {
        category = "BOOTSTRAP_NOT_READY";
        nextGate = "REVIEW_REVERSIBLE_LOADER_IN_CLEAN_AUTHORIZED_INSTALL";
    } else if (!probeValid || !bridgeValid) {
        category = "STATUS_DIAGNOSTIC_UNAVAILABLE";
        nextGate = "REVIEW_READ_ONLY_PROBE_AND_HOST_STATUS";
    } else if (hostLive) {
        category = "HOST_CONNECTED";
        nextGate = "REVIEW_LIVE_HOST_WITHOUT_AUTOMATIC_MOD_INSTALL";
    } else if (hostInstalled) {
        category = "HOST_NOT_CONNECTED";
        nextGate = "REVIEW_HOST_LOGS_OR_STALE_HEARTBEAT";
    } else if (probeLive) {
        category = "INDEPENDENT_PROBE_CONNECTED";
        nextGate = "RESTORE_PROBE_AND_REVIEW_HEADLESS_HOST_ON_CLEAN_INSTALL";
    } else {
        category = "PROBE_CALLBACK_NOT_VERIFIED";
        nextGate = "VERIFY_INDEPENDENT_PROBE_CALLBACK_FIRST";
    }

    return {
        {"schema", "wmr.studio.integration-gate.v1"},
        {"category", category},
        {"next_gate", nextGate},
        {"game_app_id", AppId},
        {"foreign_proxy_conflict", foreign},
        {"third_party_loader_conflict", thirdParty},
        {"third_party_loader_artifacts",
         bootstrap.value("third_party_loader_artifacts", Json::array())},
        {"reversible_loader_layout_present", loaderLayout && !foreign && !thirdParty},
        {"independent_probe_live", probeLive && !foreign && !thirdParty && loaderLayout},
        {"host_live", hostLive && !foreign && !thirdParty && loaderLayout},
        {"host_file_present", hostInstalled},
        {"can_install_host_automatically", false},
        {"steam_entitlement_verified", false},
        {"game_files_modified", false},
        {"game_saves_read_or_written", false},
        {"read_only", true},
        {"note", "This is an advisory integration gate. It cannot grant game entitlement or prove that an arbitrary installed DLL is authorized."}
    };
}

Json PreviewApproval(const Inventory& inventory,
                     const std::vector<std::string>& selected) {
    if (selected.empty() || selected.size() > 64)
        throw Error("EMPTY_OR_TOO_MANY_APPROVALS");
    std::set<std::string> seenItems;
    std::set<std::string> seenModIds;
    auto entries = Json::array();
    for (const auto& id : selected) {
        if (!detail::Match(id, R"([1-9][0-9]{0,19})") ||
            !seenItems.insert(id).second)
            throw Error("INVALID_OR_DUPLICATE_ITEM_ID");
        const auto found = std::find_if(inventory.packages.begin(),
                                        inventory.packages.end(),
                    [&](const Package& p) { return p.itemId == id; });
        if (found == inventory.packages.end())
            throw Error("UNKNOWN_APPROVAL_ITEM");
        if (!seenModIds.insert(found->id).second)
            throw Error("DUPLICATE_APPROVED_MOD_ID");
        entries.push_back(ApprovalFor(*found));
    }
    return {
        {"schema", LockSchema},
        {"game_app_id", AppId},
        {"workshop_root", Utf8(inventory.root)},
        {"enabled", entries},
        {"hash_match_required", true},
        {"steam_subscription_verified", false},
        {"warning", "DLLs are full-trust Windows code. Approve only trusted mods; reapprove each changed SHA256."}
    };
}

Json ApplyApproval(const fs::path& game, const Inventory& inventory,
                   const std::vector<std::string>& selected,
                   bool explicitConsent) {
    if (!explicitConsent)
        throw Error("EXPLICIT_MOD_APPROVAL_REQUIRED");
    const auto root = WmrFolder(game);
    if (inventory.root != ValidatePackageRoot(inventory.root))
        throw Error("UNSAFE_PACKAGE_ROOT");
    // Prevent a race between initial scan and approval: re-read exact bytes.
    auto fresh = Scan(inventory.root);
    const auto original = PreviewApproval(inventory, selected);
    const auto current = PreviewApproval(fresh, selected);
    if (current.at("enabled") != original.at("enabled"))
        throw Error("WORKSHOP_PACKAGE_CHANGED_RESCAN_REQUIRED");
    fs::create_directories(root);
    const auto path = root / "enabled.json";
    PreservePreviousLock(path);
    detail::AtomicWrite(path, current.dump(2) + "\n");
    int managed = 0;
    for (const auto& entry : current.at("enabled"))
        if (entry.at("kind") == "managed") ++managed;
    return {
        {"category", "WMR_NATIVE_APPROVAL_UPDATED"},
        {"approved_mods", current.at("enabled").size()},
        {"managed_dll_approvals", managed},
        {"no_code_pack_approvals", current.at("enabled").size() - managed},
        {"user_explicit_consent", true},
        {"requires_new_consent_when_hash_changes", true},
        {"no_dlls_copied", true},
        {"game_saves_changed", false},
        {"note", "If the WMR Host is running, click Load/Hot reload approved WMR mods in its Hub."}
    };
}

Json SafeMode(const fs::path& game, bool enabled, bool consent) {
    if (!consent) throw Error("EXPLICIT_SAFE_MODE_CHANGE_REQUIRED");
    const auto root = WmrFolder(game);
    fs::create_directories(root);
    const auto marker = root / "safe-mode.flag";
    if (IsUnsafePath(marker)) throw Error("SAFE_MODE_MARKER_SYMLINK");
    if (enabled)
        detail::AtomicWrite(marker, "wmr.safe.v1\n");
    else if (fs::exists(marker)) {
        if (detail::ReadText(marker, 128) != "wmr.safe.v1\n")
            throw Error("UNRECOGNIZED_SAFE_MODE_FLAG");
        fs::remove(marker);
    }
    return {
        {"category", "WMR_NATIVE_SAFE_MODE_UPDATED"},
        {"safe_mode", enabled},
        {"requires_restart", true},
        {"only_wmr_packages_blocked", true},
        {"legacy_melon_mods_may_still_load", true},
        {"game_saves_changed", false}
    };
}

Json InspectExistingLegacy(const fs::path& game) {
    const auto root = ValidateGame(game);
    Json result = {
        {"category", "WMR_NATIVE_LEGACY_FILE_INVENTORY"},
        {"game_app_id", AppId},
        {"files", Json::array()},
        {"plugins_file_count", 0},
        {"mods_file_count", 0},
        {"assemblies_executed", false},
        {"melon_metadata_verified", false},
        {"game_files_modified", false},
        {"note", "Filename inventory only; class classification remains the responsibility of the existing static .NET PE inspector."}
    };
    std::size_t visited = 0;
    for (const auto& [directoryName, countKey] :
         {std::pair<const char*, const char*>{"Plugins", "plugins_file_count"},
          std::pair<const char*, const char*>{"Mods", "mods_file_count"}}) {
        const auto base = root / directoryName;
        if (!fs::exists(base)) continue;
        if (!fs::is_directory(base) || IsUnsafePath(base))
            throw Error("LEGACY_FOLDER_UNSAFE");
        for (fs::recursive_directory_iterator it(base); it != fs::recursive_directory_iterator{}; ++it) {
            if (++visited > 3000) throw Error("LEGACY_FILE_COUNT_LIMIT");
            if (it.depth() > 3) {
                it.disable_recursion_pending();
                continue;
            }
            if (IsUnsafePath(it->path())) {
                it.disable_recursion_pending();
                continue;
            }
            if (!it->is_regular_file() ||
                detail::LowerAscii(Utf8(it->path().extension())) != ".dll")
                continue;
            result["files"].push_back({
                {"filename", Utf8(it->path().filename())},
                {"folder", directoryName},
                {"type", "UNVERIFIED_MANAGED_OR_NATIVE_DLL"}
            });
            result[countKey] = result[countKey].get<int>() + 1;
        }
    }
    return result;
}

} // namespace wmr
