# libcu_ports.so for an Android port: the platform-neutral C core (ports/)
# with the JNI glue the Kotlin frontends call. include() this file from the
# app's native CMake, then call cu_ports_android_library():
#
#   include(${COMMON_UTILS}/android/Ports/jni/cu_ports.cmake)
#   cu_ports_android_library(cu_ports)
#   target_link_libraries(main PRIVATE cu_ports)   # the game calls the core too
#
# The library is shared so the process holds one copy of the core's state
# (the diagnostics journal) for the Kotlin and native sides alike. Gradle
# packages it with the app's other native libraries; CorePorts.load() loads it.
include("${CMAKE_CURRENT_LIST_DIR}/../../../ports/ports.cmake")

function(cu_ports_android_library name)
  if(NOT ANDROID)
    message(FATAL_ERROR "cu_ports_android_library builds for Android only")
  endif()
  cu_ports_core_library(${name}_core)
  add_library(${name} SHARED "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/cu_ports_jni.c")
  # The core goes into this library whole and only here: consumers get its
  # headers, never a second static copy.
  target_include_directories(${name} PUBLIC $<TARGET_PROPERTY:${name}_core,INTERFACE_INCLUDE_DIRECTORIES>)
  add_dependencies(${name} ${name}_core)
  target_link_options(${name} PRIVATE "-Wl,--whole-archive" "$<TARGET_FILE:${name}_core>" "-Wl,--no-whole-archive"
      "-Wl,-z,max-page-size=16384")
  target_link_libraries(${name} PRIVATE log m)
  set_target_properties(${name} PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED ON OUTPUT_NAME cu_ports)
  target_compile_options(${name} PRIVATE -O2 -Wall -Wextra -Werror)
endfunction()
