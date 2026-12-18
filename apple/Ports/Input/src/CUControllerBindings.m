// Per-controller binding store. See include/CUControllerBindings.h.
#import "CUControllerBindings.h"

#import <GameController/GameController.h>

static CUControllerBindingStore *sharedStore;

// Same rule as CUInputDevices and CUMenuNavigation (kept local so this file
// builds without UIKit).
static GCExtendedGamepad *currentGamepad(void) {
    GCExtendedGamepad *pad = GCController.current.extendedGamepad;
    if (!pad)
        for (GCController *controller in GCController.controllers)
            if ((pad = controller.extendedGamepad)) break;
    return pad;
}

@implementation CUControllerBindingStore

+ (CUControllerBindingStore *)shared { return sharedStore; }
+ (void)setShared:(CUControllerBindingStore *)shared { sharedStore = shared; }

- (instancetype)initWithDefaultsKey:(NSString *)defaultsKey
                    standardMapping:(NSArray<NSNumber *> *)standardMapping
                        actionCount:(NSUInteger)actionCount {
    if ((self = [super init])) {
        _defaultsKey = [defaultsKey copy];
        _standardMapping = [standardMapping copy];
        _actionCount = actionCount;
        _mappingKey = @"Buttons";
        _defaults = NSUserDefaults.standardUserDefaults;
    }
    return self;
}

- (NSUInteger)slotCount { return self.standardMapping.count; }

+ (NSString *)deviceKeyForController:(GCController *)controller {
    return controller ? [NSString stringWithFormat:@"%@/%@", controller.productCategory, controller.vendorName ?: @""]
                      : nil;
}

+ (NSString *)deviceKeyForGamepad:(GCExtendedGamepad *)gamepad {
    return gamepad ? [self deviceKeyForController:gamepad.controller] : nil;
}

+ (NSArray<NSString *> *)defaultSlotLabels {
    return @[@"A", @"B", @"X", @"Y", @"Right trigger", @"Left trigger", @"Left bumper", @"Right bumper"];
}

+ (NSArray<NSString *> *)slotLabelsForGamepad:(GCExtendedGamepad *)gamepad fallback:(NSArray<NSString *> *)fallback {
    if (!gamepad || fallback.count < 8) return fallback;
    NSArray<GCControllerButtonInput *> *buttons = @[gamepad.buttonA, gamepad.buttonB, gamepad.buttonX, gamepad.buttonY,
        gamepad.rightTrigger, gamepad.leftTrigger, gamepad.leftShoulder, gamepad.rightShoulder];
    NSMutableArray<NSString *> *labels = [NSMutableArray arrayWithCapacity:buttons.count];
    for (NSUInteger index = 0; index < buttons.count; ++index)
        [labels addObject:buttons[index].localizedName ?: fallback[index]];
    return labels;
}

- (NSDictionary *)profilesFromValue:(id)value {
    return [value isKindOfClass:NSDictionary.class] ? (NSDictionary *)value : @{};
}

- (NSDictionary *)optionsForDevice:(NSString *)deviceKey inProfiles:(NSDictionary *)profiles {
    id options = deviceKey ? profiles[deviceKey] : nil;
    return [options isKindOfClass:NSDictionary.class] ? options : @{};
}

- (BOOL)isValidMapping:(id)mapping {
    const NSUInteger slots = self.slotCount;
    if (![mapping isKindOfClass:NSArray.class] || [mapping count] != slots ||
        [NSSet setWithArray:mapping].count != slots)
        return NO;
    // Same membership test as NOLF2 (-containsObject:, i.e. -isEqual:).
    NSMutableArray<NSNumber *> *choices = [NSMutableArray arrayWithCapacity:self.actionCount];
    for (NSUInteger action = 0; action < self.actionCount; ++action) [choices addObject:@(action)];
    for (id entry in mapping)
        if (![choices containsObject:entry]) return NO;
    return YES;
}

- (NSArray<NSNumber *> *)mappingFromOptions:(NSDictionary *)options {
    id mapping = [options isKindOfClass:NSDictionary.class] ? options[self.mappingKey] : nil;
    NSArray<NSNumber *> *valid = [self isValidMapping:mapping] ? (NSArray<NSNumber *> *)mapping : nil;
    return valid ?: self.standardMapping;
}

- (NSDictionary *)profiles:(NSDictionary *)profiles bySettingValue:(id)value forOption:(NSString *)key
                    device:(NSString *)deviceKey {
    NSMutableDictionary *changed = [[self profilesFromValue:profiles] mutableCopy];
    NSMutableDictionary *options = [[self optionsForDevice:deviceKey inProfiles:changed] mutableCopy];
    options[key] = value;
    changed[deviceKey] = options;
    return changed;
}

