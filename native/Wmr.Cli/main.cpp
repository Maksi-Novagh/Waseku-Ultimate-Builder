#include <wmr/Core.h>
#include <algorithm>
#include <iostream>
#include <optional>
#include <set>
#include <string>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#endif

namespace {
    using wmr::Error;
    using wmr::Json;

    std::string Option(const std::vector<std::string>& args, const std::string& flag,
                       bool mandatory = false) {
        auto it = std::find(args.begin(), args.end(), flag);
        if (it == args.end()) {
            if (mandatory) throw Error("MISSING_ARGUMENT_" + flag);
            return {};
        }
        if (++it == args.end() || (!it->empty() && it->starts_with("--")))
            throw Error("VALUE_REQUIRED_" + flag);
        return *it;
    }

    bool Flag(const std::vector<std::string>& args, const std::string& name) {
        return std::find(args.begin(), args.end(), name) != args.end();
    }

    std::vector<std::string> ItemList(const std::vector<std::string>& args) {
        const auto text = Option(args, "--items", true);
        std::vector<std::string> ids;
        std::size_t start = 0;
        while (start < text.size()) {
            auto end = text.find_first_of(",;", start);
            if (end == std::string::npos) end = text.size();
            if (end == start) throw Error("EMPTY_APPROVAL_ITEM");
            ids.push_back(text.substr(start, end - start));
            start = end + 1;
        }
        return ids;
    }

    Json Dispatch(const std::vector<std::string>& args) {
        if (args.empty()) throw Error("MISSING_COMMAND");
        const auto& command = args[0];
        if (command == "version")
            return {{"schema", "wmr.native.v1"}, {"version", "0.1.0"},
                    {"language", "C++20"}, {"python_required", false},
                    {"steam_app_id", wmr::AppId}};
        if (command == "discover") {
            const auto root = Option(args, "--steam-root");
            return root.empty() ? wmr::DiscoverLocalDataCenter() :
                wmr::DiscoverDataCenterFromSteamRoot(wmr::PathFromUtf8(root));
        }
        if (command == "scan") {
            return wmr::InventoryJson(wmr::Scan(
                wmr::PathFromUtf8(Option(args, "--root", true))));
        }
        if (command == "events") {
            const auto payload = wmr::ReadJson(
                wmr::PathFromUtf8(Option(args, "--file", true)), 32768);
            wmr::ValidateEvents(payload);
            return {{"result", "PASS"}, {"schema", "wmr.events.v1"},
                    {"code_executed", false}};
        }
        if (command == "map-summary") {
            return wmr::InspectMapSnapshot(
                wmr::PathFromUtf8(Option(args, "--file", true)));
        }
        if (command == "profile-compare") {
            return wmr::CompareProfiles(
                wmr::PathFromUtf8(Option(args, "--left", true)),
                wmr::PathFromUtf8(Option(args, "--right", true)));
        }
        const auto game = wmr::PathFromUtf8(Option(args, "--game-dir", true));
        if (command == "integration-gate") {
            // Same fail-closed presentation used in WinUI Studio.
            // Malformed heartbeat data cannot hide a foreign-proxy block.
            const auto boot = wmr::Preflight(game);
            Json probe = Json::object(), bridge = Json::object();
            try { probe = wmr::ReadGameProbeStatus(game); }
            catch (const std::exception&) {}
            try { bridge = wmr::ReadGameBridgeStatus(game); }
            catch (const std::exception&) {}
            return wmr::ExplainGameIntegrationGate(boot, probe, bridge);
        }
        if (command == "game-probe") {
            return wmr::ReadGameProbeStatus(game);
        }
        if (command == "game-bridge") {
            return wmr::ReadGameBridgeStatus(game);
        }
        if (command == "game-reload") {
            return wmr::RequestGameApprovedRefresh(
                game, Flag(args, "--confirm"));
        }
        if (command == "profile-export") {
            return wmr::ExportProfile(
                game, wmr::PathFromUtf8(Option(args, "--out", true)));
        }
        if (command == "crash-check") {
            return wmr::DiagnoseStartup(game);
        }
        if (command == "preflight") {
            const auto root = Option(args, "--root");
            return wmr::Preflight(game, root.empty()
                ? std::nullopt
                : std::optional<wmr::fs::path>(wmr::PathFromUtf8(root)));
        }
        if (command == "legacy")
            return wmr::InspectExistingLegacy(game);
        if (command == "safe-on" || command == "safe-off")
            return wmr::SafeMode(game, command == "safe-on", Flag(args, "--confirm"));
        if (command == "approve") {
            const auto inventory = wmr::Scan(wmr::PathFromUtf8(Option(args, "--root", true)));
            return wmr::ApplyApproval(game, inventory, ItemList(args),
                                     Flag(args, "--accept-code-risk"));
        }
        if (command == "dev-sync") {
            return wmr::SyncDeveloperPackage(
                game, wmr::PathFromUtf8(Option(args, "--manifest", true)),
                wmr::PathFromUtf8(Option(args, "--payload", true)),
                Option(args, "--item-id", true));
        }
        throw Error("UNKNOWN_COMMAND");
    }

    int Run(const std::vector<std::string>& args) {
        try {
            std::cout << Dispatch(args).dump(2) << '\n';
            return 0;
        } catch (const Error& e) {
            std::cout << Json({{"result", "FAIL"}, {"reason", e.what()}}).dump() << '\n';
        } catch (const Json::exception&) {
            std::cout << Json({{"result", "FAIL"}, {"reason", "INVALID_JSON_FIELDS"}}).dump() << '\n';
        } catch (const std::filesystem::filesystem_error&) {
            std::cout << Json({{"result", "FAIL"}, {"reason", "FILESYSTEM_OPERATION_FAILED"}}).dump() << '\n';
        } catch (const std::exception&) {
            std::cout << Json({{"result", "FAIL"}, {"reason", "UNEXPECTED_NATIVE_ERROR"}}).dump() << '\n';
        }
        return 2;
    }
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
    std::vector<std::string> args;
    for (int i = 1; i < argc; ++i) {
        const int chars = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS,
                                             argv[i], -1, nullptr, 0,
                                             nullptr, nullptr);
        if (chars <= 1) return 2;
        std::string utf8(static_cast<std::size_t>(chars), '\0');
        WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, argv[i], -1,
                            utf8.data(), chars, nullptr, nullptr);
        utf8.pop_back();
        args.push_back(utf8);
    }
    return Run(args);
}
#else
int main(int argc, char** argv) {
    std::vector<std::string> arguments;
    for (int i = 1; i < argc; ++i)
        arguments.emplace_back(argv[i]);
    return Run(arguments);
}
#endif
