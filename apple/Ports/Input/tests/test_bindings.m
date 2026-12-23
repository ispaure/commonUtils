// Host tests for CUControllerBindingStore (src/CUControllerBindings.m) on
// macOS: the stored format, mapping validation, transforms and the
// NSUserDefaults round trip in an isolated suite.
#import "CUControllerBindings.h"
#import <GameController/GameController.h>
#include "cu_test.h"

// Reference helpers an app used before the module, kept as references.
static NSArray<NSNumber *> *ReferenceMapping(NSDictionary *options) {
    NSArray *standard = @[@0,@1,@2,@8,@4,@5,@6,@7];
    id mapping = options[@"Buttons"];
    if ([mapping isKindOfClass:NSArray.class] && [mapping count] == standard.count &&
        [NSSet setWithArray:mapping].count == standard.count) {
        NSArray *choices = @[@0,@1,@2,@3,@4,@5,@6,@7,@8];
        for (id entry in mapping) if (![choices containsObject:entry]) return standard;
        return mapping;
    }
    return standard;
}

static CUControllerBindingStore *SampleStore(NSUserDefaults *defaults) {
    CUControllerBindingStore *store = [[CUControllerBindingStore alloc] initWithDefaultsKey:@"GameControllerBindings"
        standardMapping:@[@0,@1,@2,@8,@4,@5,@6,@7] actionCount:9];
    store.defaults = defaults;
    return store;
}

static void TestMappingValidation(void) {
    CUControllerBindingStore *store = SampleStore(NSUserDefaults.standardUserDefaults);
    NSArray *cases = @[
        @{}, @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6,@7]}, @{@"Buttons": @[@8,@1,@2,@3,@4,@5,@6,@7]},
        @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6]}, @{@"Buttons": @[@0,@0,@2,@3,@4,@5,@6,@7]},
        @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6,@9]}, @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6,@"7"]},
        @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6,@7.0]}, @{@"Buttons": @[@0,@1,@2,@3,@4,@5,@6,@7.5]},
        @{@"Buttons": @"nope"}, @{@"Buttons": @[@(-1),@1,@2,@3,@4,@5,@6,@7]},
    ];
    for (NSDictionary *options in cases)
        CU_CHECK([[store mappingFromOptions:options] isEqualToArray:ReferenceMapping(options)]);
    CU_CHECK([[store mappingFromOptions:nil] isEqualToArray:store.standardMapping]);
    CU_CHECK(store.slotCount == 8 && [store.mappingKey isEqualToString:@"Buttons"]);
}

static void TestTransforms(void) {
    CUControllerBindingStore *store = SampleStore(NSUserDefaults.standardUserDefaults);
    NSString *device = @"Xbox Wireless Controller/Microsoft";
    NSDictionary *profiles = [store profiles:@{} bySettingValue:@1.5 forOption:@"GameStickSensitivity" device:device];
    profiles = [store profiles:profiles bySettingValue:@[@1,@0,@2,@8,@4,@5,@6,@7] forOption:@"Buttons" device:device];
    // The shape a launcher writes per device.
    NSDictionary *expected = @{device: @{@"GameStickSensitivity": @1.5, @"Buttons": @[@1,@0,@2,@8,@4,@5,@6,@7]}};
    CU_CHECK([profiles isEqualToDictionary:expected]);
    CU_CHECK([[store mappingFromOptions:[store optionsForDevice:device inProfiles:profiles]]
        isEqualToArray:(@[@1,@0,@2,@8,@4,@5,@6,@7])]);
    CU_CHECK([store optionsForDevice:@"other" inProfiles:profiles].count == 0);
    CU_CHECK([store optionsForDevice:device inProfiles:@{device: @"bad"}].count == 0);
    CU_CHECK([store profilesFromValue:@[@1]].count == 0);
    CU_CHECK([store profiles:profiles byRemovingDevice:device].count == 0);
    NSDictionary *options = profiles[device];
    CU_CHECK([CUControllerBindingStore doubleOption:@"GameStickSensitivity" options:options fallback:1
                                            minimum:.25 maximum:2.5] == 1.5);
    CU_CHECK([CUControllerBindingStore doubleOption:@"GameStickDeadZone" options:options fallback:.16
                                            minimum:.04 maximum:.4] == .16);
    CU_CHECK([CUControllerBindingStore doubleOption:@"X" options:@{@"X": @9} fallback:1 minimum:.25 maximum:2.5] == 2.5);
    CU_CHECK([CUControllerBindingStore doubleOption:@"X" options:@{@"X": @"no"} fallback:1 minimum:0 maximum:2] == 1);

    // The remap gesture.
    NSArray *standard = store.standardMapping;
    NSUInteger slot = 0;
    NSArray *changed = [store mapping:standard byCyclingAction:1 unassignedSlot:3 newSlot:&slot];
    CU_CHECK(slot == 2 && [changed isEqualToArray:(@[@0,@2,@1,@8,@4,@5,@6,@7])]);
    changed = [store mapping:standard byCyclingAction:7 unassignedSlot:3 newSlot:&slot]; // Last slot wraps.
    CU_CHECK(slot == 0 && [changed isEqualToArray:(@[@7,@1,@2,@8,@4,@5,@6,@0])]);
    changed = [store mapping:standard byCyclingAction:3 unassignedSlot:3 newSlot:&slot]; // Unassigned.
    CU_CHECK(slot == 3 && [changed isEqualToArray:(@[@0,@1,@2,@3,@4,@5,@6,@7])]);
}

