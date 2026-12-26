// Power saving for game ports: a lower frame rate while the player saves battery or
// the device runs hot.
//
// - While Low Power Mode is on (Settings > Battery, or Control Center), or the
//   device's thermal state is serious or critical, a game runs at
//   CUPowerSavingFrameRate (30) frames a second at most. It goes back to its own
//   rate when both end. iOS does not do this for a game: Low Power Mode only
//   holds a ProMotion screen at 60 Hz, and the game still renders every frame.
// - "Save battery in Low Power Mode" (CUPowerSavingKey, a Bool in the standard
//   user defaults, on unless the player turns it off) is the player's switch.
//   CULauncher shows it in a Battery section of "Display & Sound" for an app
//   whose delegate returns YES from launcherShowsPowerSavingSetting:.
//
// The port applies the cap wherever it sets its frame rate: call
// CUPowerSavingFrameCap with the rate the game asked for, and again from
// CUPowerSavingObserve's block when the state changes.
//
// Header-only, so a port adds no source file. Objective-C (and Objective-C++)
// only: a C engine calls it from its .m/.mm glue.
#ifndef CU_POWER_SAVING_H
#define CU_POWER_SAVING_H

#ifdef __OBJC__
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

#define CUPowerSavingKey @"CUPowerSaving"
#define CUPowerSavingFrameRate 30

// Posted (object nil) after CULauncher saves a new choice for CUPowerSavingKey.
#define CUPowerSavingDidChangeNotification @"CUPowerSavingDidChange"

typedef NS_ENUM(NSInteger, CUPowerSavingReason) {
    CUPowerSavingReasonNone = 0,
    CUPowerSavingReasonLowPowerMode,
    CUPowerSavingReasonHeat,
};

// The player's choice: on unless they turned it off.
static inline BOOL CUPowerSavingEnabled(void) {
    id value = [NSUserDefaults.standardUserDefaults objectForKey:CUPowerSavingKey];
    return [value isKindOfClass:NSNumber.class] ? [value boolValue] : YES;
}

// Why to save power for this state, or None. Low Power Mode wins over heat.
static inline CUPowerSavingReason CUPowerSavingReasonFor(BOOL enabled, BOOL lowPowerMode,
                                                         NSProcessInfoThermalState thermal) {
    if (!enabled) return CUPowerSavingReasonNone;
    if (lowPowerMode) return CUPowerSavingReasonLowPowerMode;
    if (thermal >= NSProcessInfoThermalStateSerious) return CUPowerSavingReasonHeat;
    return CUPowerSavingReasonNone;
}

// Why to save power now, or None.
static inline CUPowerSavingReason CUPowerSavingCurrentReason(void) {
    NSProcessInfo *info = NSProcessInfo.processInfo;
    return CUPowerSavingReasonFor(CUPowerSavingEnabled(), info.lowPowerModeEnabled, info.thermalState);
}

// A short name for logs: "none", "low power mode" or "heat".
static inline const char *CUPowerSavingReasonName(CUPowerSavingReason reason) {
    switch (reason) {
        case CUPowerSavingReasonLowPowerMode: return "low power mode";
        case CUPowerSavingReasonHeat: return "heat";
        case CUPowerSavingReasonNone: break;
    }
    return "none";
}

// The frame rate to use when the game asks for `wanted` (0 or less: no limit) and
// `reason` holds: at most CUPowerSavingFrameRate while saving power, else `wanted`.
static inline NSInteger CUPowerSavingFrameCapFor(NSInteger wanted, CUPowerSavingReason reason) {
    if (reason == CUPowerSavingReasonNone) return wanted;
    return wanted > 0 && wanted < CUPowerSavingFrameRate ? wanted : CUPowerSavingFrameRate;
}

// The frame rate to use now when the game asks for `wanted` (0 or less: no limit).
static inline NSInteger CUPowerSavingFrameCap(NSInteger wanted) {
    return CUPowerSavingFrameCapFor(wanted, CUPowerSavingCurrentReason());
}

// Calls `change` on the main queue now and each time the reason may have changed:
// Low Power Mode, the thermal state or the player's choice. Keep the returned
// observers for [NSNotificationCenter.defaultCenter removeObserver:] to stop.
static inline NSArray<id> *CUPowerSavingObserve(void (^change)(CUPowerSavingReason reason)) {
    dispatch_async(dispatch_get_main_queue(), ^{ change(CUPowerSavingCurrentReason()); });
    NSMutableArray<id> *observers = [NSMutableArray array];
    for (NSNotificationName name in @[ NSProcessInfoPowerStateDidChangeNotification,
                                       NSProcessInfoThermalStateDidChangeNotification,
                                       CUPowerSavingDidChangeNotification ])
        [observers addObject:[NSNotificationCenter.defaultCenter addObserverForName:name object:nil
            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
                (void)note;
                change(CUPowerSavingCurrentReason());
            }]];
    return observers;
}

NS_ASSUME_NONNULL_END
#endif  // __OBJC__
#endif  // CU_POWER_SAVING_H
