// Game controller haptics. See include/CUControllerHaptics.h.
// Generalizes NOLF2's NOLFControllerHaptics (event pulses) and FlatOut 2's
// FO2ControllerRumble (continuous level with engine restart).
#import "CUControllerHaptics.h"

#import <CoreHaptics/CoreHaptics.h>
#import <GameController/GameController.h>
#import <QuartzCore/QuartzCore.h>

#include <math.h>

static const NSInteger CUAdHocPulse = NSNotFound;

static float CUUnit(float value) {
    return value > 0 ? fminf(value, 1.f) : 0.f;
}

static CHHapticEventParameter *CUParameter(CHHapticEventParameterID parameter, float value) {
    return [[CHHapticEventParameter alloc] initWithParameterID:parameter value:value];
}

static CHHapticPattern *CUPulsePattern(CUHapticPulse pulse) {
    CHHapticEvent *impact = [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticTransient
        parameters:@[CUParameter(CHHapticEventParameterIDHapticIntensity, pulse.intensity),
                     CUParameter(CHHapticEventParameterIDHapticSharpness, pulse.sharpness)]
        relativeTime:0];
    NSArray<CHHapticEvent *> *events = @[impact];
    if (pulse.tail > 0) {
        CHHapticEvent *tail = [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticContinuous
            parameters:@[CUParameter(CHHapticEventParameterIDHapticIntensity,
                                     pulse.intensity * pulse.tail_intensity_scale),
                         CUParameter(CHHapticEventParameterIDHapticSharpness, pulse.tail_sharpness)]
            relativeTime:0 duration:pulse.tail];
        events = @[impact, tail];
    }
    return [[CHHapticPattern alloc] initWithEvents:events parameters:@[] error:nil];
}

@interface CUControllerHaptics ()
- (void)note:(NSString *)message;
@end

// One Core Haptics engine on one controller locality.
@interface CUHapticChannel : NSObject
- (nullable instancetype)initWithHaptics:(GCDeviceHaptics *)haptics
                                locality:(GCHapticsLocality)locality
                                   owner:(CUControllerHaptics *)owner;
- (void)start;
- (void)playPulse:(CUHapticPulse)pulse event:(NSInteger)event;
- (void)setLevel:(float)level sharpness:(float)sharpness;
- (void)shutDown;
@end

@implementation CUHapticChannel {
    __weak CUControllerHaptics *_owner;
    CHHapticEngine *_engine;
    NSMutableDictionary<NSNumber *, id<CHHapticPatternPlayer>> *_players;
    id<CHHapticAdvancedPatternPlayer> _continuous;
    BOOL _starting, _running, _playing;
    CFTimeInterval _retryAt, _pendingTime;
    CUHapticPulse _pendingPulse;
    NSInteger _pendingEvent;
    float _level, _sharpness, _playerSharpness;
}

- (instancetype)initWithHaptics:(GCDeviceHaptics *)haptics locality:(GCHapticsLocality)locality
                          owner:(CUControllerHaptics *)owner {
    if (![haptics.supportedLocalities containsObject:locality]) return nil;
    CHHapticEngine *engine = [haptics createEngineWithLocality:locality];
    if (!engine || !(self = [super init])) return nil;
    _owner = owner;
    _engine = engine;
    _players = [NSMutableDictionary dictionary];
    _engine.playsHapticsOnly = YES;
    _engine.autoShutdownEnabled = YES;
    __weak CUHapticChannel *weakSelf = self;
    __weak CHHapticEngine *weakEngine = engine;
    void (^invalidate)(void) = ^{
        dispatch_async(dispatch_get_main_queue(), ^{
            CUHapticChannel *channel = weakSelf;
            CHHapticEngine *stopped = weakEngine;
            if (channel && stopped && channel->_engine == stopped) [channel clearPlayback];
        });
    };
    _engine.stoppedHandler = ^(CHHapticEngineStoppedReason reason) {
        (void)reason;
        invalidate();
    };
    _engine.resetHandler = invalidate;
    return self;
}

- (void)clearPlayback {
    _running = _starting = _playing = NO;
    _pendingTime = 0;
    [_players removeAllObjects];
    _continuous = nil;
}

