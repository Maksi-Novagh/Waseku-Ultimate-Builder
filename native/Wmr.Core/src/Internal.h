#pragma once
#include "wmr/Core.h"
#include <algorithm>
#include <chrono>
#include <cctype>
#include <fstream>
#include <regex>
#include <set>
#include <sstream>
#include <string_view>

namespace wmr::detail {
    inline bool IsRegular(const fs::path& p) {
        return fs::is_regular_file(p) && !IsUnsafePath(p);
    }
    inline std::string LowerAscii(std::string s) {
        for (auto& ch : s) {
            ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
        }
        return s;
    }
    inline bool Match(const std::string& value, const char* expression) {
        return std::regex_match(value, std::regex(expression, std::regex::ECMAScript));
    }
    inline std::string RequiredString(const Json& data, const char* key,
                                      std::size_t limit = 160) {
        if (!data.is_object() || !data.contains(key) || !data.at(key).is_string())
            throw Error(std::string("INVALID_") + key);
        auto result = data.at(key).get<std::string>();
        if (result.empty() || result.size() > limit ||
            std::any_of(result.begin(), result.end(), [](unsigned char c) {
                return c < 32 || c == 127;
            }))
            throw Error(std::string("INVALID_") + key);
        return result;
    }
    inline void ExactKeys(const Json& data, const std::set<std::string>& expected,
                          const char* error) {
        if (!data.is_object() || data.size() != expected.size())
            throw Error(error);
        for (const auto& pair : data.items())
            if (!expected.contains(pair.key())) throw Error(error);
    }
    inline fs::path Child(const fs::path& dir, const std::string& filename) {
        if (!Match(filename, R"([A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.(?:dll|json))"))
            throw Error("INVALID_PACKAGE_FILENAME");
        auto result = dir / PathFromUtf8(filename);
        if (IsUnsafePath(result))
            throw Error("UNSAFE_PACKAGE_SYMLINK");
        return result;
    }
    std::string ReadText(const fs::path& file, std::uintmax_t maxBytes);
    void AtomicWrite(const fs::path& target, const std::string& bytes);
    // Atomic create-if-absent: concurrent Studio instances must never
    // overwrite an already queued command.
    void AtomicWriteNew(const fs::path& target, const std::string& bytes);
    std::string UniqueTag();
}
