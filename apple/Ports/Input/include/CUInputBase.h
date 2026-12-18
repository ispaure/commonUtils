// Input module base: CUPortsBase.h plus nullability helpers. Pointers in the
// C sections of the Input headers carry nullability only when compiled as
// Objective-C(++), where the Objective-C sections already require complete
// annotations; plain C and C++ see no Clang extension.
#ifndef CU_INPUT_BASE_H
#define CU_INPUT_BASE_H

#include "CUPortsBase.h"

#if defined(__OBJC__) && defined(__clang__)
#define CU_INPUT_ASSUME_NONNULL_BEGIN _Pragma("clang assume_nonnull begin")
#define CU_INPUT_ASSUME_NONNULL_END _Pragma("clang assume_nonnull end")
#define CU_INPUT_NULLABLE _Nullable
#else
#define CU_INPUT_ASSUME_NONNULL_BEGIN
#define CU_INPUT_ASSUME_NONNULL_END
#define CU_INPUT_NULLABLE
#endif

#endif