- (NSDictionary *)profiles:(NSDictionary *)profiles byRemovingDevice:(NSString *)deviceKey {
    NSMutableDictionary *changed = [[self profilesFromValue:profiles] mutableCopy];
    [changed removeObjectForKey:deviceKey];
    return changed;
}

- (NSArray<NSNumber *> *)mapping:(NSArray<NSNumber *> *)mapping byCyclingAction:(NSUInteger)action
                   unassignedSlot:(NSUInteger)unassignedSlot newSlot:(NSUInteger *)slot {
    if (!mapping.count) {
        if (slot) *slot = NSNotFound;
        return mapping;
    }
    const NSUInteger current = [mapping indexOfObject:@(action)];
    const NSUInteger next = current != NSNotFound ? (current + 1) % mapping.count
                                                  : MIN(unassignedSlot, mapping.count - 1);
    NSMutableArray<NSNumber *> *changed = [mapping mutableCopy];
    if (current != NSNotFound) [changed exchangeObjectAtIndex:current withObjectAtIndex:next];
    else changed[next] = @(action);
    if (slot) *slot = next;
    return changed;
}

+ (double)doubleOption:(NSString *)key options:(NSDictionary *)options fallback:(double)fallback
               minimum:(double)minimum maximum:(double)maximum {
    id value = [options isKindOfClass:NSDictionary.class] ? options[key] : nil;
    // NOLF2 reads [device[key] ?: global floatValue]; any non-number override
    // falls back to the global value here instead of raising.
    double number = [value isKindOfClass:NSNumber.class] ? [value doubleValue] : fallback;
    if (!isfinite(number)) number = fallback;
    return MIN(maximum, MAX(minimum, number));
}

- (NSDictionary *)storedProfiles {
    return [self profilesFromValue:[self.defaults objectForKey:self.defaultsKey]];
}

- (void)storeProfiles:(NSDictionary *)profiles {
    [self.defaults setObject:profiles ?: @{} forKey:self.defaultsKey];
}

- (NSDictionary *)optionsForGamepad:(GCExtendedGamepad *)gamepad {
    return [self optionsForDevice:[CUControllerBindingStore deviceKeyForGamepad:gamepad]
                       inProfiles:[self storedProfiles]];
}

- (NSArray<NSNumber *> *)mappingForGamepad:(GCExtendedGamepad *)gamepad {
    return [self mappingFromOptions:[self optionsForGamepad:gamepad]];
}

- (double)doubleOption:(NSString *)key forGamepad:(GCExtendedGamepad *)gamepad fallback:(double)fallback
               minimum:(double)minimum maximum:(double)maximum {
    return [CUControllerBindingStore doubleOption:key options:[self optionsForGamepad:gamepad] fallback:fallback
                                          minimum:minimum maximum:maximum];
}

- (BOOL)setValue:(id)value forOption:(NSString *)key gamepad:(GCExtendedGamepad *)gamepad {
    NSString *device = [CUControllerBindingStore deviceKeyForGamepad:gamepad];
    if (!device) return NO;
    [self storeProfiles:[self profiles:[self storedProfiles] bySettingValue:value forOption:key device:device]];
    return YES;
}

- (BOOL)resetGamepad:(GCExtendedGamepad *)gamepad {
    NSString *device = [CUControllerBindingStore deviceKeyForGamepad:gamepad];
    NSDictionary *profiles = [self storedProfiles];
    if (!device || !profiles[device]) return NO;
    [self storeProfiles:[self profiles:profiles byRemovingDevice:device]];
    return YES;
}

@end

unsigned CUControllerBindingsCurrentMapping(unsigned *actions, unsigned capacity) {
    CUControllerBindingStore *store = sharedStore;
    if (!store) return 0;
    NSArray<NSNumber *> *mapping = [store mappingForGamepad:currentGamepad()];
    for (unsigned i = 0; actions && i < capacity && i < mapping.count; ++i) actions[i] = mapping[i].unsignedIntValue;
    return (unsigned)mapping.count;
}

double CUControllerBindingsCurrentOption(const char *option, double fallback, double minimum, double maximum) {
    CUControllerBindingStore *store = sharedStore;
    NSString *key = option ? @((const char *_Nonnull)option) : nil;
    if (!store || !key) return MIN(maximum, MAX(minimum, fallback));
    return [store doubleOption:key forGamepad:currentGamepad() fallback:fallback minimum:minimum
                       maximum:maximum];
}
