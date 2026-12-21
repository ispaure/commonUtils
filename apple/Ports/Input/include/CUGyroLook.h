// Gyro aim: device rotation rate -> relative look movement.
//
// Two layers:
// - cu_gyro_*: the pure C core, ports/Input/include/CUGyro.h.
// - CUGyroLook (Objective-C, src/CUGyroLook.m) and the CUGyroLook* C API: a
//   Core Motion source. On iOS 27 it asks Core Motion for rotation relative
//   to the game view (CMMotionManager.deviceMotionBody), which also follows
//   foldable displays; earlier systems, or prefersViewRelativeMotion = NO,
//   use interface-orientation frames on portrait hardware axes.
#ifndef CU_GYRO_LOOK_H
#define CU_GYRO_LOOK_H

#include "CUInputBase.h"
#include "CUGyro.h"   // the cu_gyro_* core (ports/Input)

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// ---- Core Motion source, C API (shared CUGyroLook instance) ----
// Call on the main thread unless noted. The shared instance is created on
// first use with cu_gyro_config_default.
CU_EXPORT bool CUGyroLookAvailable(void);
CU_EXPORT void CUGyroLookSetConfig(const cu_gyro_config *CU_INPUT_NULLABLE config);
CU_EXPORT void CUGyroLookSetSensitivity(double sensitivity);
// Frame used when no view is attached (engines that track orientation).
CU_EXPORT void CUGyroLookSetFrame(cu_gyro_frame frame);
// Attach the aim view (a UIView *, bridged; NULL detaches). It supplies the
// iOS 27 motion body and, on the fallback path, its scene's orientation.
CU_EXPORT void CUGyroLookSetView(void *CU_INPUT_NULLABLE view);
// Modern-path switch: true (default) uses view-relative motion on iOS 27.
CU_EXPORT void CUGyroLookSetViewRelative(bool enabled);
// Integrate every sample on a private queue (true) or poll the latest sample
// in CUGyroTakeLook (false, default, NOLF2). Takes effect on next start.
CU_EXPORT void CUGyroLookSetQueueDelivery(bool queue, double updates_per_second);
// Starts or stops Core Motion updates.
CU_EXPORT void CUGyroLookSetActive(bool active);
// Look movement since the previous call, screen axes. Returns true when
// non-zero. With queue delivery this may be called from any thread.
CU_EXPORT bool CUGyroTakeLook(float *CU_INPUT_NULLABLE dx, float *CU_INPUT_NULLABLE dy);
CU_EXPORT void CUGyroLookRecenter(void);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class UIView;

NS_ASSUME_NONNULL_BEGIN

typedef NS_ENUM(NSInteger, CUGyroSource) {
    CUGyroSourceDeviceMotion = 0, // Sensor-fused, bias-corrected, with gravity (NOLF2, Portal 2).
    CUGyroSourceRawGyro = 1       // CMGyroData; pair with calibrate_bias (NOLF).
};

// One Core Motion source. Use from the main thread.
@interface CUGyroLook : NSObject
@property(class, nonatomic, readonly) CUGyroLook *shared;
@property(nonatomic) cu_gyro_config configuration;
@property(nonatomic) double sensitivity;          // 1.
@property(nonatomic) NSTimeInterval updateInterval; // 1/60.
@property(nonatomic) CUGyroSource source;         // DeviceMotion.
// NO (default): -takeLookX:y: reads the latest sample (NOLF2). YES: every
// sample is integrated on a private queue and drained by -takeLookX:y:.
@property(nonatomic) BOOL queueDelivery;
// Modern path switch. YES (default): on iOS 27, rotation relative to `view`.
@property(nonatomic) BOOL prefersViewRelativeMotion;
// NO (default). YES keeps the source unavailable unless Info.plist has
// NSMotionUsageDescription (NOLF's defensive rule).
@property(nonatomic) BOOL requiresMotionUsageDescription;
@property(nonatomic, weak, nullable) UIView *view;
// Used when `view` is nil or has no scene. UNKNOWN produces no output.
@property(nonatomic) cu_gyro_frame frame;
@property(nonatomic, readonly, getter=isAvailable) BOOL available;
// Starts or stops Core Motion updates (main thread).
@property(nonatomic, getter=isActive) BOOL active;

// Per-frame convenience (NOLF2's sampleGyro): starts or stops updates for
// `enabled`, then takes the movement. Returns YES with non-zero movement.
- (BOOL)stepEnabled:(BOOL)enabled dx:(float *_Nullable)dx dy:(float *_Nullable)dy;
- (BOOL)takeLookX:(float *_Nullable)dx y:(float *_Nullable)dy;
// Like -takeLookX:y: but returns the full measurement (rates and seconds).
- (BOOL)takeLook:(cu_gyro_look *)look;
// Discards timing and calibration (viewport or media handoff).
- (void)recenter;
- (void)stop;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
