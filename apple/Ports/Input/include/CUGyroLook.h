// Gyro aim: device rotation rate -> relative look movement.
//
// Two layers:
// - cu_gyro_*: a pure C core (src/cu_gyro.c), host-testable. It merges
//   NOLF2's view-frame look (orientation frames, hard dead band, sensitivity),
//   Portal 2's world-vertical yaw (gravity, soft dead band, quarter-turned
//   wide display) and NOLF (2000)'s raw-gyro bias calibration with stationary
//   detection. The defaults reproduce NOLF2 exactly.
// - CUGyroLook (Objective-C, src/CUGyroLook.m) and the CUGyroLook* C API: a
//   Core Motion source. On iOS 27 it asks Core Motion for rotation relative
//   to the game view (CMMotionManager.deviceMotionBody), which also follows
//   foldable displays; earlier systems, or prefersViewRelativeMotion = NO,
//   use interface-orientation frames on portrait hardware axes.
#ifndef CU_GYRO_LOOK_H
#define CU_GYRO_LOOK_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// The frame the rotation rate is expressed in. VIEW is the right-handed view
// frame (x right, y up, z out of the screen): iOS 27 view-relative motion, or
// portrait hardware axes. The others are portrait hardware axes seen from an
// interface in that orientation.
typedef enum cu_gyro_frame {
    CU_GYRO_FRAME_UNKNOWN = 0, // No output.
    CU_GYRO_FRAME_VIEW = 1,    // Also: UIInterfaceOrientationPortrait on hardware axes.
    CU_GYRO_FRAME_UPSIDE_DOWN = 2,
    CU_GYRO_FRAME_LANDSCAPE_LEFT = 3,  // UIInterfaceOrientationLandscapeLeft (device +y = screen right).
    CU_GYRO_FRAME_LANDSCAPE_RIGHT = 4  // UIInterfaceOrientationLandscapeRight (device +y = screen left).
} cu_gyro_frame;

// UIInterfaceOrientation raw value (0 unknown, 1 portrait, 2 upside down,
// 3 landscape right, 4 landscape left) -> frame.
CU_EXPORT cu_gyro_frame cu_gyro_frame_for_interface_orientation(long orientation);

typedef enum cu_gyro_yaw_mode {
    // Yaw about the screen's up axis (NOLF2, NOLF).
    CU_GYRO_YAW_LOCAL = 0,
    // Yaw about the real vertical from gravity, blended back to the screen's
    // up axis as the device lies on its side (Portal 2). Needs gravity.
    CU_GYRO_YAW_WORLD = 1
} cu_gyro_yaw_mode;

typedef struct cu_gyro_config {
    double counts_per_radian; // Output units per radian at sensitivity 1. NOLF2: 180.
    double max_sensitivity;   // Sensitivity is clamped to this. NOLF2: 4.
    double deadband;          // rad/s subtracted from each rate's magnitude. NOLF2: .012.
    double soft_threshold;    // rad/s; below it a rate is scaled by |rate|/threshold. 0 = off.
    double max_gap;           // Longest accepted interval between samples, s. .1.
    double max_sample_age;    // Reject samples older than this vs `now`, s. 0 = off (NOLF: .1).
    double max_rate;          // Reject samples whose |rate| exceeds this, rad/s. 0 = off (NOLF: 100).
    int yaw_mode;             // cu_gyro_yaw_mode. LOCAL.
    double min_gravity;       // WORLD: gravity length (g) needed before output. .3.
    double world_blend_none;  // WORLD: screen-axis share of the vertical at or below which yaw is local. .5.
    double world_blend_full;  // WORLD: share at or above which yaw is world. .8.
    bool quarter_turn;        // Rotate device axes a quarter turn first (x' = -y, y' = x): wide display.
    bool invert_x, invert_y;  // Flip the output axes.
    bool calibrate_bias;      // Estimate and subtract a gyro bias (raw CMGyroData). false.
    double stationary_limit;  // Calibration: |rate| at or below which the device may be still. .1.
    double stationary_stability; // Calibration: drift from the first still sample allowed. .035.
    double calibration_time;  // Calibration: still time needed, s. .25.
    unsigned calibration_samples; // Calibration: still samples needed. 8.
} cu_gyro_config;

// NOLF2: local yaw, .012 rad/s hard dead band, 180 counts/rad, sensitivity <= 4.
CU_EXPORT void cu_gyro_config_default(cu_gyro_config *config);
// Portal 2 behaviour: world yaw, .05 rad/s soft dead band, no hard dead band,
// 1.5 * 57.29578 / .066 counts/rad (multiply by the game's speed setting).
CU_EXPORT void cu_gyro_config_world(cu_gyro_config *config);
// NOLF behaviour for raw CMGyroData: bias calibration, no dead band, samples
// older than .1 s or faster than 100 rad/s rejected. Use the rates in
// cu_gyro_look (the app applies its own sensitivity) or set counts_per_radian.
CU_EXPORT void cu_gyro_config_calibrated(cu_gyro_config *config);

typedef struct cu_gyro_look {
    double dx, dy;     // Look movement in output units, screen axes (+x right, +y down).
    float yaw_rate;    // rad/s after filters; > 0 looks right.
    float pitch_rate;  // rad/s after filters; > 0 looks down.
    float seconds;     // Interval the rates cover.
} cu_gyro_look;

// Stateless: one rotation sample over `elapsed` seconds. rate (3 values) is rad/s in the
// sample's device (or view) frame; gravity (in g, toward the ground, same
// frame) may be NULL unless yaw_mode is WORLD. Returns false and zeroes `out`
// when the sample is rejected (unknown frame, elapsed <= 0 or > max_gap,
// sensitivity <= 0, non-finite input, missing gravity in WORLD mode).
// A true result may still carry zero motion (inside the dead band).
CU_EXPORT bool cu_gyro_look_rates(const cu_gyro_config *config, const double *rate, const double *CU_INPUT_NULLABLE gravity,
                                  cu_gyro_frame frame, double elapsed, double sensitivity,
                                  cu_gyro_look *CU_INPUT_NULLABLE out);

typedef struct cu_gyro_sample {
    double rate[3];    // rad/s.
    double gravity[3]; // g, toward the ground. Used only when has_gravity.
    bool has_gravity;
    double timestamp;  // Seconds, monotonic (CMLogItem.timestamp).
} cu_gyro_sample;

typedef struct cu_gyro_state {
    double previous_time;
    bool has_previous;
    bool has_bias;
    double bias[3];
    double stationary_since;
    unsigned stationary_count;
    double reference[3];
    double total[3];
} cu_gyro_state;

// Starts a new measurement. With now > 0, samples recorded at or before
// `now` are rejected (handoff); with now <= 0 the next sample only seeds the
// clock (NOLF2). Calibration is discarded.
CU_EXPORT void cu_gyro_reset(cu_gyro_state *state, double now);
// Drops only the clock (the next sample seeds it); keeps any calibration.
CU_EXPORT void cu_gyro_reset_timing(cu_gyro_state *state);
// Stateful: integrate one sample. `now` is the current time on the sample
// clock (CACurrentMediaTime) and is used only when max_sample_age > 0.
// Returns false while seeding, calibrating, or when rejected.
CU_EXPORT bool cu_gyro_step(cu_gyro_state *state, const cu_gyro_config *config, const cu_gyro_sample *sample,
                            cu_gyro_frame frame, double sensitivity, double now,
                            cu_gyro_look *CU_INPUT_NULLABLE out);
CU_EXPORT bool cu_gyro_is_calibrated(const cu_gyro_state *CU_INPUT_NULLABLE state);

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
