#include "Internal.h"
#include <algorithm>
#include <fstream>
#include <map>
#include <set>

namespace wmr {
namespace {
    inline constexpr const char* kProfileSchema = "wmr.profile.v1";
    Json CheckedLock(const Json& lock) {
        if (!lock.is_object() || lock.value("schema", "") != LockSchema ||
            lock.value("game_app_id", "") != AppId ||
            lock.value("hash_match_required", false) != true ||
            !lock.contains("enabled") || !lock.at("enabled").is_array() ||
            lock.at("enabled").size() > 64 ||
            !lock.contains("workshop_root") ||
            !lock.at("workshop_root").is_string())
            throw Error("INVALID_APPROVAL_LOCK_FOR_PROFILE");
        std::set<std::string> uniqueIds;
        for (const auto& entry : lock.at("enabled")) {
            if (!entry.is_object())
                throw Error("INVALID_APPROVAL_ENTRY");
            const auto modId = detail::RequiredString(entry, "mod_id", 100);
            const auto hash = detail::RequiredString(entry, "sha256", 64);
            const auto version = detail::RequiredString(entry, "version", 70);
            if (!detail::Match(hash, R"([a-fA-F0-9]{64})") ||
                !detail::Match(modId, R"([a-z][a-z0-9]*(?:[.-][a-z0-9]+){1,12})") ||
                !uniqueIds.insert(modId).second ||
                !detail::Match(version,
                    R"((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[a-zA-Z0-9.-]+)?)"))
                throw Error("INVALID_APPROVED_MOD_IN_PROFILE");
        }
        return lock;
    }

    Json ReadProfile(const fs::path& path) {
        const auto wrapper = ReadJson(path, 131072);
        if (wrapper.value("schema", "") != kProfileSchema ||
            !wrapper.contains("approved_lock"))
            throw Error("INVALID_WMR_PROFILE_SCHEMA");
        return CheckedLock(wrapper.at("approved_lock"));
    }

