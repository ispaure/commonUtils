// Core Motion gyro look source. See include/CUGyroLook.h.
// Generalizes NOLF2's NOLFControls -sampleGyro/-stopGyro, NOLF's
// NOLFGyroInput and Portal 2's gyro_ios.m queue integration.
#import "CUGyroLook.h"

#import <CoreMotion/CoreMotion.h>
#import <QuartzCore/QuartzCore.h>
#import <UIKit/UIKit.h>

#include <os/lock.h>
#include <stdatomic.h>

@implementation CUGyroLook {
    CMMotionManager *_manager;
    BOOL _managerChecked;
    os_unfair_lock _lock;
    cu_gyro_config _config;   // Under _lock.
    double _sensitivity;      // Under _lock.
    cu_gyro_state _state;     // Under _lock.
    cu_gyro_look _pending;    // Queue delivery accumulator, under _lock.
    BOOL _hasPending;         // Under _lock.
    _Atomic int _currentFrame;
    _Atomic unsigned _generation;
    NSOperationQueue *_queue;
    BOOL _active;
    __weak UIScreen *_screen;
    UIInterfaceOrientation _orientation;
    CGSize _screenSize;
}

+ (CUGyroLook *)shared {
    static CUGyroLook *shared;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ shared = [CUGyroLook new]; });
    return shared;
}

- (instancetype)init {
    if ((self = [super init])) {
        _lock = OS_UNFAIR_LOCK_INIT;
        cu_gyro_config_default(&_config);
        _sensitivity = 1;
        _updateInterval = 1. / 60;
        _prefersViewRelativeMotion = YES;
        _frame = CU_GYRO_FRAME_UNKNOWN;
        cu_gyro_reset(&_state, 0);
    }
    return self;
}

- (void)dealloc {
    if (_manager.deviceMotionActive) [_manager stopDeviceMotionUpdates];
    if (_manager.gyroActive) [_manager stopGyroUpdates];
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *)) _manager.deviceMotionBody = nil;
#endif
}

- (CMMotionManager *)manager {
    if (!_managerChecked) {
        _managerChecked = YES;
        BOOL allowed = YES;
        if (_requiresMotionUsageDescription) {
            id usage = [NSBundle.mainBundle objectForInfoDictionaryKey:@"NSMotionUsageDescription"];
            allowed = [usage isKindOfClass:NSString.class] && [usage length];
        }
        if (allowed) _manager = [CMMotionManager new];
    }
    return _manager;
}

- (void)setRequiresMotionUsageDescription:(BOOL)requires {
    if (_requiresMotionUsageDescription == requires) return;
    [self stop];
    _requiresMotionUsageDescription = requires;
    _manager = nil;
    _managerChecked = NO;
}

- (cu_gyro_config)configuration {
    os_unfair_lock_lock(&_lock);
    const cu_gyro_config config = _config;
    os_unfair_lock_unlock(&_lock);
    return config;
}

- (void)setConfiguration:(cu_gyro_config)configuration {
    os_unfair_lock_lock(&_lock);
    _config = configuration;
    cu_gyro_reset(&_state, 0);
    os_unfair_lock_unlock(&_lock);
}

- (double)sensitivity {
    os_unfair_lock_lock(&_lock);
    const double sensitivity = _sensitivity;
    os_unfair_lock_unlock(&_lock);
    return sensitivity;
}

- (void)setSensitivity:(double)sensitivity {
    os_unfair_lock_lock(&_lock);
    _sensitivity = sensitivity;
    os_unfair_lock_unlock(&_lock);
}

- (BOOL)isAvailable {
    CMMotionManager *manager = [self manager];
    return _source == CUGyroSourceRawGyro ? manager.gyroAvailable : manager.deviceMotionAvailable;
}

- (BOOL)isActive { return _active; }

- (void)setSource:(CUGyroSource)source {
    if (_source == source) return;
    [self stop];
    _source = source;
}

- (void)setQueueDelivery:(BOOL)queueDelivery {
    if (_queueDelivery == queueDelivery) return;
    [self stop];
    _queueDelivery = queueDelivery;
}