- (void)shutDown {
    [_engine stopWithCompletionHandler:nil];
    _engine = nil;
    [self clearPlayback];
}

- (void)start {
    if (!_engine || _starting || CACurrentMediaTime() < _retryAt) return;
    _starting = YES;
    CHHapticEngine *engine = _engine;
    __weak CUHapticChannel *weakSelf = self;
    [engine startWithCompletionHandler:^(NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            CUHapticChannel *channel = weakSelf;
            if (!channel || channel->_engine != engine) return;
            channel->_starting = NO;
            channel->_running = error == nil;
            const CFTimeInterval now = CACurrentMediaTime();
            CUControllerHaptics *owner = channel->_owner;
            if (error) {
                channel->_retryAt = now + (owner ? owner.retryDelay : 1);
                [owner note:[NSString stringWithFormat:@"haptics engine failed to start: %@",
                                                       error.localizedDescription]];
            }
            const NSTimeInterval window = owner ? owner.pendingReplayWindow : .12;
            const BOOL fresh = channel->_pendingTime > 0 && now - channel->_pendingTime <= window;
            channel->_pendingTime = 0;
            if (error) return;
            if (fresh) [channel playPulse:channel->_pendingPulse event:channel->_pendingEvent];
            [channel apply];
        });
    }];
}

- (void)playPulse:(CUHapticPulse)pulse event:(NSInteger)event {
    if (!_engine) return;
    if (!_running) {
        // A delayed motor start should never replay a burst of old pulses.
        _pendingTime = CACurrentMediaTime();
        _pendingPulse = pulse;
        _pendingEvent = event;
        [self start];
        return;
    }
    NSNumber *key = event == CUAdHocPulse ? nil : @(event);
    id<CHHapticPatternPlayer> player = key ? _players[key] : nil;
    if (!player) {
        CHHapticPattern *pattern = CUPulsePattern(pulse);
        player = pattern ? [_engine createPlayerWithPattern:pattern error:nil] : nil;
        if (key && player) _players[key] = player;
    }
    if (player && ![player startAtTime:CHHapticTimeImmediate error:nil] && key) [_players removeObjectForKey:key];
}

- (void)setLevel:(float)level sharpness:(float)sharpness {
    _level = CUUnit(level);
    _sharpness = sharpness;
    if (!_engine) return;
    if (_running) [self apply];
    else if (_level > 0) [self start];
}

- (void)apply {
    if (_level <= 0) {
        if (_playing) [_continuous stopAtTime:CHHapticTimeImmediate error:nil];
        _playing = NO;
        return;
    }
    if (_continuous && _playerSharpness != _sharpness) {
        if (_playing) [_continuous stopAtTime:CHHapticTimeImmediate error:nil];
        _continuous = nil;
        _playing = NO;
    }
    if (!_continuous) {
        // Full strength; the intensity control scales it.
        CUControllerHaptics *owner = _owner;
        const NSTimeInterval duration = owner ? owner.continuousDuration : 30;
        CHHapticEvent *hum = [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticContinuous
            parameters:@[CUParameter(CHHapticEventParameterIDHapticIntensity, 1),
                         CUParameter(CHHapticEventParameterIDHapticSharpness, _sharpness)]
            relativeTime:0 duration:duration];
        CHHapticPattern *pattern = [[CHHapticPattern alloc] initWithEvents:@[hum] parameters:@[] error:nil];
        _continuous = pattern ? [_engine createAdvancedPlayerWithPattern:pattern error:nil] : nil;
        _continuous.loopEnabled = YES;
        _playerSharpness = _sharpness;
        if (!_continuous) return;
    }
    CHHapticDynamicParameter *strength = [[CHHapticDynamicParameter alloc]
        initWithParameterID:CHHapticDynamicParameterIDHapticIntensityControl value:_level relativeTime:0];
    if (!_playing) {
        [_continuous sendParameters:@[strength] atTime:CHHapticTimeImmediate error:nil];
        if (![_continuous startAtTime:CHHapticTimeImmediate error:nil]) {
            _continuous = nil;
            return;
        }
        _playing = YES;
    } else if (![_continuous sendParameters:@[strength] atTime:CHHapticTimeImmediate error:nil]) {
        _continuous = nil;
        _playing = NO;
    }
}

