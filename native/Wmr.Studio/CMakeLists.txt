# Native C++/WinRT WinUI 3 UI, built with Microsoft's supported WinApp SDK.
# A programmatic Fluent UI avoids XAML codegen and MSBuild custom IDL.
set(WMR_WINAPP_DIR "${CMAKE_CURRENT_SOURCE_DIR}/.winapp")
if(NOT EXISTS "${WMR_WINAPP_DIR}/include/winrt/Microsoft.UI.Xaml.h")
  message(FATAL_ERROR
    "WinApp SDK headers missing. Run 'winapp restore' in native/Wmr.Studio first; see docs/WMR_NATIVE_STUDIO.md")
endif()
if(CMAKE_SYSTEM_PROCESSOR MATCHES "ARM64|aarch64")
  set(WMR_WINAPP_ARCH arm64)
else()
  set(WMR_WINAPP_ARCH x64)
endif()

add_executable(WmrStudio WIN32 main.cpp app.manifest)
target_compile_features(WmrStudio PRIVATE cxx_std_20)
target_link_libraries(WmrStudio PRIVATE wmr_core WindowsApp.lib OneCoreUap.lib
    Microsoft.WindowsAppRuntime.Bootstrap.lib shell32.lib ole32.lib)
target_include_directories(WmrStudio PRIVATE "${WMR_WINAPP_DIR}/include")
target_link_directories(WmrStudio PRIVATE "${WMR_WINAPP_DIR}/lib/${WMR_WINAPP_ARCH}")
target_compile_definitions(WmrStudio PRIVATE UNICODE _UNICODE WIN32_LEAN_AND_MEAN NOMINMAX)
target_compile_options(WmrStudio PRIVATE /bigobj /EHsc /utf-8)
set_target_properties(WmrStudio PROPERTIES OUTPUT_NAME "WMR-Studio")

set(WMR_WINAPP_BIN "${WMR_WINAPP_DIR}/bin/${WMR_WINAPP_ARCH}")
if(EXISTS "${WMR_WINAPP_BIN}")
  add_custom_command(TARGET WmrStudio POST_BUILD
    COMMAND "${CMAKE_COMMAND}" -E copy_directory
    "${WMR_WINAPP_BIN}" "$<TARGET_FILE_DIR:WmrStudio>"
    COMMENT "Copying pinned Windows App SDK runtime DLLs")
endif()
