// Offline-only WUB map snapshot validation. No game process, asset or save access.
#include "Internal.h"
#include <array>
#include <cmath>

namespace wmr {
namespace {
constexpr std::uintmax_t MaxMapBytes = 8 * 1024 * 1024;
constexpr std::size_t MaxFloorCount = 16;
constexpr std::size_t MaxBoxCount = 20000;
constexpr double MaxCoordinate = 100000.0;

double Number(const Json& value) {
    if (!value.is_number()) throw Error("MAP_NON_NUMERIC_COORDINATE");
    const double n = value.get<double>();
    if (!std::isfinite(n) || std::abs(n) > MaxCoordinate)
        throw Error("MAP_COORDINATE_OUT_OF_RANGE");
    return n;
}

std::array<double, 3> Vector3(const Json& value) {
    if (!value.is_array() || value.size() != 3)
        throw Error("MAP_INVALID_VECTOR3");
    return {Number(value[0]), Number(value[1]), Number(value[2])};
}

std::string MapId(const Json& obj, const char* key) {
    const auto id = detail::RequiredString(obj, key, 64);
    if (!detail::Match(id, R"([A-Za-z0-9][A-Za-z0-9_-]{0,63})"))
        throw Error("MAP_INVALID_IDENTIFIER");
    return id;
}
}

Json ValidateMapSnapshot(const Json& doc) {
    detail::ExactKeys(doc, {"schema", "origin", "game_build_fingerprint",
        "scene_id", "captured_utc", "coordinate_system", "bounds",
        "floors", "boxes"}, "MAP_UNEXPECTED_OR_MISSING_FIELDS");
    if (doc.at("schema") != "wub.map.snapshot.v1" ||
        doc.at("coordinate_system") != "unity-local-y-up")
        throw Error("MAP_UNKNOWN_SCHEMA_OR_COORDINATE_SYSTEM");

    const auto origin = detail::RequiredString(doc, "origin", 32);
    if (origin != "synthetic" && origin != "observed-local")
        throw Error("MAP_UNKNOWN_ORIGIN");
    const auto fingerprint = detail::RequiredString(doc, "game_build_fingerprint", 64);
    if (origin == "synthetic") {
        if (fingerprint != "synthetic") throw Error("MAP_BAD_SYNTHETIC_PROVENANCE");
    } else if (!detail::Match(fingerprint, R"([a-fA-F0-9]{64})")) {
        throw Error("MAP_OBSERVED_BUILD_FINGERPRINT_REQUIRED");
    }
    const auto scene = MapId(doc, "scene_id");
    const auto time = detail::RequiredString(doc, "captured_utc", 32);
    if (!detail::Match(time, R"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)"))
        throw Error("MAP_INVALID_CAPTURE_TIMESTAMP");

    const auto& bounds = doc.at("bounds");
    detail::ExactKeys(bounds, {"min", "max"}, "MAP_INVALID_BOUNDS");
    const auto min = Vector3(bounds.at("min"));
    const auto max = Vector3(bounds.at("max"));
    for (std::size_t axis = 0; axis < 3; ++axis) {
        if (min[axis] >= max[axis])
            throw Error("MAP_INVALID_BOUNDS");
    }
    if (!doc.at("floors").is_array() ||
        doc.at("floors").empty() ||
        doc.at("floors").size() > MaxFloorCount)
        throw Error("MAP_INVALID_FLOOR_COUNT");
    if (!doc.at("boxes").is_array() ||
        doc.at("boxes").size() > MaxBoxCount)
        throw Error("MAP_INVALID_BOX_COUNT");

    std::set<std::string> floors;
    Json floorSummaries = Json::array();
    for (const auto& floor : doc.at("floors")) {
        detail::ExactKeys(floor, {"id", "label", "y"},
                          "MAP_INVALID_FLOOR_FIELDS");
        const auto id = MapId(floor, "id");
        const auto label = detail::RequiredString(floor, "label", 96);
        const auto y = Number(floor.at("y"));
        if (!floors.insert(id).second) throw Error("MAP_DUPLICATE_FLOOR_ID");
        if (y < min[1] || y > max[1])
            throw Error("MAP_FLOOR_OUTSIDE_BOUNDS");
        floorSummaries.push_back({{"id", id}, {"label", label},
                                  {"y", y}, {"boxes", 0}});
    }

    std::set<std::string> boxIds;
    Json kindCounts = {{"floor", 0}, {"wall", 0},
                       {"rack", 0}, {"equipment", 0}, {"other", 0}};
    for (const auto& box : doc.at("boxes")) {
        detail::ExactKeys(box, {"id", "floor_id", "kind", "center", "size"},
                          "MAP_INVALID_BOX_FIELDS");
        const auto id = MapId(box, "id");
        if (!boxIds.insert(id).second) throw Error("MAP_DUPLICATE_BOX_ID");
        const auto floor = MapId(box, "floor_id");
        if (!floors.contains(floor)) throw Error("MAP_UNKNOWN_FLOOR");
        const auto kind = detail::RequiredString(box, "kind", 24);
        if (!kindCounts.contains(kind)) throw Error("MAP_UNKNOWN_BOX_KIND");
        const auto center = Vector3(box.at("center"));
        const auto size = Vector3(box.at("size"));
        for (std::size_t axis = 0; axis < 3; ++axis) {
            if (size[axis] <= 0.0 || center[axis] - size[axis] * 0.5 < min[axis] - 0.001 ||
                center[axis] + size[axis] * 0.5 > max[axis] + 0.001)
                throw Error("MAP_BOX_OUTSIDE_BOUNDS_OR_BAD_SIZE");
        }
        kindCounts[kind] = kindCounts[kind].get<int>() + 1;
        for (auto& item : floorSummaries)
            if (item["id"] == floor)
                item["boxes"] = item["boxes"].get<int>() + 1;
    }

    return {
        {"schema", "wub.map.summary.v1"},
        {"snapshot_schema", "wub.map.snapshot.v1"},
        {"origin", origin},
        {"scene_id", scene},
        {"game_build_fingerprint", fingerprint},
        {"captured_utc", time},
        {"coordinate_system", "unity-local-y-up"},
        {"bounds", bounds},
        {"floors", floorSummaries},
        {"box_count", boxIds.size()},
        {"kinds", kindCounts},
        {"offline_geometry_only", true},
        {"live_player_position_available", false},
        {"teleport_available", false},
        {"shop_available", false},
        {"game_files_modified", false},
        {"game_saves_read_or_written", false}
    };
}

Json InspectMapSnapshot(const fs::path& file) {
    if (!fs::is_regular_file(file) || IsUnsafePath(file))
        throw Error("MAP_FILE_MISSING_OR_UNSAFE");
    const auto doc = ReadJson(file, MaxMapBytes);
    auto summary = ValidateMapSnapshot(doc);
    // Informational fingerprint of the *snapshot*, not trust or ownership proof.
    summary["snapshot_sha256"] = HashFile(file, MaxMapBytes);
    return summary;
}
} // namespace wmr