- (void)dealloc {
    [_engine stopWithCompletionHandler:nil];
}
@end

@implementation CUControllerHaptics {
    GCController *_controller;
    CUHapticChannel *_main, *_low, *_high;
    NSMutableDictionary<NSNumber *, NSValue *> *_pulses;
    id _defaultsObserver;
    BOOL _dual, _needsBuild;
}

+ (CUControllerHaptics *)shared {
    static CUControllerHaptics *shared;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ shared = [CUControllerHaptics new]; });
    return shared;
}

- (instancetype)init {
    if ((self = [super init])) {
        _enabled = YES;
        _enabledDefaultValue = YES;
        _defaults = NSUserDefaults.standardUserDefaults;
        _startsEngineEagerly = YES;
        _pendingReplayWindow = .12;
        _retryDelay = 1;
        _continuousSharpness = .25f;
        _lowFrequencySharpness = .1f;
        _highFrequencySharpness = .6f;
        _continuousDuration = 30;
        _pulses = [NSMutableDictionary dictionary];
    }
    return self;
}

- (void)dealloc {
    if (_defaultsObserver) [NSNotificationCenter.defaultCenter removeObserver:_defaultsObserver];
    [_main shutDown];
    [_low shutDown];
    [_high shutDown];
}

- (void)note:(NSString *)message {
    if (self.log) self.log(message);
}

- (GCController *)controller { return _controller; }

- (BOOL)supportsDualMotors {
    NSSet<GCHapticsLocality> *localities = _controller.haptics.supportedLocalities;
    return [localities containsObject:GCHapticsLocalityLeftHandle] &&
           [localities containsObject:GCHapticsLocalityRightHandle];
}

- (void)shutDownChannels {
    [_main shutDown];
    [_low shutDown];
    [_high shutDown];
    _main = _low = _high = nil;
    _dual = NO;
}

- (void)buildChannels {
    [self shutDownChannels];
    _needsBuild = NO;
    GCController *controller = _controller;
    if (!controller || !_enabled) return;
    _main = [[CUHapticChannel alloc] initWithHaptics:controller.haptics locality:GCHapticsLocalityDefault owner:self];
    NSString *name = controller.vendorName ?: @"controller";
    if (!_main) {
        [self note:[NSString stringWithFormat:@"%@ has no rumble", name]];
        return;
    }
    [self note:[NSString stringWithFormat:@"rumble on %@", name]];
    if (_startsEngineEagerly) [_main start];
}

- (void)useController:(GCController *)controller {
    if (_controller == controller) return;
    _controller = controller;
    [self buildChannels];
}

// Before each request: follow the current controller if asked, and rebuild
// engines released by -stop.
- (void)prepare {
    if (_followsCurrentController) {
        GCController *current = GCController.current ?: GCController.controllers.firstObject;
        if (current != _controller) [self useController:current];
    }
    if (_needsBuild) [self buildChannels];
}

- (void)setEnabled:(BOOL)enabled {
    if (_enabled == enabled) return;
    _enabled = enabled;
    [self buildChannels];
}

- (void)setEnabledDefaultsKey:(NSString *)key {
    _enabledDefaultsKey = [key copy];
    if (_defaultsObserver) [NSNotificationCenter.defaultCenter removeObserver:_defaultsObserver];
    _defaultsObserver = nil;
    if (!key) return;
    __weak CUControllerHaptics *weakSelf = self;
    _defaultsObserver = [NSNotificationCenter.defaultCenter addObserverForName:NSUserDefaultsDidChangeNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
            (void)note;
            [weakSelf readEnabledDefault];
        }];
    [self readEnabledDefault];
}

- (void)readEnabledDefault {
    NSString *key = _enabledDefaultsKey;
    if (!key) return;
    id value = [_defaults objectForKey:key];
    self.enabled = [value isKindOfClass:NSNumber.class] ? [value boolValue] : _enabledDefaultValue;
}

- (void)registerPulse:(CUHapticPulse)pulse forEvent:(NSInteger)event {
    if (event == CUAdHocPulse) return;
    _pulses[@(event)] = [NSValue valueWithBytes:&pulse objCType:@encode(CUHapticPulse)];
}

