#include "Internal.h"
#include <chrono>
#include <cstdint>
#include <cwchar>
#include <iterator>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace wmr {
namespace {
    inline constexpr const char* StatusSchema = "wmr.bridge.status.v1";
    inline constexpr const char* CommandSchema = "wmr.bridge.command.v1";
    inline constexpr std::int64_t MaxHeartbeatAgeMs = 7000;
    inline constexpr std::int64_t MaxFutureSkewMs = 2000;

    fs::path BridgeFolder(const fs::path& game) {
        const auto wmr = game / "UserData" / "Wmr";
        const auto bridge = wmr / "Bridge";
        for (const auto& folder : {wmr, bridge}) {
            if (IsUnsafePath(folder))
                throw Error("UNSAFE_GAME_BRIDGE_DIRECTORY");
            if (fs::exists(folder) && !fs::is_directory(folder))
                throw Error("INVALID_GAME_BRIDGE_DIRECTORY");
        }
        return bridge;
    }

    bool IsExactGameProcess(int pid, const fs::path& game) {
#ifdef _WIN32
        if (pid <= 0) return false;
        HANDLE process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,
                                     FALSE, static_cast<DWORD>(pid));
        if (!process) return false;
        wchar_t image[32768]{};
        DWORD length = static_cast<DWORD>(std::size(image));
        const BOOL okay = QueryFullProcessImageNameW(process, 0, image, &length);
        CloseHandle(process);
        if (!okay) return false;
        const auto expected = (game / "Data Center.exe").wstring();
        return _wcsicmp(image, expected.c_str()) == 0;
#else
        (void)pid;
        (void)game;
        return false;
#endif
    }

    Json BlankStatus(const fs::path& game, const char* reason) {
        return {
            {"category", "WMR_GAME_BRIDGE_STATUS"},
            {"schema", StatusSchema},
            {"game_app_id", AppId},
            {"host_installed", detail::IsRegular(game / "Mods/Wmr.Host/Wmr.Host.dll")},
            {"status_present", false},
            {"connected", false},
            {"game_process_verified", false},
            {"heartbeat_recent", false},
            {"status_reason", reason},
            {"managed_mods", 0},
            {"event_packs", 0},
            {"safe_mode", false},
            {"hub_gui_ok", false},
            {"last_request_id", ""},
            {"last_request_result", "NONE"},
            {"read_only", true},
            {"note", "This is a local heartbeat, not Steam subscription proof or an authorization to run DLLs."}
        };
    }

    std::int64_t NowMs() {
        return std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
    }

    bool ValidCommandId(const std::string& value) {
        return !value.empty() && value.size() <= 70 &&
            std::all_of(value.begin(), value.end(), [](unsigned char ch) {
                return (ch >= 'a' && ch <= 'z') ||
                       (ch >= 'A' && ch <= 'Z') ||
                       (ch >= '0' && ch <= '9') || ch == '-';
            });
    }
}

