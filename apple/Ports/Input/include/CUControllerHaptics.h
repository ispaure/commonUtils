// Game controller haptics on GCController.haptics with Core Haptics.
//
// - Event pulses (NOLF2): an app registers numbered pulses (a transient hit
//   plus an optional low continuous tail) and plays them by number. Players
//   are cached per event. A pulse requested while the engine is still
//   starting replays only if the engine comes up within a short window, so a
//   delayed motor start never replays a burst of old shots.
// - Continuous rumble (FlatOut 2): set a level 0..1 every frame; one looping
//   continuous vibration follows it through the intensity control. A dual
//   low/high level drives the left/right handle motors where the controller
//   exposes them, else the strongest level on the default motor.
// - Engines stop on background, audio interruptions or idle auto-shutdown;
//   stop/reset handlers drop the players and the next request restarts the
//   engine (failed starts retry after a delay).
// The Objective-C object is main-thread only; the C API may be called from
// any thread (off-main calls are dispatched asynchronously to main).
#ifndef CU_CONTROLLER_HAPTICS_H
#define CU_CONTROLLER_HAPTICS_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

typedef struct CUHapticPulse {
    float intensity;            // Transient strength 0..1.
    float sharpness;            // Transient sharpness 0..1.
    double tail;                // Seconds of continuous tail; 0 = transient only.
    float tail_intensity_scale; // Tail intensity = intensity * scale. NOLF2: .42.
    float tail_sharpness;       // NOLF2: .12.
} CUHapticPulse;

#define CU_HAPTIC_TAIL_INTENSITY_SCALE 0.42f
#define CU_HAPTIC_TAIL_SHARPNESS 0.12f

static inline CUHapticPulse CUHapticPulseMake(float intensity, float sharpness, double tail) {
    CUHapticPulse pulse = {intensity, sharpness, tail, CU_HAPTIC_TAIL_INTENSITY_SCALE, CU_HAPTIC_TAIL_SHARPNESS};
    return pulse;
}

// Shared instance (CUControllerHaptics.shared).
CU_EXPORT void CUControllerHapticsSetEnabled(bool enabled);
CU_EXPORT bool CUControllerHapticsEnabled(void);
// Bind `enabled` to a boolean NSUserDefaults key (NULL unbinds); a missing
// or non-number value means `default_value`.
CU_EXPORT void CUControllerHapticsBindDefaultsKey(const char *CU_INPUT_NULLABLE key, bool default_value);
// Re-target to GCController.current (else the first controller) on every
// request (FlatOut 2). Default false: the app calls Use*Controller.
CU_EXPORT void CUControllerHapticsSetFollowsCurrentController(bool follows);
CU_EXPORT void CUControllerHapticsUseCurrentController(void);
CU_EXPORT void CUControllerHapticsUseNoController(void);
CU_EXPORT void CUControllerHapticsRegisterPulse(int event, CUHapticPulse pulse);
CU_EXPORT void CUControllerHapticsPlay(int event);
// Ad-hoc pulse; `duration` is the continuous tail (0 = transient only).
CU_EXPORT void CUControllerHapticsPulse(float intensity, float sharpness, double duration);
// Continuous rumble 0..1 on the default motor; 0 stops it.
CU_EXPORT void CUControllerHapticsSetLevel(float level);
// Low (heavy, left handle) and high (light, right handle) frequency levels.
CU_EXPORT void CUControllerHapticsSetLevels(float low, float high);
CU_EXPORT void CUControllerHapticsStop(void);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class GCController;

NS_ASSUME_NONNULL_BEGIN

@interface CUControllerHaptics : NSObject
@property(class, nonatomic, readonly) CUControllerHaptics *shared;

// NO stops every engine and ignores requests until re-enabled. YES.
@property(nonatomic) BOOL enabled;
// When set, `enabled` follows this boolean key (observed for changes).
@property(nonatomic, copy, nullable) NSString *enabledDefaultsKey;
@property(nonatomic) BOOL enabledDefaultValue; // YES.
@property(nonatomic, strong) NSUserDefaults *defaults; // standardUserDefaults.
@property(nonatomic) BOOL followsCurrentController; // NO.
// Start the engine as soon as a controller is used (NOLF2). YES.
@property(nonatomic) BOOL startsEngineEagerly;
@property(nonatomic) NSTimeInterval pendingReplayWindow; // .12 s.
@property(nonatomic) NSTimeInterval retryDelay;          // 1 s.
@property(nonatomic) float continuousSharpness;          // .25 (rumble, not buzz).
@property(nonatomic) float lowFrequencySharpness;        // .1.
@property(nonatomic) float highFrequencySharpness;       // .6.
@property(nonatomic) NSTimeInterval continuousDuration;  // 30 s, looped.
@property(nonatomic, copy, nullable) void (^log)(NSString *message);
@property(nonatomic, readonly, nullable) GCController *controller;
// YES when the controller exposes separate left/right handle motors.
@property(nonatomic, readonly) BOOL supportsDualMotors;

- (void)useController:(nullable GCController *)controller;
- (void)registerPulse:(CUHapticPulse)pulse forEvent:(NSInteger)event;
- (void)playEvent:(NSInteger)event;
- (void)playPulse:(CUHapticPulse)pulse;
- (void)setContinuousLevel:(float)level;
- (void)setContinuousLow:(float)low high:(float)high;
- (void)stop; // Stops engines; keeps the controller and registered pulses.
@end

NS_ASSUME_NONNULL_END
#endif

#endif
