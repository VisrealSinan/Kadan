#pragma once

#ifdef _WIN32
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <filesystem>
#include <span>
#include <stdexcept>
#include <windows.h>

namespace kadan::platform {
inline void write_new_output(
    const std::filesystem::path& path,
    std::span<const std::uint8_t> bytes,
    const std::atomic_bool& cancel
) {
    if (cancel.load())
        throw std::runtime_error("output_cancelled");
    HANDLE file = CreateFileW(
        path.c_str(),
        GENERIC_WRITE,
        0,
        nullptr,
        CREATE_NEW,
        FILE_ATTRIBUTE_NORMAL,
        nullptr
    );
    if (file == INVALID_HANDLE_VALUE)
        throw std::runtime_error("output_create");
    try {
        while (!bytes.empty()) {
            if (cancel.load())
                throw std::runtime_error("output_cancelled");
            DWORD count = 0;
            if (!WriteFile(
                    file,
                    bytes.data(),
                    DWORD(std::min(bytes.size(), std::size_t(1024 * 1024))),
                    &count,
                    nullptr
                )
                || !count)
                throw std::runtime_error("output_write");
            bytes = bytes.subspan(count);
        }
        if (cancel.load())
            throw std::runtime_error("output_cancelled");
        const bool closed = CloseHandle(file) != 0;
        file = INVALID_HANDLE_VALUE;
        if (!closed)
            throw std::runtime_error("output_close");
    } catch (...) {
        if (file != INVALID_HANDLE_VALUE)
            CloseHandle(file);
        DeleteFileW(path.c_str());
        throw;
    }
}
}  // namespace kadan::platform
#endif