- (void)setPrefersViewRelativeMotion:(BOOL)prefers {
    if (_prefersViewRelativeMotion == prefers) return;
    _prefersViewRelativeMotion = prefers;
    [self resetForChange];
}

- (void)setFrame:(cu_gyro_frame)frame {
    _frame = frame;
    // Queue delivery reads the frame on the sensor queue; publish it now when
    // no view decides it.
    if (!_view) atomic_store(&_currentFrame, (int)frame);
}

- (void)setView:(UIView *)view {
    if (_view == view) return;
    _view = view;
    [self resetForChange];
}

- (void)resetForChange {
    os_unfair_lock_lock(&_lock);
    // Raw gyro calibration restarts on a handoff (NOLF); fused motion only
    // drops the clock (NOLF2).
    if (_config.calibrate_bias) cu_gyro_reset(&_state, CACurrentMediaTime());
    else cu_gyro_reset_timing(&_state);
    os_unfair_lock_unlock(&_lock);
}

- (void)setBody:(UIView *)body {
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *)) {
        CMMotionManager *manager = _manager;
        if (manager && manager.deviceMotionBody != (id<CMBodyIdentifiable>)body) manager.deviceMotionBody = body;
    }
#else
    (void)body;
#endif
}

// Main thread. Chooses the motion frame for this frame and detects screen,
// orientation and display-size changes.
- (BOOL)resolveFrame:(cu_gyro_frame *)frame {
    UIView *view = _view;
    if (!view) {
        [self setBody:nil];
        *frame = _frame;
        return _frame != CU_GYRO_FRAME_UNKNOWN;
    }
    UIWindowScene *scene = view.window.windowScene;
    const UIInterfaceOrientation orientation = scene.effectiveGeometry.interfaceOrientation;
    if (!scene || orientation == UIInterfaceOrientationUnknown) {
        *frame = CU_GYRO_FRAME_UNKNOWN;
        return NO;
    }
    BOOL viewRelative = NO;
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *)) {
        // UIKit identifies which physical display contains this view. Core
        // Motion rotates the measurement into its axes, including during folds.
        viewRelative = _prefersViewRelativeMotion && _source == CUGyroSourceDeviceMotion;
    }
#endif
    [self setBody:viewRelative ? view : nil];
    *frame = viewRelative ? CU_GYRO_FRAME_VIEW : cu_gyro_frame_for_interface_orientation((long)orientation);
    UIScreen *screen = scene.screen;
    const CGSize size = screen.nativeBounds.size;
    if (screen != _screen || orientation != _orientation || !CGSizeEqualToSize(size, _screenSize)) {
        _screen = screen;
        _orientation = orientation;
        _screenSize = size;
        [self resetForChange];
    }
    return YES;
}

- (void)start {
    if (_active) return;
    CMMotionManager *manager = [self manager];
    if (!manager) return;
    _active = YES;
    const unsigned generation = atomic_fetch_add(&_generation, 1) + 1;
    os_unfair_lock_lock(&_lock);
    cu_gyro_reset(&_state, _config.calibrate_bias ? CACurrentMediaTime() : 0);
    _hasPending = NO;
    memset(&_pending, 0, sizeof _pending);
    os_unfair_lock_unlock(&_lock);
    const BOOL raw = _source == CUGyroSourceRawGyro;
    if (raw) manager.gyroUpdateInterval = _updateInterval;
    else manager.deviceMotionUpdateInterval = _updateInterval;
    if (!_queueDelivery) {
        if (raw) [manager startGyroUpdates];
        else [manager startDeviceMotionUpdates];
        return;
    }
    if (!_queue) {
        _queue = [NSOperationQueue new];
        _queue.name = @"commonUtils.gyro";
        _queue.maxConcurrentOperationCount = 1;
        _queue.qualityOfService = NSQualityOfServiceUserInteractive;
    }
    __weak CUGyroLook *weakSelf = self;
    if (raw) {
        [manager startGyroUpdatesToQueue:_queue withHandler:^(CMGyroData *data, NSError *error) {
            (void)error;
            CUGyroLook *look = weakSelf;
            if (!data || !look) return;
            const CMRotationRate rate = data.rotationRate;
            const cu_gyro_sample sample = {{rate.x, rate.y, rate.z}, {0, 0, 0}, false, data.timestamp};
            [look integrate:&sample generation:generation];
        }];
    } else {
        [manager startDeviceMotionUpdatesToQueue:_queue withHandler:^(CMDeviceMotion *motion, NSError *error) {
            (void)error;
            CUGyroLook *look = weakSelf;
            if (!motion || !look) return;
            const CMRotationRate rate = motion.rotationRate;
            const CMAcceleration gravity = motion.gravity;
            const cu_gyro_sample sample = {{rate.x, rate.y, rate.z}, {gravity.x, gravity.y, gravity.z}, true,
                                           motion.timestamp};
            [look integrate:&sample generation:generation];
        }];
    }
}

