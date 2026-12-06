cmake_minimum_required(VERSION 3.20)
project(daytona_native_test_dependencies LANGUAGES C)
set(MINIZ_SOURCE "${CMAKE_CURRENT_LIST_DIR}/../../vendor/Keisho/3rdparty/miniz")
file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/miniz-gen")
file(WRITE "${CMAKE_BINARY_DIR}/miniz-gen/miniz_export.h"
    "#pragma once\n#define MINIZ_EXPORT\n#define MINIZ_NO_EXPORT\n")
add_library(sm2_miniz STATIC
    "${MINIZ_SOURCE}/miniz.c"
    "${MINIZ_SOURCE}/miniz_tdef.c"
    "${MINIZ_SOURCE}/miniz_tinfl.c"
    "${MINIZ_SOURCE}/miniz_zip.c")
target_include_directories(sm2_miniz PUBLIC "${MINIZ_SOURCE}" "${CMAKE_BINARY_DIR}/miniz-gen")
target_compile_definitions(sm2_miniz PUBLIC MINIZ_NO_ZLIB_COMPATIBLE_NAMES)
set_target_properties(sm2_miniz PROPERTIES C_STANDARD 11)
