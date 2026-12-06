#include "Internal.h"
#include <algorithm>
#include <limits>
#include <unordered_set>

namespace wmr {
namespace {
    const std::set<std::string> kManagedKeys = {
        "schema", "id", "name", "version", "runtime_api",
        "entry_assembly", "entry_type", "capabilities"
    };
    const std::set<std::string> kEventsKeys = {
        "schema", "id", "name", "version", "runtime_api",
        "entry_data", "capabilities"
    };
    const std::set<std::string> kEventFileKeys = {
        "schema", "on_load", "on_scene_loaded", "on_interval", "interval_seconds"
    };
    bool HasSuffix(const fs::path& path, const std::vector<std::string>& parts) {
        auto cursor = path;
        for (const auto& segment : parts) {
            if (detail::LowerAscii(Utf8(cursor.filename())) != detail::LowerAscii(segment))
                return false;
            cursor = cursor.parent_path();
        }
        return true;
    }
    void CheckAncestors(const fs::path& root, unsigned count) {
        auto cursor = root;
        for (unsigned i = 0; i < count; ++i) {
            if (!fs::is_directory(cursor) || IsUnsafePath(cursor))
                throw Error("PACKAGE_ROOT_REPARSE_OR_MISSING");
            cursor = cursor.parent_path();
        }
    }
    void CheckOneMessage(const std::string& value, bool allowsScene) {
        if (value.empty() || value.size() > 180)
            throw Error("EVENT_MESSAGE_LENGTH");
        for (unsigned char ch : value)
            if (ch < 32 || ch == 127) throw Error("EVENT_CONTROL_CHARACTER");
        auto text = value;
        if (allowsScene) {
            const std::string token = "{scene}";
            std::size_t position = 0;
            while ((position = text.find(token, position)) != std::string::npos) {
                text.erase(position, token.size());
            }
        }
        if (text.find('{') != std::string::npos || text.find('}') != std::string::npos)
            throw Error("EVENT_PLACEHOLDER_NOT_SUPPORTED");
    }
    void CheckMessageList(const Json& events, const char* name, bool scene) {
        if (!events.contains(name) || !events.at(name).is_array() ||
            events.at(name).size() > 8)
            throw Error("INVALID_EVENT_LIST");
        for (const auto& line : events.at(name)) {
            if (!line.is_string()) throw Error("INVALID_EVENT_MESSAGE");
            CheckOneMessage(line.get<std::string>(), scene);
        }
    }
    std::vector<std::string> CheckCapabilities(const Json& data) {
        if (!data.contains("capabilities") ||
            !data.at("capabilities").is_array() ||
            data.at("capabilities").size() > 3)
            throw Error("INVALID_CAPABILITIES");
        std::vector<std::string> result;
        std::set<std::string> seen;
        for (const auto& entry : data.at("capabilities")) {
            if (!entry.is_string()) throw Error("INVALID_CAPABILITY_TYPE");
            auto capability = entry.get<std::string>();
            if (capability != "logging" && capability != "events.scene" &&
                capability != "events.update")
                throw Error("UNSUPPORTED_CAPABILITY");
            if (!seen.insert(capability).second)
                throw Error("DUPLICATE_CAPABILITY");
            result.push_back(capability);
        }
        return result;
    }
} // namespace

fs::path ValidatePackageRoot(const fs::path& source) {
    if (!fs::is_directory(source) || IsUnsafePath(source))
        throw Error("PACKAGE_ROOT_MISSING_OR_UNSAFE");
    auto root = fs::canonical(source);
    const bool steam = HasSuffix(root, {AppId, "content", "workshop", "steamapps"});
    const bool local = HasSuffix(root, {"DevMods", "Wmr", "UserData"}) &&
                        detail::IsRegular(root.parent_path().parent_path().parent_path() /
                                          "Data Center.exe");
    if (!steam && !local)
        throw Error("NOT_DATA_CENTER_WORKSHOP_OR_DEV_ROOT");
    CheckAncestors(root, 4);
    return root;
}

void ValidateEvents(const Json& file) {
    detail::ExactKeys(file, kEventFileKeys, "INVALID_EVENT_SCHEMA");
    if (detail::RequiredString(file, "schema", 64) != EventsSchema)
        throw Error("UNSUPPORTED_EVENT_SCHEMA");
    CheckMessageList(file, "on_load", false);
    CheckMessageList(file, "on_scene_loaded", true);
    CheckMessageList(file, "on_interval", false);
    if (!file.contains("interval_seconds") ||
        !file.at("interval_seconds").is_number_integer() ||
        file.at("interval_seconds").is_boolean()) throw Error("INVALID_EVENT_INTERVAL");
    const auto seconds = file.at("interval_seconds").get<int>();
    if (seconds < 10 || seconds > 3600) throw Error("INVALID_EVENT_INTERVAL");
}

Package ValidatePackage(const fs::path& folder) {
    if (IsUnsafePath(folder) || !fs::is_directory(folder))
        throw Error("UNSAFE_PACKAGE_DIRECTORY");
    const auto manifest = ReadJson(folder / "wmr.mod.json", 16384);
    if (!manifest.contains("schema") || !manifest.at("schema").is_string())
        throw Error("INVALID_MANIFEST_SCHEMA");
    const auto schema = manifest.at("schema").get<std::string>();
    const bool isManaged = schema == ManagedSchema;
    const bool isEvent = schema == EventsSchema;
    if (!isManaged && !isEvent) throw Error("UNSUPPORTED_MANIFEST_SCHEMA");
    detail::ExactKeys(manifest, isManaged ? kManagedKeys : kEventsKeys,
                      "INVALID_MANIFEST_FIELDS");
    Package package{};
    package.itemId = Utf8(folder.filename());
    package.kind = isManaged ? "managed" : "events";
    package.id = detail::RequiredString(manifest, "id", 100);
    package.name = detail::RequiredString(manifest, "name", 80);
    package.version = detail::RequiredString(manifest, "version", 70);
    if (!detail::Match(package.id, R"([a-z][a-z0-9]*(?:[.-][a-z0-9]+){1,12})"))
        throw Error("INVALID_MOD_ID");
    if (!detail::Match(package.version, R"((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[a-zA-Z0-9.-]+)?)"))
        throw Error("INVALID_SEMVER");
    if (!manifest.at("runtime_api").is_number_integer() ||
        manifest.at("runtime_api").is_boolean() ||
        manifest.at("runtime_api").get<int>() != 1)
        throw Error("UNSUPPORTED_WMR_API_VERSION");
    package.capabilities = CheckCapabilities(manifest);

    if (isManaged) {
        package.entry = detail::RequiredString(manifest, "entry_assembly", 104);
        package.entryType = detail::RequiredString(manifest, "entry_type", 200);
        if (!detail::Match(package.entry, R"([A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.dll)") ||
            !detail::Match(package.entryType, R"([A-Za-z_][A-Za-z0-9_.+]{1,200})"))
            throw Error("INVALID_MANAGED_ENTRY");
    } else {
        package.entry = detail::RequiredString(manifest, "entry_data", 104);
        if (!detail::Match(package.entry, R"([A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.json)"))
            throw Error("INVALID_EVENT_FILENAME");
        const auto data = ReadJson(detail::Child(folder, package.entry), 32768);
        ValidateEvents(data);
        const auto needsLogging =
            !data.at("on_load").empty() ||
            !data.at("on_scene_loaded").empty() ||
            !data.at("on_interval").empty();
        auto has = [&](const char* cap) {
            return std::find(package.capabilities.begin(),
                             package.capabilities.end(), cap) != package.capabilities.end();
        };
        if ((needsLogging && !has("logging")) ||
            (!data.at("on_scene_loaded").empty() && !has("events.scene")) ||
            (!data.at("on_interval").empty() && !has("events.update")))
            throw Error("EVENT_CAPABILITY_NOT_DECLARED");
    }
    package.sha256 = HashFile(detail::Child(folder, package.entry), isManaged
                             ? 20 * 1024 * 1024 : 32768);
    return package;
}

Inventory Scan(const fs::path& source) {
    Inventory inventory{};
    inventory.root = ValidatePackageRoot(source);
    inventory.sourceType = detail::LowerAscii(Utf8(inventory.root.filename())) ==
                           "devmods" ? "local-dev" : "steam-workshop-folder";
    std::set<std::string> ids;
    for (const auto& directory : fs::directory_iterator(inventory.root)) {
        const auto filename = Utf8(directory.path().filename());
        if (!detail::Match(filename, R"([1-9][0-9]{0,19})")) continue;
        if (++inventory.inspectedFolders > 10000)
            throw Error("WORKSHOP_ITEM_COUNT_LIMIT");
        if (IsUnsafePath(directory.path()) || !directory.is_directory()) {
            inventory.rejected.push_back({{"workshop_item_id", filename},
                                          {"reason", "UNSAFE_ITEM_FOLDER"}});
            continue;
        }
        if (!fs::exists(directory.path() / "wmr.mod.json"))
            continue; // existing Melon-only Workshop folders are not auto-loaded
        try {
            auto package = ValidatePackage(directory.path());
            if (!ids.insert(package.id).second)
                throw Error("DUPLICATE_WMR_MOD_ID");
            inventory.packages.push_back(std::move(package));
        } catch (const Error& e) {
            inventory.rejected.push_back({{"workshop_item_id", filename},
                                          {"reason", e.what()}});
        } catch (const Json::exception&) {
            inventory.rejected.push_back({{"workshop_item_id", filename},
                                          {"reason", "INVALID_PACKAGE_JSON"}});
        }
    }
    std::sort(inventory.packages.begin(), inventory.packages.end(),
              [](const auto& a, const auto& b) { return a.id < b.id; });
    return inventory;
}

Json InventoryJson(const Inventory& inventory) {
    auto items = Json::array();
    for (const auto& p : inventory.packages) {
        Json item = {
            {"workshop_item_id", p.itemId}, {"id", p.id},
            {"name", p.name}, {"version", p.version}, {"kind", p.kind},
            {"capabilities", p.capabilities}, {"sha256", p.sha256}
        };
        if (p.kind == "managed") {
            item["entry_assembly"] = p.entry;
            item["entry_type"] = p.entryType;
        } else item["entry_data"] = p.entry;
        items.push_back(std::move(item));
    }
    return {
        {"schema", "wmr.discovery.v1"},
        {"game_app_id", AppId},
        {"workshop_root", Utf8(inventory.root)},
        {"source_type", inventory.sourceType},
        {"downloaded_item_folders_checked", inventory.inspectedFolders},
        {"wmr_packages", items},
        {"rejected_wmr_packages", inventory.rejected},
        {"steam_subscription_verified", false},
        {"code_execution_enabled", false},
        {"note", "Filesystem scan is not Steam subscription evidence. No DLL loaded."}
    };
}
} // namespace wmr
