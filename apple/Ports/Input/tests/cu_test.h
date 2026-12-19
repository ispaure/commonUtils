// Minimal host test harness for the Input module (C, C++ and Objective-C).
#ifndef CU_TEST_H
#define CU_TEST_H

#include <math.h>
#include <stdio.h>

static int cu_test_failures;
static int cu_test_checks;

#define CU_CHECK(condition)                                                          \
    do {                                                                             \
        ++cu_test_checks;                                                            \
        if (!(condition)) {                                                          \
            ++cu_test_failures;                                                      \
            fprintf(stderr, "%s:%d: check failed: %s\n", __FILE__, __LINE__, #condition); \
        }                                                                            \
    } while (0)

#define CU_CHECK_NEAR(a, b, tolerance) CU_CHECK(fabs((double)(a) - (double)(b)) <= (tolerance))

#define CU_TEST_RESULT(name)                                                          \
    (printf("%s: %d checks, %d failures\n", name, cu_test_checks, cu_test_failures), \
     cu_test_failures ? 1 : 0)

// Deterministic pseudo-random doubles in [lo, hi).
static unsigned long long cu_test_seed = 0x9E3779B97F4A7C15ull;
__attribute__((unused)) static double cu_test_random(double lo, double hi) {
    cu_test_seed = cu_test_seed * 6364136223846793005ull + 1442695040888963407ull;
    return lo + (hi - lo) * (double)(cu_test_seed >> 11) / 9007199254740992.0;
}

#endif
