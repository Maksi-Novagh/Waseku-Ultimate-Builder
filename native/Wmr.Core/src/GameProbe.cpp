// Separate, read-only WUB MelonLoader integration-probe status reader.
// It NEVER treats a standalone probe as an installed/working WMR Host.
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
constexpr std::int64_t MaxProbeAgeMs = 7000;
constexpr std::int64_t MaxFutureProbeSkewMs = 2000;

bool VerifiedGamePid(int pid, const fs::path& game) {
#ifdef _WIN32
    if (pid <= 0) return false;
    HANDLE handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,
                                FALSE, static_cast<DWORD>(pid));
    if (!handle) return false;
    wchar_t image[32768]{};
    DWORD chars = static_cast<DWORD>(std::size(image));
    const auto ok = QueryFullProcessImageNameW(handle, 0, image, &chars);
    CloseHandle(handle);
    if (!ok) return false;
    const auto expected = (game / "Data Center.exe").wstring();
    return _wcsicmp(image, expected.c_str()) == 0;
#else
    (void)pid; (void)game;
    return false;
#endif
}

std::int64_t CurrentUtcMs() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}
}

Json ReadGameProbeStatus(const fs::path& source) {
    const auto game = ValidateGame(source);
    const auto probe = game / "Mods/Wub.IntegrationProbe.dll";
    Json result = {
        {"schema", "wub.probe.result.v1"},
        {"status_schema", "wub.probe.status.v1"},
        {"probe_installed", detail::IsRegular(probe)},
        {"status_present", false},
        {"connected", false},
        {"game_process_verified", false},
        {"heartbeat_recent", false},
        {"status_reason", "NO_PROBE_HEARTBEAT"},
        {"read_only", true},
        {"game_files_modified", false},
        {"host_connected", false},
        {"note", "This independent callback probe never proves WMR Host, a Melon plugin, or gameplay integration."}
    };

    const auto base = game / "UserData/Wmr";
    const auto folder = base / "Probe";
    for (const auto& dir : {base, folder}) {
        if (IsUnsafePath(dir)) throw Error("UNSAFE_PROBE_DIRECTORY");
        if (fs::exists(dir) && !fs::is_directory(dir))
            throw Error("INVALID_PROBE_DIRECTORY");
    }
    const auto file = folder / "status.json";
    if (!fs::exists(file)) return result;
    if (!detail::IsRegular(file) || fs::file_size(file) > 2048)
        throw Error("UNSAFE_PROBE_STATUS_FILE");
    const auto status = ReadJson(file, 2048);
    if (status.value("schema", "") != "wub.probe.status.v1" ||
        status.value("game_app_id", "") != AppId ||
        status.value("probe_version", "") != "0.1.0" ||
        !status.contains("pid") || !status.at("pid").is_number_integer() ||
        !status.contains("utc_ms") || !status.at("utc_ms").is_number_integer() ||
        !status.contains("status") || !status.at("status").is_string() ||
        !status.contains("update_ticks") ||
        !status.at("update_ticks").is_number_integer())
        throw Error("INVALID_PROBE_STATUS");

    const auto pid = status.at("pid").get<int>();
    const auto utc = status.at("utc_ms").get<std::int64_t>();
    const auto ticks = status.at("update_ticks").get<std::int64_t>();
    const auto state = status.at("status").get<std::string>();
    if (pid <= 0 || utc <= 0 || ticks < 0 || ticks > 1000000000 ||
        (state != "RUNNING" && state != "STOPPED"))
        throw Error("INVALID_PROBE_STATE");

    const auto now = CurrentUtcMs();
    const bool recent = (now - utc <= MaxProbeAgeMs &&
                         utc - now <= MaxFutureProbeSkewMs);
    const bool verified = VerifiedGamePid(pid, game);
    const bool connected = state == "RUNNING" && recent && verified &&
                           result.at("probe_installed").get<bool>();
    result["status_present"] = true;
    result["game_process_verified"] = verified;
    result["heartbeat_recent"] = recent;
    result["connected"] = connected;
    result["status_reason"] = connected ? "PROBE_CONNECTED" :
        !result.at("probe_installed").get<bool>() ? "PROBE_DLL_NOT_INSTALLED" :
        state == "STOPPED" ? "PROBE_STOPPED" :
        !recent ? "STALE_PROBE_HEARTBEAT" :
        !verified ? "GAME_PROCESS_NOT_VERIFIED" : "NOT_RUNNING";
    result["pid"] = pid;
    result["utc_ms"] = utc;
    result["update_ticks"] = ticks;
    result["state"] = state;
    return result;
}
} // namespace wmr
