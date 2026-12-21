// Shared macros for the commonUtils port modules: the platform-neutral C core
// (ports/), the Apple frontends (apple/Ports) and the Android JNI glue
// (android/Ports). Every public header includes this file. Headers stay
// includable from C, C++, Objective-C and Objective-C++; Objective-C
// declarations sit behind __OBJC__ so plain C engines can include the same
// header, and nothing here needs an Apple SDK.
#ifndef CU_PORTS_BASE_H
#define CU_PORTS_BASE_H

#ifdef __APPLE__
#include <Availability.h>
#include <TargetConditionals.h>
#endif
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
#define CU_EXTERN_C_BEGIN extern "C" {
#define CU_EXTERN_C_END }
#else
#define CU_EXTERN_C_BEGIN
#define CU_EXTERN_C_END
#endif

// Exported functions keep C linkage from C++ and Objective-C++ too, also when
// a header declares them outside a CU_EXTERN_C block (next to Objective-C API).
// CU_EXPORT includes `extern`: use it alone, for functions and constants.
#ifdef __cplusplus
#define CU_EXPORT extern "C" __attribute__((visibility("default")))
#else
#define CU_EXPORT extern __attribute__((visibility("default")))
#endif

// Nullability for pointers in the C sections of headers that also declare
// Objective-C API (which requires complete annotations). Plain C and C++
// translation units see no Clang extension.
#if defined(__OBJC__) && defined(__clang__)
#define CU_NULLABLE _Nullable
#define CU_NONNULL _Nonnull
#else
#define CU_NULLABLE
#define CU_NONNULL
#endif

// iOS 27 SDK APIs are compiled only with that SDK and called behind
// @available, so a port still builds with an older Xcode.
#if defined(__IPHONE_OS_VERSION_MAX_ALLOWED) && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
#define CU_HAS_IOS27_SDK 1
#else
#define CU_HAS_IOS27_SDK 0
#endif
#if defined(__IPHONE_OS_VERSION_MAX_ALLOWED) && __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100
#define CU_HAS_IOS27_1_SDK 1
#else
#define CU_HAS_IOS27_1_SDK 0
#endif

#endif
