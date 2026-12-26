// Host test for CUPowerSaving.h's rules (the reason for a state and the frame cap).
#import "CUPowerSaving.h"
#include <stdio.h>
#include <stdlib.h>

static int failures;
#define CHECK(cond) do { if (!(cond)) { fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); failures++; } } while (0)

int main(void) {
    @autoreleasepool {
        // Off: never saves power.
        CHECK(CUPowerSavingReasonFor(NO, YES, NSProcessInfoThermalStateCritical) == CUPowerSavingReasonNone);
        // Low Power Mode, and it wins over heat.
        CHECK(CUPowerSavingReasonFor(YES, YES, NSProcessInfoThermalStateNominal) == CUPowerSavingReasonLowPowerMode);
        CHECK(CUPowerSavingReasonFor(YES, YES, NSProcessInfoThermalStateCritical) == CUPowerSavingReasonLowPowerMode);
        // Heat from serious up; fair is normal under load.
        CHECK(CUPowerSavingReasonFor(YES, NO, NSProcessInfoThermalStateFair) == CUPowerSavingReasonNone);
        CHECK(CUPowerSavingReasonFor(YES, NO, NSProcessInfoThermalStateSerious) == CUPowerSavingReasonHeat);
        CHECK(CUPowerSavingReasonFor(YES, NO, NSProcessInfoThermalStateCritical) == CUPowerSavingReasonHeat);
        CHECK(CUPowerSavingReasonFor(YES, NO, NSProcessInfoThermalStateNominal) == CUPowerSavingReasonNone);

        // The cap: the game's own rate when not saving, at most 30 when saving, and 30 for "no limit".
        CHECK(CUPowerSavingFrameCapFor(120, CUPowerSavingReasonNone) == 120);
        CHECK(CUPowerSavingFrameCapFor(0, CUPowerSavingReasonNone) == 0);
        CHECK(CUPowerSavingFrameCapFor(120, CUPowerSavingReasonLowPowerMode) == CUPowerSavingFrameRate);
        CHECK(CUPowerSavingFrameCapFor(60, CUPowerSavingReasonHeat) == CUPowerSavingFrameRate);
        CHECK(CUPowerSavingFrameCapFor(0, CUPowerSavingReasonLowPowerMode) == CUPowerSavingFrameRate);
        CHECK(CUPowerSavingFrameCapFor(-1, CUPowerSavingReasonLowPowerMode) == CUPowerSavingFrameRate);
        CHECK(CUPowerSavingFrameCapFor(24, CUPowerSavingReasonLowPowerMode) == 24);

        // The player's choice: on when unset, else what they saved.
        NSUserDefaults *defaults = NSUserDefaults.standardUserDefaults;
        id saved = [defaults objectForKey:CUPowerSavingKey];
        [defaults removeObjectForKey:CUPowerSavingKey];
        CHECK(CUPowerSavingEnabled());
        [defaults setBool:NO forKey:CUPowerSavingKey];
        CHECK(!CUPowerSavingEnabled());
        CHECK(CUPowerSavingCurrentReason() == CUPowerSavingReasonNone);
        CHECK(CUPowerSavingFrameCap(120) == 120);
        if (saved) [defaults setObject:saved forKey:CUPowerSavingKey];
        else [defaults removeObjectForKey:CUPowerSavingKey];

        CHECK(strcmp(CUPowerSavingReasonName(CUPowerSavingReasonLowPowerMode), "low power mode") == 0);
        CHECK(strcmp(CUPowerSavingReasonName(CUPowerSavingReasonNone), "none") == 0);
    }
    if (failures) return EXIT_FAILURE;
    printf("power saving: all checks passed\n");
    return EXIT_SUCCESS;
}
