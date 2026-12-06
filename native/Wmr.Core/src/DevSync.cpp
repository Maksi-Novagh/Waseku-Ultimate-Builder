#include "Internal.h"
#include <fstream>
#include <set>

namespace wmr {
namespace {
    inline constexpr const char* DevStateSchema = "wmr.local-dev-stage.v1";

    fs::path WmrDevRoot(const fs::path& game) {
        const auto root = ValidateGame(game) / "UserData";
        if (!fs::is_directory(root) || IsUnsafePath(root))
            throw Error("USERDATA_MISSING_OR_UNSAFE");
        const auto wmr = root / "Wmr";
        const auto dev = wmr / "DevMods";
        for (const auto& path : {wmr, dev})
            if (IsUnsafePath(path) || (fs::exists(path) && !fs::is_directory(path)))
                throw Error("UNSAFE_WMR_DEV_ROOT");
        fs::create_directories(dev);
        return dev;
    }

    void CheckOwned(const fs::path& folder) {
        const auto stateFile = folder / "wmr.devstate.json";
        if (!detail::IsRegular(stateFile)) throw Error("DEV_MOD_NOT_OWNED_BY_WMR");
        const auto state = ReadJson(stateFile, 8192);
        if (state.value("schema", "") != DevStateSchema ||
            !state.contains("manifest_sha256") ||
            !state.contains("payload_sha256") ||
            !state.contains("payload_file") ||
            !state.at("payload_file").is_string())
            throw Error("DEV_STATE_UNRECOGNIZED");
        const auto name = state.at("payload_file").get<std::string>();
        const std::set<std::string> expected = {
            "wmr.mod.json", name, "wmr.devstate.json"
        };
        std::set<std::string> actual;
        for (const auto& item : fs::directory_iterator(folder)) {
            if (!item.is_regular_file() || IsUnsafePath(item.path()))
                throw Error("DEV_MOD_FILES_CHANGED");
            actual.insert(Utf8(item.path().filename()));
        }
        if (actual != expected ||
            !state.at("manifest_sha256").is_string() ||
            !state.at("payload_sha256").is_string() ||
            HashFile(folder / "wmr.mod.json", 16384) !=
                state.at("manifest_sha256").get<std::string>() ||
            HashFile(folder / PathFromUtf8(name)) !=
                state.at("payload_sha256").get<std::string>())
            throw Error("DEV_MOD_FILES_CHANGED");
    }
}

Json SyncDeveloperPackage(const fs::path& game, const fs::path& manifestFile,
                          const fs::path& payloadFile, const std::string& itemId) {
    if (!detail::Match(itemId, R"([1-9][0-9]{0,19})"))
        throw Error("INVALID_DEV_ITEM_ID");
    if (!detail::IsRegular(manifestFile) || !detail::IsRegular(payloadFile))
        throw Error("DEV_SOURCE_MISSING_OR_UNSAFE");
    const auto manifest = ReadJson(manifestFile, 16384);
    if (!manifest.contains("schema") || !manifest.at("schema").is_string())
        throw Error("INVALID_DEV_MANIFEST");
    const auto isManaged = manifest.at("schema") == ManagedSchema;
    const auto isEvents = manifest.at("schema") == EventsSchema;
    if (!isManaged && !isEvents) throw Error("UNKNOWN_DEV_FORMAT");
    const auto key = isManaged ? "entry_assembly" : "entry_data";
    if (detail::RequiredString(manifest, key, 104) !=
        Utf8(payloadFile.filename()))
        throw Error("DEV_PAYLOAD_NAME_MISMATCH");

    const auto root = WmrDevRoot(game);
    const auto target = root / PathFromUtf8(itemId);
    if (IsUnsafePath(target) || (fs::exists(target) && !fs::is_directory(target)))
        throw Error("UNSAFE_DEV_PACKAGE_TARGET");
    if (fs::exists(target)) CheckOwned(target);

    const auto staged = root / ("." + itemId + ".stage-" + detail::UniqueTag());
    const auto backup = root / ("." + itemId + ".backup-" + detail::UniqueTag());
    const auto payloadHash = HashFile(payloadFile);
    const auto manifestHash = HashFile(manifestFile, 16384);
    bool displacedExisting = false;
    bool newInstalled = false;
    try {
        fs::create_directory(staged);
        fs::copy_file(manifestFile, staged / "wmr.mod.json",
                      fs::copy_options::none);
        fs::copy_file(payloadFile, staged / payloadFile.filename(),
                      fs::copy_options::none);
        if (HashFile(staged / "wmr.mod.json", 16384) != manifestHash ||
            HashFile(staged / payloadFile.filename()) != payloadHash)
            throw Error("DEV_STAGE_HASH_MISMATCH");
        auto validated = ValidatePackage(staged);
        if (validated.sha256 != payloadHash)
            throw Error("DEV_STAGE_PACKAGE_VALIDATION_FAILED");
        const Json stageState = {
            {"schema", DevStateSchema},
            {"manifest_sha256", manifestHash},
            {"payload_file", Utf8(payloadFile.filename())},
            {"payload_sha256", payloadHash}
        };
        detail::AtomicWrite(staged / "wmr.devstate.json", stageState.dump(2) + "\n");

        if (fs::exists(target)) {
            fs::rename(target, backup);
            displacedExisting = true;
        }
        fs::rename(staged, target);
        newInstalled = true;
        if (displacedExisting) {
            // Previous directory has been checked and WMR-owned.
            std::error_code cleanupError;
            fs::remove_all(backup, cleanupError);
        }
        return {
            {"category", "WMR_NATIVE_LOCAL_DEV_SYNCED"},
            {"item_id", itemId},
            {"mod_id", validated.id},
            {"kind", validated.kind},
            {"sha256", validated.sha256},
            {"approved", false},
            {"no_code_executed", true},
            {"no_game_saves_changed", true},
            {"note", "Reapprove the changed hash, then click Hot reload in WMR Hub."}
        };
    } catch (...) {
        std::error_code ignore;
        if (newInstalled) fs::remove_all(target, ignore);
        if (displacedExisting && fs::exists(backup) && !fs::exists(target))
            fs::rename(backup, target, ignore);
        if (fs::exists(staged)) fs::remove_all(staged, ignore);
        throw;
    }
}
} // namespace wmr
