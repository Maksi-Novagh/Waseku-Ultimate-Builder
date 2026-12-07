cmake_minimum_required(VERSION 3.24)
project(WasekuModRuntimeNative VERSION 0.1.0 LANGUAGES CXX)

option(WMR_BUILD_GUI "Build native C++/WinRT WinUI 3 Studio" ${WIN32})
option(WMR_BUILD_TESTS "Build native offline regression tests" ON)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Pinned upstream dependency. Never auto-update unreviewed parser code.
# SHA-256 from the official nlohmann/json v3.12.0 GitHub release.
include(FetchContent)
FetchContent_Declare(nlohmann_json
  URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
  URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
  DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
FetchContent_MakeAvailable(nlohmann_json)

add_library(wmr_core STATIC
    Wmr.Core/src/Util.cpp
    Wmr.Core/src/Packages.cpp
    Wmr.Core/src/Operations.cpp
    Wmr.Core/src/DevSync.cpp
    Wmr.Core/src/Profiles.cpp
    Wmr.Core/src/GameBridge.cpp
    Wmr.Core/src/GameProbe.cpp
    Wmr.Core/src/GameDiscovery.cpp
    Wmr.Core/src/MapSnapshot.cpp
    Wmr.Core/include/wmr/Core.h
    Wmr.Core/src/Internal.h)
target_include_directories(wmr_core PUBLIC Wmr.Core/include)
target_link_libraries(wmr_core PUBLIC nlohmann_json::nlohmann_json)
if(WIN32)
    target_compile_definitions(wmr_core PRIVATE UNICODE _UNICODE WIN32_LEAN_AND_MEAN NOMINMAX)
    target_link_libraries(wmr_core PRIVATE Bcrypt.lib Advapi32.lib)
else()
    find_package(OpenSSL REQUIRED COMPONENTS Crypto)
    target_link_libraries(wmr_core PRIVATE OpenSSL::Crypto)
endif()

add_executable(wmr-native Wmr.Cli/main.cpp)
target_link_libraries(wmr-native PRIVATE wmr_core)
if(WIN32)
    target_compile_definitions(wmr-native PRIVATE UNICODE _UNICODE)
endif()

if(WMR_BUILD_TESTS)
    enable_testing()
    add_executable(wmr-native-tests Wmr.Core/tests/CoreTests.cpp)
    target_link_libraries(wmr-native-tests PRIVATE wmr_core)
    add_test(NAME wmr-native-core COMMAND wmr-native-tests)
endif()

if(WMR_BUILD_GUI)
    if(NOT WIN32)
        message(FATAL_ERROR "WinUI 3 is Windows-only; use -DWMR_BUILD_GUI=OFF")
    endif()
    add_subdirectory(Wmr.Studio)
endif()
