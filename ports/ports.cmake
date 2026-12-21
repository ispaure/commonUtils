# The platform-neutral C core of the commonUtils port modules (see Ports.md).
# include() this file, then call cu_ports_core_library(<name> [MODULES ...]):
# it adds a static library of the core's C sources with its include folders
# public. MODULES picks some of Input, Diagnostics (default: both; the display
# fit math is header-only, ExternalDisplay/include, and always public).
#
#   include(${CMAKE_SOURCE_DIR}/vendor/commonUtils/ports/ports.cmake)
#   cu_ports_core_library(commonutils_ports_core)
#   target_link_libraries(game PRIVATE commonutils_ports_core)
#
# Works for Android (NDK), iOS and macOS builds. Built with the library's own
# flags: a game's forced includes and defines are not the core's.
set(CU_PORTS_CORE "${CMAKE_CURRENT_LIST_DIR}")

function(cu_ports_core_library name)
  cmake_parse_arguments(CU "" "" "MODULES" ${ARGN})
  if(NOT CU_MODULES)
    set(CU_MODULES Input Diagnostics)
  endif()
  set(sources)
  set(includes "${CU_PORTS_CORE}/Common/include" "${CU_PORTS_CORE}/ExternalDisplay/include")
  foreach(module IN LISTS CU_MODULES)
    if(module STREQUAL "Input")
      list(APPEND sources "${CU_PORTS_CORE}/Input/src/cu_input_math.c" "${CU_PORTS_CORE}/Input/src/cu_gyro.c"
          "${CU_PORTS_CORE}/Input/src/cu_menu_nav.c" "${CU_PORTS_CORE}/Input/src/cu_touch_layout.c")
    elseif(module STREQUAL "Diagnostics")
      list(APPEND sources "${CU_PORTS_CORE}/Diagnostics/src/CUDiagnostics.c")
    else()
      message(FATAL_ERROR "cu_ports_core_library: unknown module ${module}")
    endif()
    list(APPEND includes "${CU_PORTS_CORE}/${module}/include")
  endforeach()
  add_library(${name} STATIC ${sources})
  target_include_directories(${name} PUBLIC ${includes})
  set_target_properties(${name} PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED ON POSITION_INDEPENDENT_CODE ON)
  target_compile_options(${name} PRIVATE -O2)
  if(NOT APPLE)
    target_link_libraries(${name} PUBLIC m)
  endif()
endfunction()
