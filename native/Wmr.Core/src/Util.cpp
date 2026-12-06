#include "Internal.h"
#include <array>
#include <cstdint>
#include <iomanip>
#include <iterator>
#include <random>
#include <system_error>
#ifdef _WIN32
#include <windows.h>
#include <bcrypt.h>
#else
#include <openssl/sha.h>
#endif

namespace wmr {
    std::string Utf8(const fs::path& path) {
        const auto text = path.generic_u8string();
        return {reinterpret_cast<const char*>(text.data()), text.size()};
    }

    fs::path PathFromUtf8(const std::string& value) {
        return fs::u8path(value);
    }

    bool IsUnsafePath(const fs::path& path) {
        if (fs::is_symlink(path)) return true;
#ifdef _WIN32
        if (fs::exists(path)) {
            const auto attributes = ::GetFileAttributesW(path.c_str());
            if (attributes == INVALID_FILE_ATTRIBUTES ||
                (attributes & FILE_ATTRIBUTE_REPARSE_POINT)) return true;
        }
#endif
        return false;
    }

    std::string HashFile(const fs::path& path, std::uintmax_t maxBytes) {
        if (!fs::is_regular_file(path) || IsUnsafePath(path))
            throw Error("HASH_FILE_MISSING_OR_UNSAFE");
        const auto size = fs::file_size(path);
        if (size == 0 || size > maxBytes)
            throw Error("HASH_FILE_SIZE_OUT_OF_RANGE");
        std::ifstream input(path, std::ios::binary);
        if (!input) throw Error("HASH_FILE_UNREADABLE");
        std::array<char, 65536> buffer{};
        std::array<unsigned char, 32> result{};
#ifdef _WIN32
        BCRYPT_ALG_HANDLE alg{};
        BCRYPT_HASH_HANDLE hash{};
        auto cleanup = [&] {
            if (hash) BCryptDestroyHash(hash);
            if (alg) BCryptCloseAlgorithmProvider(alg, 0);
        };
        if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) {
            cleanup(); throw Error("SHA256_UNAVAILABLE");
        }
        if (BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0) < 0) {
            cleanup(); throw Error("SHA256_UNAVAILABLE");
        }
        try {
            while (input) {
                input.read(buffer.data(), static_cast<std::streamsize>(buffer.size()));
                const auto n = input.gcount();
                if (n > 0 && BCryptHashData(hash, reinterpret_cast<PUCHAR>(buffer.data()),
                                            static_cast<ULONG>(n), 0) < 0)
                    throw Error("SHA256_UPDATE_FAILED");
            }
            if (!input.eof() || BCryptFinishHash(hash, result.data(),
                                                 static_cast<ULONG>(result.size()), 0) < 0)
                throw Error("SHA256_FINALIZE_FAILED");
        } catch (...) {
            cleanup(); throw;
        }
        cleanup();
#else
        SHA256_CTX ctx{};
        if (!SHA256_Init(&ctx)) throw Error("SHA256_INIT_FAILED");
        while (input) {
            input.read(buffer.data(), static_cast<std::streamsize>(buffer.size()));
            const auto n = input.gcount();
            if (n > 0 && !SHA256_Update(&ctx, buffer.data(), static_cast<std::size_t>(n)))
                throw Error("SHA256_UPDATE_FAILED");
        }
        if (!input.eof() || !SHA256_Final(result.data(), &ctx))
            throw Error("SHA256_FINALIZE_FAILED");
#endif
        std::ostringstream text;
        text << std::hex << std::setfill('0');
        for (unsigned char byte : result)
            text << std::setw(2) << static_cast<int>(byte);
        return text.str();
    }

    Json ReadJson(const fs::path& path, std::uintmax_t maxBytes) {
        try {
            const auto text = detail::ReadText(path, maxBytes);
            auto result = Json::parse(text, nullptr, true, true);
            if (!result.is_object()) throw Error("JSON_ROOT_NOT_OBJECT");
            return result;
        } catch (const Json::parse_error&) {
            throw Error("INVALID_JSON");
        }
    }
}

namespace wmr::detail {
    std::string ReadText(const fs::path& file, std::uintmax_t maxBytes) {
        if (!IsRegular(file) || fs::file_size(file) > maxBytes)
            throw Error("FILE_MISSING_OR_TOO_LARGE");
        std::ifstream stream(file, std::ios::binary);
        if (!stream) throw Error("FILE_UNREADABLE");
        std::string contents{std::istreambuf_iterator<char>{stream},
                             std::istreambuf_iterator<char>{}};
        if (contents.size() > maxBytes || stream.bad())
            throw Error("FILE_READ_INCOMPLETE");
        return contents;
    }

    std::string UniqueTag() {
        std::random_device device;
        const auto a = static_cast<std::uint64_t>(device());
        const auto b = static_cast<std::uint64_t>(device());
        std::ostringstream stream;
        stream << std::hex << a << b;
        return stream.str();
    }

    void AtomicWriteNew(const fs::path& target, const std::string& bytes) {
        if (IsUnsafePath(target) || IsUnsafePath(target.parent_path()) ||
            fs::exists(target))
            throw Error("OUTPUT_ALREADY_EXISTS_OR_UNSAFE");
        fs::create_directories(target.parent_path());
        const auto temporary = target.parent_path() /
            ("." + Utf8(target.filename()) + "." + UniqueTag() + ".tmp");
        try {
            {
                std::ofstream out(temporary, std::ios::binary | std::ios::trunc);
                if (!out) throw Error("TEMP_OUTPUT_UNWRITABLE");
                out.write(bytes.data(), static_cast<std::streamsize>(bytes.size()));
                out.flush();
                if (!out) throw Error("TEMP_OUTPUT_WRITE_FAILED");
            }
#ifdef _WIN32
            // Without MOVEFILE_REPLACE_EXISTING, a second Studio process
            // cannot overwrite another in-flight command.
            if (!MoveFileExW(temporary.c_str(), target.c_str(),
                             MOVEFILE_WRITE_THROUGH))
                throw Error("ATOMIC_CREATE_NEW_FAILED");
#else
            // POSIX rename can overwrite; hard-link creation is atomic and
            // fails when the destination already exists.
            fs::create_hard_link(temporary, target);
            fs::remove(temporary);
#endif
        } catch (...) {
            std::error_code ec;
            fs::remove(temporary, ec);
            throw;
        }
    }

    void AtomicWrite(const fs::path& target, const std::string& bytes) {
        if (IsUnsafePath(target) || IsUnsafePath(target.parent_path()))
            throw Error("UNSAFE_OUTPUT_TARGET");
        fs::create_directories(target.parent_path());
        const auto temp = target.parent_path() / ("." + Utf8(target.filename()) +
                                                 "." + UniqueTag() + ".tmp");
        try {
            {
                std::ofstream out(temp, std::ios::binary | std::ios::trunc);
                if (!out) throw Error("TEMP_OUTPUT_UNWRITABLE");
                out.write(bytes.data(), static_cast<std::streamsize>(bytes.size()));
                out.flush();
                if (!out) throw Error("TEMP_OUTPUT_WRITE_FAILED");
            }
#ifdef _WIN32
            if (!MoveFileExW(temp.c_str(), target.c_str(),
                             MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
                throw Error("ATOMIC_REPLACE_FAILED");
#else
            fs::rename(temp, target);
#endif
        } catch (...) {
            std::error_code ec;
            fs::remove(temp, ec);
            throw;
        }
    }
}