- (void)playEvent:(NSInteger)event {
    NSValue *value = _pulses[@(event)];
    if (!value || !_enabled) return;
    CUHapticPulse pulse;
    [value getValue:&pulse size:sizeof pulse];
    [self prepare];
    [_main playPulse:pulse event:event];
}

- (void)playPulse:(CUHapticPulse)pulse {
    if (!_enabled) return;
    [self prepare];
    [_main playPulse:pulse event:CUAdHocPulse];
}

- (void)setContinuousLevel:(float)level {
    if (!_enabled) return;
    [self prepare];
    if (_dual) {
        [_low setLevel:0 sharpness:_lowFrequencySharpness];
        [_high setLevel:0 sharpness:_highFrequencySharpness];
    }
    [_main setLevel:level sharpness:_continuousSharpness];
}

- (void)setContinuousLow:(float)low high:(float)high {
    if (!_enabled) return;
    [self prepare];
    if (!_controller) return;
    if (!_dual && self.supportsDualMotors) {
        GCDeviceHaptics *haptics = _controller.haptics;
        _low = [[CUHapticChannel alloc] initWithHaptics:haptics locality:GCHapticsLocalityLeftHandle owner:self];
        _high = [[CUHapticChannel alloc] initWithHaptics:haptics locality:GCHapticsLocalityRightHandle owner:self];
        _dual = _low && _high;
        if (!_dual) {
            [_low shutDown];
            [_high shutDown];
            _low = _high = nil;
        }
    }
    if (_dual) {
        [_main setLevel:0 sharpness:_continuousSharpness];
        [_low setLevel:low sharpness:_lowFrequencySharpness];
        [_high setLevel:high sharpness:_highFrequencySharpness];
    } else {
        [_main setLevel:fmaxf(CUUnit(low), CUUnit(high)) sharpness:_continuousSharpness];
    }
}

- (void)stop {
    [self shutDownChannels];
    _needsBuild = _controller != nil;
}
@end

static void CURunOnMain(dispatch_block_t block) {
    if (NSThread.isMainThread) block();
    else dispatch_async(dispatch_get_main_queue(), block);
}

void CUControllerHapticsSetEnabled(bool enabled) {
    CURunOnMain(^{ CUControllerHaptics.shared.enabled = enabled; });
}

bool CUControllerHapticsEnabled(void) {
    return CUControllerHaptics.shared.enabled;
}

void CUControllerHapticsBindDefaultsKey(const char *key, bool default_value) {
    NSString *name = key ? @((const char *_Nonnull)key) : nil;
    CURunOnMain(^{
        CUControllerHaptics *haptics = CUControllerHaptics.shared;
        haptics.enabledDefaultValue = default_value;
        haptics.enabledDefaultsKey = name;
    });
}

void CUControllerHapticsSetFollowsCurrentController(bool follows) {
    CURunOnMain(^{ CUControllerHaptics.shared.followsCurrentController = follows; });
}

void CUControllerHapticsUseCurrentController(void) {
    CURunOnMain(^{
        [CUControllerHaptics.shared useController:GCController.current ?: GCController.controllers.firstObject];
    });
}

void CUControllerHapticsUseNoController(void) {
    CURunOnMain(^{ [CUControllerHaptics.shared useController:nil]; });
}

void CUControllerHapticsRegisterPulse(int event, CUHapticPulse pulse) {
    CURunOnMain(^{ [CUControllerHaptics.shared registerPulse:pulse forEvent:event]; });
}

void CUControllerHapticsPlay(int event) {
    CURunOnMain(^{ [CUControllerHaptics.shared playEvent:event]; });
}

void CUControllerHapticsPulse(float intensity, float sharpness, double duration) {
    const CUHapticPulse pulse = CUHapticPulseMake(intensity, sharpness, duration);
    CURunOnMain(^{ [CUControllerHaptics.shared playPulse:pulse]; });
}

void CUControllerHapticsSetLevel(float level) {
    CURunOnMain(^{ [CUControllerHaptics.shared setContinuousLevel:level]; });
}

void CUControllerHapticsSetLevels(float low, float high) {
    CURunOnMain(^{ [CUControllerHaptics.shared setContinuousLow:low high:high]; });
}

void CUControllerHapticsStop(void) {
    CURunOnMain(^{ [CUControllerHaptics.shared stop]; });
}