// Sensor queue: integrate one sample into the pending movement.
- (void)integrate:(const cu_gyro_sample *)sample generation:(unsigned)generation {
    if (atomic_load(&_generation) != generation) return;
    const cu_gyro_frame frame = (cu_gyro_frame)atomic_load(&_currentFrame);
    const double now = CACurrentMediaTime();
    os_unfair_lock_lock(&_lock);
    cu_gyro_look look;
    if (atomic_load(&_generation) == generation &&
        cu_gyro_step(&_state, &_config, sample, frame, _sensitivity, now, &look)) {
        _pending.dx += look.dx;
        _pending.dy += look.dy;
        _pending.yaw_rate = look.yaw_rate;
        _pending.pitch_rate = look.pitch_rate;
        _pending.seconds += look.seconds;
        _hasPending = YES;
    }
    os_unfair_lock_unlock(&_lock);
}

- (void)setActive:(BOOL)active {
    if (!active) {
        [self stop];
        return;
    }
    if (!self.isAvailable) return;
    cu_gyro_frame frame;
    [self resolveFrame:&frame];
    atomic_store(&_currentFrame, (int)frame);
    [self start];
}

- (void)stop {
    atomic_fetch_add(&_generation, 1);
    CMMotionManager *manager = _manager;
    if (manager.deviceMotionActive) [manager stopDeviceMotionUpdates];
    if (manager.gyroActive) [manager stopGyroUpdates];
    [self setBody:nil];
    _active = NO;
    _screen = nil;
    _orientation = UIInterfaceOrientationUnknown;
    _screenSize = CGSizeZero;
    os_unfair_lock_lock(&_lock);
    cu_gyro_reset(&_state, 0);
    _hasPending = NO;
    memset(&_pending, 0, sizeof _pending);
    os_unfair_lock_unlock(&_lock);
}

- (void)recenter {
    os_unfair_lock_lock(&_lock);
    cu_gyro_reset(&_state, _config.calibrate_bias ? CACurrentMediaTime() : 0);
    _hasPending = NO;
    memset(&_pending, 0, sizeof _pending);
    os_unfair_lock_unlock(&_lock);
}

- (BOOL)takeLook:(cu_gyro_look *)look {
    if (look) memset(look, 0, sizeof *look);
    if (!_queueDelivery && !NSThread.isMainThread) return NO;
    cu_gyro_frame frame = (cu_gyro_frame)atomic_load(&_currentFrame);
    if (NSThread.isMainThread && _active) {
        if (![self resolveFrame:&frame]) frame = CU_GYRO_FRAME_UNKNOWN;
        atomic_store(&_currentFrame, (int)frame);
    }
    return [self takeLook:look frame:frame];
}

