cmake_minimum_required(VERSION 3.24)
project(live2motion_ultrahdr_bridge LANGUAGES C CXX)

include(FetchContent)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "Build static libraries" FORCE)

if(MSVC)
  set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>" CACHE STRING "" FORCE)
endif()

# Pinned upstream encoder release. v1.5.1 can emit both ISO 21496-1 and XMP
# gain-map metadata when both build options are enabled below.
set(UHDR_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(UHDR_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(UHDR_BUILD_BENCHMARK OFF CACHE BOOL "" FORCE)
set(UHDR_BUILD_FUZZERS OFF CACHE BOOL "" FORCE)
set(UHDR_BUILD_DEPS ON CACHE BOOL "" FORCE)
set(UHDR_ENABLE_GLES OFF CACHE BOOL "" FORCE)
set(UHDR_ENABLE_SMPTE2094_50 OFF CACHE BOOL "" FORCE)
set(UHDR_ENABLE_INSTALL OFF CACHE BOOL "" FORCE)
set(UHDR_WRITE_ISO ON CACHE BOOL "" FORCE)
set(UHDR_WRITE_XMP ON CACHE BOOL "" FORCE)

FetchContent_Declare(
  libultrahdr
  GIT_REPOSITORY https://github.com/google/libultrahdr.git
  GIT_TAG v1.5.1
  GIT_SHALLOW TRUE
)
FetchContent_MakeAvailable(libultrahdr)

if(NOT TARGET core)
  message(FATAL_ERROR "Pinned libultrahdr build did not define the expected core target")
endif()

add_executable(live2motion_ultrahdr_bridge main.cpp)
target_include_directories(live2motion_ultrahdr_bridge PRIVATE
  "\${libultrahdr_SOURCE_DIR}"
)
target_link_libraries(live2motion_ultrahdr_bridge PRIVATE core)
target_compile_features(live2motion_ultrahdr_bridge PRIVATE cxx_std_17)

if(MSVC)
  target_compile_options(live2motion_ultrahdr_bridge PRIVATE /W4 /permissive-)
else()
  target_compile_options(live2motion_ultrahdr_bridge PRIVATE -Wall -Wextra -Werror)
endif()
