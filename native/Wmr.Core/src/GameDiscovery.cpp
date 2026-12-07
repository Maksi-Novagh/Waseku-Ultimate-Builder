// Read-only Steam library discovery. Never executes code or changes game files.
#include "Internal.h"
#include <algorithm>
#include <array>
#include <regex>
#include <string>
#ifdef _WIN32
#include <windows.h>
#endif

namespace wmr {
namespace {
constexpr std::uintmax_t MaxVdfBytes = 256 * 1024;
constexpr std::size_t MaxLibraries = 32;

void AddLibrary(std::vector<fs::path>& libraries, const fs::path& value) {
    if (libraries.size() >= MaxLibraries || !value.is_absolute() ||
        value.empty() || value.native().size() > 2048) return;
    if (std::find(libraries.begin(), libraries.end(), value) == libraries.end())
        libraries.push_back(value);
}

std::string DecodeVdfPath(std::string value) {
    // Steam's VDF commonly writes backslashes doubled. Other backslash
    // escapes are left untouched rather than interpreted as code.
    std::string decoded;
    decoded.reserve(value.size());
    for (std::size_t i = 0; i < value.size(); ++i) {
        if (value[i] == '\\' && i + 1 < value.size() && value[i + 1] == '\\') {
            decoded.push_back('\\');
            ++i;
        } else {
            decoded.push_back(value[i]);
        }
    }
    return decoded;
}

#ifdef _WIN32
fs::path EnvironmentPath(const wchar_t* key) {
    const DWORD count = GetEnvironmentVariableW(key, nullptr, 0);
    if (!count || count > 32768) return {};
    std::wstring value(static_cast<std::size_t>(count), L'\0');
    const DWORD written = GetEnvironmentVariableW(key, value.data(), count);
    if (written == 0 || written >= count) return {};
    value.resize(written);
    return fs::path(value);
}
fs::path SteamRegistryPath() {
    DWORD type = 0;
    DWORD size = 0;
    const auto key = L"Software\\Valve\\Steam";
    if (RegGetValueW(HKEY_CURRENT_USER, key, L"SteamPath",
                     RRF_RT_REG_SZ, &type, nullptr, &size) != ERROR_SUCCESS ||
        size == 0 || size > 65536) return {};
    std::wstring value(size / sizeof(wchar_t), L'\0');
    if (RegGetValueW(HKEY_CURRENT_USER, key, L"SteamPath",
                     RRF_RT_REG_SZ, &type, value.data(), &size) != ERROR_SUCCESS)
        return {};
    value.resize(wcsnlen_s(value.c_str(), value.size()));
    return fs::path(value);
}
#endif
} // namespace

Json DiscoverDataCenterFromSteamRoot(const fs::path& steamRoot) {
    Json result = {
        {"schema", "wub.game-discovery.v1"},
        {"found", false},
        {"game_dir", nullptr},
        {"workshop_dir", nullptr},
        {"searched_libraries", 0},
        {"game_files_modified", false}
    };
    if (!steamRoot.is_absolute() || !fs::is_directory(steamRoot) ||
        IsUnsafePath(steamRoot)) return result;

    std::vector<fs::path> libraries;
    AddLibrary(libraries, steamRoot);
    const auto vdf = steamRoot / "steamapps/libraryfolders.vdf";
    if (fs::is_regular_file(vdf) && !IsUnsafePath(vdf) &&
        fs::file_size(vdf) <= MaxVdfBytes) {
        try {
            const auto text = detail::ReadText(vdf, MaxVdfBytes);
            const std::regex libraryPath(R"VDF("path"\s*"([^"]{1,2048})")VDF",
                                         std::regex::icase);
            for (std::sregex_iterator it(text.begin(), text.end(), libraryPath), end;
                 it != end && libraries.size() < MaxLibraries; ++it) {
                try {
                    const auto decoded = DecodeVdfPath((*it)[1].str());
                    AddLibrary(libraries, PathFromUtf8(decoded));
                } catch (const std::exception&) {
                    // Ignore an invalid candidate; never trust VDF contents.
                }
            }
        } catch (const std::exception&) {
            // Corrupt local Steam metadata must not prevent WUB startup.
        }
    }

    for (const auto& library : libraries) {
        result["searched_libraries"] = result["searched_libraries"].get<int>() + 1;
        if (!fs::is_directory(library) || IsUnsafePath(library)) continue;
        const auto candidate = library / "steamapps/common/Data Center";
        const auto exe = candidate / "Data Center.exe";
        if (!fs::is_directory(candidate) || IsUnsafePath(candidate) ||
            !fs::is_regular_file(exe) || IsUnsafePath(exe)) continue;
        try {
            result["game_dir"] = Utf8(ValidateGame(candidate));
            const auto workshop = library / "steamapps/workshop/content/4170200";
            if (fs::is_directory(workshop) && !IsUnsafePath(workshop))
                result["workshop_dir"] = Utf8(fs::canonical(workshop));
            result["found"] = true;
            return result;
        } catch (const std::exception&) {
            // A malformed or unavailable library is not a user-facing error.
        }
    }
    return result;
}

Json DiscoverLocalDataCenter() {
    Json failure = {
        {"schema", "wub.game-discovery.v1"},
        {"found", false}, {"game_dir", nullptr}, {"workshop_dir", nullptr},
        {"searched_libraries", 0}, {"game_files_modified", false}
    };
#ifdef _WIN32
    std::vector<fs::path> steamRoots;
    const auto overridePath = EnvironmentPath(L"STEAM_PATH");
    if (!overridePath.empty()) AddLibrary(steamRoots, overridePath);
    const auto installed = SteamRegistryPath();
    if (!installed.empty()) AddLibrary(steamRoots, installed);
    for (const auto* key : {L"ProgramFiles(x86)", L"ProgramFiles"}) {
        const auto base = EnvironmentPath(key);
        if (!base.empty()) AddLibrary(steamRoots, base / "Steam");
    }
    for (const auto& candidate : steamRoots) {
        try {
            auto result = DiscoverDataCenterFromSteamRoot(candidate);
            if (result.value("found", false)) return result;
            failure["searched_libraries"] =
                failure["searched_libraries"].get<int>() +
                result.value("searched_libraries", 0);
        } catch (const std::exception&) {
            // Automatic discovery must never stop the GUI from launching.
        }
    }
#endif
    return failure;
}
} // namespace wmr