// `frame` is already resolved for this frame.
- (BOOL)takeLook:(cu_gyro_look *)look frame:(cu_gyro_frame)frame {
    if (look) memset(look, 0, sizeof *look);
    if (!_active && !_queueDelivery) return NO;
    cu_gyro_look result;
    BOOL produced = NO;
    if (_queueDelivery) {
        os_unfair_lock_lock(&_lock);
        result = _pending;
        produced = _hasPending;
        _hasPending = NO;
        memset(&_pending, 0, sizeof _pending);
        os_unfair_lock_unlock(&_lock);
    } else {
        cu_gyro_sample sample;
        if (_source == CUGyroSourceRawGyro) {
            CMGyroData *data = _manager.gyroData;
            if (!data) return NO;
            const CMRotationRate rate = data.rotationRate;
            sample = (cu_gyro_sample){{rate.x, rate.y, rate.z}, {0, 0, 0}, false, data.timestamp};
        } else {
            CMDeviceMotion *motion = _manager.deviceMotion;
            if (!motion) return NO;
            const CMRotationRate rate = motion.rotationRate;
            const CMAcceleration gravity = motion.gravity;
            sample = (cu_gyro_sample){{rate.x, rate.y, rate.z}, {gravity.x, gravity.y, gravity.z}, true,
                                      motion.timestamp};
        }
        const double now = CACurrentMediaTime();
        os_unfair_lock_lock(&_lock);
        produced = cu_gyro_step(&_state, &_config, &sample, frame, _sensitivity, now, &result);
        os_unfair_lock_unlock(&_lock);
    }
    if (!produced) return NO;
    if (look) *look = result;
    return result.dx != 0 || result.dy != 0;
}

- (BOOL)takeLookX:(float *)dx y:(float *)dy {
    cu_gyro_look look;
    const BOOL moved = [self takeLook:&look];
    if (dx) *dx = (float)look.dx;
    if (dy) *dy = (float)look.dy;
    return moved;
}

- (BOOL)stepEnabled:(BOOL)enabled dx:(float *)dx dy:(float *)dy {
    if (dx) *dx = 0;
    if (dy) *dy = 0;
    cu_gyro_frame frame = CU_GYRO_FRAME_UNKNOWN;
    if (!enabled || !self.isAvailable || ![self resolveFrame:&frame]) {
        [self stop];
        return NO;
    }
    atomic_store(&_currentFrame, (int)frame);
    [self start];
    cu_gyro_look look;
    const BOOL moved = [self takeLook:&look frame:frame];
    if (dx) *dx = (float)look.dx;
    if (dy) *dy = (float)look.dy;
    return moved;
}
@end

static void CUGyroOnMain(dispatch_block_t block) {
    if (NSThread.isMainThread) block();
    else dispatch_async(dispatch_get_main_queue(), block);
}

bool CUGyroLookAvailable(void) { return CUGyroLook.shared.available; }

void CUGyroLookSetConfig(const cu_gyro_config *config) {
    if (config) CUGyroLook.shared.configuration = *config;
}

void CUGyroLookSetSensitivity(double sensitivity) { CUGyroLook.shared.sensitivity = sensitivity; }

void CUGyroLookSetFrame(cu_gyro_frame frame) {
    CUGyroOnMain(^{ CUGyroLook.shared.frame = frame; });
}

void CUGyroLookSetView(void *view) {
    UIView *target = (__bridge UIView *)view;
    CUGyroOnMain(^{ CUGyroLook.shared.view = target; });
}

void CUGyroLookSetViewRelative(bool enabled) {
    CUGyroOnMain(^{ CUGyroLook.shared.prefersViewRelativeMotion = enabled; });
}

void CUGyroLookSetQueueDelivery(bool queue, double updates_per_second) {
    CUGyroOnMain(^{
        CUGyroLook *look = CUGyroLook.shared;
        look.queueDelivery = queue;
        if (updates_per_second > 0) look.updateInterval = 1. / updates_per_second;
    });
}

void CUGyroLookSetActive(bool active) {
    CUGyroOnMain(^{ CUGyroLook.shared.active = active; });
}

bool CUGyroTakeLook(float *dx, float *dy) { return [CUGyroLook.shared takeLookX:dx y:dy]; }

void CUGyroLookRecenter(void) { [CUGyroLook.shared recenter]; }