    std::map<std::string, Json> Index(const Json& lock) {
        std::map<std::string, Json> entries;
        for (const auto& item : lock.at("enabled"))
            entries.emplace(item.at("mod_id").get<std::string>(), item);
        return entries;
    }
}

Json ExportProfile(const fs::path& game, const fs::path& destination) {
    const auto root = ValidateGame(game);
    const auto lockfile = root / "UserData/Wmr/enabled.json";
    auto lock = CheckedLock(ReadJson(lockfile, 65536));
    // Portable sharing must never disclose absolute Steam/Windows paths.
    // Profiles are snapshots for comparison, not executable approval files.
    lock["workshop_root"] = "REDACTED_PORTABLE_PROFILE";
    if (IsUnsafePath(destination) || fs::exists(destination))
        throw Error("PROFILE_OUTPUT_ALREADY_EXISTS_OR_UNSAFE");
    if (IsUnsafePath(destination.parent_path()))
        throw Error("UNSAFE_PROFILE_OUTPUT_FOLDER");
    fs::create_directories(destination.parent_path());
    const Json wrapper = {
        {"schema", kProfileSchema}, {"game_app_id", AppId},
        {"approved_lock", lock},
        {"steam_subscription_verified", false},
        {"note", "Private local approval snapshot. Not a current Steam entitlement or guarantee of coop compatibility."}
    };
    {
        std::ofstream out(destination, std::ios::binary | std::ios::trunc);
        if (!out) throw Error("PROFILE_OUTPUT_UNWRITABLE");
        out << wrapper.dump(2) << '\n';
        if (!out) throw Error("PROFILE_EXPORT_FAILED");
    }
    return {
        {"category", "WMR_NATIVE_PROFILE_EXPORTED"},
        {"mod_count", lock.at("enabled").size()},
        {"game_save_modified", false},
        {"new_mod_code_executed", false},
        {"profile_paths_redacted", true},
        {"profile_contains_mod_ids_and_hashes", true}
    };
}

Json CompareProfiles(const fs::path& left, const fs::path& right) {
    const auto lhs = ReadProfile(left), rhs = ReadProfile(right);
    const auto a = Index(lhs), b = Index(rhs);
    Json differences = Json::array();
    std::set<std::string> modIds;
    for (const auto& entry : a) modIds.insert(entry.first);
    for (const auto& entry : b) modIds.insert(entry.first);
    for (const auto& id : modIds) {
        const auto x = a.find(id), y = b.find(id);
        if (x == a.end() || y == b.end()) {
            differences.push_back({
                {"mod_id", id}, {"issue", x == a.end() ? "MISSING_ON_LEFT" : "MISSING_ON_RIGHT"}
            });
            continue;
        }
        const auto& p = x->second;
        const auto& q = y->second;
        const auto hashA = p.at("sha256").get<std::string>();
        const auto hashB = q.at("sha256").get<std::string>();
        if (hashA != hashB || p.at("version") != q.at("version") ||
            p.at("kind") != q.at("kind") ||
            p.at("capabilities") != q.at("capabilities")) {
            differences.push_back({
                {"mod_id", id},
                {"issue", "VERSION_HASH_OR_CAPABILITIES_MISMATCH"},
                {"left_version", p.at("version")},
                {"right_version", q.at("version")},
                {"sha256_equal", hashA == hashB}
            });
        }
    }
    return {
        {"category", "WMR_NATIVE_COOP_MOD_PROFILE_COMPARISON"},
        {"left_mod_count", a.size()}, {"right_mod_count", b.size()},
        {"difference_count", differences.size()},
        {"differences", differences},
        {"approved_wmr_profiles_equal", differences.empty()},
        {"actual_melon_mods_compared", false},
        {"active_game_state_compared", false},
        {"steam_subscription_verified", false},
        {"automatic_online_compatibility_proven", false},
        {"note", "Profiles alone cannot prove Data Center coop compatibility."}
    };
}

Json DiagnoseStartup(const fs::path& game) {
    const auto root = ValidateGame(game);
    const auto log = root / "MelonLoader/Latest.log";
    if (!detail::IsRegular(log))
        throw Error("MELON_RUNTIME_LOG_NOT_FOUND");
    if (fs::file_size(log) > 10 * 1024 * 1024)
        throw Error("MELON_RUNTIME_LOG_TOO_LARGE");
    const auto content = detail::ReadText(log, 10 * 1024 * 1024);
    int wmrMarkers = 0, exceptions = 0, loaderFailures = 0;
    std::vector<std::string> categories;
    std::istringstream lines(content);
    std::string line;
    while (std::getline(lines, line)) {
        const auto text = detail::LowerAscii(line);
        const bool wmr = text.find("[wmr]") != std::string::npos ||
                         text.find("[wmr:") != std::string::npos;
        if (wmr) ++wmrMarkers;
        if (text.find("exception") != std::string::npos) ++exceptions;
        if (wmr && (text.find("failed") != std::string::npos ||
                    text.find("disabled") != std::string::npos ||
                    text.find("not loaded") != std::string::npos)) {
            ++loaderFailures;
            if (categories.size() < 12)
                categories.push_back(
                    text.find("disabled") != std::string::npos ?
                    "WMR_MOD_DISABLED" : "WMR_LOAD_FAILED_OR_SKIPPED");
        }
    }
    return {
        {"category", "WMR_NATIVE_READ_ONLY_LOG_DIAGNOSTIC"},
        {"wmr_log_markers_seen", wmrMarkers},
        {"lines_containing_exception", exceptions},
        {"wmr_load_failure_markers", loaderFailures},
        {"sample_failure_categories", categories},
        {"game_files_modified", false},
        {"runtime_code_executed", false},
        {"cannot_attribute_native_crash_from_log_alone", true},
        {"safe_mode_recommended_for_repeated_wmr_failures", loaderFailures > 0},
        {"note", "Log analysis is heuristic. No automatic mod removal or crash blame."}
    };
}
} // namespace wmr