static void TestDefaultsRoundTrip(void) {
    NSString *suite = [NSString stringWithFormat:@"commonUtils.input.tests.%d", getpid()];
    NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:suite];
    CUControllerBindingStore *store = SampleStore(defaults);
    CU_CHECK([store storedProfiles].count == 0);
    [defaults setObject:@"corrupt" forKey:@"GameControllerBindings"];
    CU_CHECK([store storedProfiles].count == 0);
    CU_CHECK(![store setValue:@1 forOption:@"GameStickSensitivity" gamepad:nil]);
    CU_CHECK([[store mappingForGamepad:nil] isEqualToArray:store.standardMapping]);

    GCController *controller = [GCController controllerWithExtendedGamepad];
    GCExtendedGamepad *pad = controller.extendedGamepad;
    NSString *key = [CUControllerBindingStore deviceKeyForGamepad:pad];
    NSString *expectedKey = [NSString stringWithFormat:@"%@/%@", pad.controller.productCategory,
                                                    pad.controller.vendorName ?: @""];
    CU_CHECK(key && [key isEqualToString:expectedKey]);
    CU_CHECK([CUControllerBindingStore deviceKeyForGamepad:nil] == nil);
    CU_CHECK([store setValue:@.2 forOption:@"GameStickDeadZone" gamepad:pad]);
    CU_CHECK([store doubleOption:@"GameStickDeadZone" forGamepad:pad fallback:.16 minimum:.04 maximum:.4] == .2);
    CU_CHECK(([store setValue:@[@1,@0,@2,@8,@4,@5,@6,@7] forOption:@"Buttons" gamepad:pad]));
    CU_CHECK([[store mappingForGamepad:pad] isEqualToArray:(@[@1,@0,@2,@8,@4,@5,@6,@7])]);
    NSDictionary *raw = [defaults objectForKey:@"GameControllerBindings"];
    CU_CHECK([raw isKindOfClass:NSDictionary.class] && [raw[key][@"GameStickDeadZone"] isEqual:@.2]);
    CU_CHECK([store resetGamepad:pad]);
    CU_CHECK(![store resetGamepad:pad]);
    CU_CHECK([store storedProfiles].count == 0);
    NSArray *labels = [CUControllerBindingStore slotLabelsForGamepad:pad fallback:CUControllerBindingStore.defaultSlotLabels];
    CU_CHECK(labels.count == 8);
    CU_CHECK([[CUControllerBindingStore slotLabelsForGamepad:nil fallback:CUControllerBindingStore.defaultSlotLabels]
        isEqualToArray:CUControllerBindingStore.defaultSlotLabels]);
    [defaults removePersistentDomainForName:suite];
}

int main(void) {
    @autoreleasepool {
        TestMappingValidation();
        TestTransforms();
        TestDefaultsRoundTrip();
    }
    return CU_TEST_RESULT("test_bindings");
}