Json ReadGameBridgeStatus(const fs::path& source) {
    const auto game = ValidateGame(source);
    auto result = BlankStatus(game, "NO_HEARTBEAT");
    const auto bridge = BridgeFolder(game);
    if (!fs::is_directory(bridge)) return result;
    const auto file = bridge / "status.json";
    if (!fs::exists(file)) return result;
    if (!detail::IsRegular(file) || fs::file_size(file) > 4096)
        throw Error("UNSAFE_GAME_BRIDGE_STATUS");
    result["status_present"] = true;
    const auto status = ReadJson(file, 4096);
    if (status.value("schema", "") != StatusSchema ||
        status.value("game_app_id", "") != AppId ||
        !status.contains("pid") || !status.at("pid").is_number_integer() ||
        !status.contains("utc_ms") || !status.at("utc_ms").is_number_integer() ||
        !status.contains("managed_mods") ||
            !status.at("managed_mods").is_number_integer() ||
        !status.contains("event_packs") ||
            !status.at("event_packs").is_number_integer() ||
        !status.contains("safe_mode") || !status.at("safe_mode").is_boolean() ||
        !status.contains("hub_gui_ok") ||
            !status.at("hub_gui_ok").is_boolean() ||
        !status.contains("status") || !status.at("status").is_string() ||
        !status.contains("last_request_id") ||
            !status.at("last_request_id").is_string() ||
        !status.contains("last_request_result") ||
            !status.at("last_request_result").is_string())
        throw Error("INVALID_GAME_BRIDGE_STATUS");

    const auto pid = status.at("pid").get<int>();
    const auto utc = status.at("utc_ms").get<std::int64_t>();
    const auto countManaged = status.at("managed_mods").get<int>();
    const auto countEvents = status.at("event_packs").get<int>();
    const auto state = status.at("status").get<std::string>();
    const auto requestId = status.at("last_request_id").get<std::string>();
    const auto requestResult = status.at("last_request_result").get<std::string>();
    if (pid < 1 || pid > 0x7fffffff ||
        countManaged < 0 || countManaged > 64 ||
        countEvents < 0 || countEvents > 64 ||
        countManaged + countEvents > 64 ||
        !ValidCommandId(requestId.empty() ? "none" : requestId) ||
        requestResult.size() > 70 ||
        (state != "RUNNING" && state != "STOPPED"))
        throw Error("INVALID_GAME_BRIDGE_STATE");
    const auto now = NowMs();
    const bool recent = (now - utc <= MaxHeartbeatAgeMs &&
                         utc - now <= MaxFutureSkewMs);
    const bool processVerified = IsExactGameProcess(pid, game);
    // A forged heartbeat must not claim that a WMR Host is connected if
    // the expected WUB-owned Host DLL is not present at all.
    const bool hostInstalled = result.at("host_installed").get<bool>();
    const bool connected = state == "RUNNING" && recent &&
                           processVerified && hostInstalled;

    result["status_reason"] = connected ? "CONNECTED" :
        state == "STOPPED" ? "HOST_STOPPED" :
        !hostInstalled ? "HOST_DLL_NOT_INSTALLED" :
        !recent ? "STALE_HEARTBEAT" :
        !processVerified ? "GAME_PROCESS_NOT_VERIFIED" :
        "NOT_RUNNING";
    result["connected"] = connected;
    result["status_present"] = true;
    result["heartbeat_recent"] = recent;
    result["game_process_verified"] = processVerified;
    result["pid"] = pid;
    result["utc_ms"] = utc;
    result["game_state"] = state;
    result["managed_mods"] = countManaged;
    result["event_packs"] = countEvents;
    result["safe_mode"] = status.at("safe_mode").get<bool>();
    result["hub_gui_ok"] = status.at("hub_gui_ok").get<bool>();
    result["last_request_id"] = requestId;
    result["last_request_result"] = requestResult;
    return result;
}

Json RequestGameApprovedRefresh(const fs::path& source, bool explicitConsent) {
    if (!explicitConsent)
        throw Error("EXPLICIT_HOT_RELOAD_REQUEST_REQUIRED");
    const auto game = ValidateGame(source);
    const auto current = ReadGameBridgeStatus(game);
    if (!current.at("connected").get<bool>())
        throw Error("DATA_CENTER_HOST_NOT_CONNECTED");
    if (current.at("safe_mode").get<bool>())
        throw Error("WMR_SAFE_MODE_BLOCKS_HOT_RELOAD");

    // This is NOT a second approval mechanism: a host request is only
    // valid if a user-approved lock already exists and is syntactically valid.
    const auto lockfile = game / "UserData/Wmr/enabled.json";
    if (!detail::IsRegular(lockfile))
        throw Error("NO_APPROVED_WMR_LOCK");
    const auto lock = ReadJson(lockfile, 65536);
    if (lock.value("schema", "") != LockSchema ||
        lock.value("game_app_id", "") != AppId ||
        !lock.value("hash_match_required", false) ||
        !lock.contains("enabled") ||
        !lock.at("enabled").is_array() ||
        lock.at("enabled").size() > 64)
        throw Error("INVALID_APPROVED_LOCK");

    const auto bridge = BridgeFolder(game);
    if (!fs::is_directory(bridge) || IsUnsafePath(bridge))
        throw Error("GAME_BRIDGE_DIRECTORY_MISSING");
    const auto commandFile = bridge / "command.json";
    if (fs::exists(commandFile) || IsUnsafePath(commandFile))
        throw Error("GAME_BRIDGE_COMMAND_PENDING");

    const auto requestId = "wmr-" + detail::UniqueTag();
    Json command = {
        {"schema", CommandSchema},
        {"game_app_id", AppId},
        {"request_id", requestId},
        {"action", "refresh_approved_mods"}
    };
    detail::AtomicWriteNew(commandFile, command.dump() + "\n");
    return {
        {"category", "WMR_GAME_BRIDGE_REQUEST"},
        {"request_id", requestId},
        {"action", "refresh_approved_mods"},
        {"queued", true},
        {"executed", false},
        {"new_code_approved", false},
        {"game_saves_changed", false},
        {"note", "The host processes requests on the Unity main thread; poll game-bridge for acknowledgement."}
    };
}
} // namespace wmr
