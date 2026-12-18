// Per-controller binding store: a dictionary in NSUserDefaults keyed by a
// controller "device key", each entry holding that controller's button
// mapping and option overrides (stick sensitivity, dead zone, ...).
//
// Stored format (byte-compatible with NOLF2's NOLFControllerBindings):
//   <defaultsKey>: NSDictionary {
//     "<productCategory>/<vendorName or empty>": NSDictionary {
//       "<mappingKey>": NSArray<NSNumber> of slotCount action indices, one per
//                       physical slot (default order A, B, X, Y, right trigger,
//                       left trigger, left shoulder, right shoulder),
//       "<option key>": NSNumber override (e.g. NOLFStickSensitivity), ...
//     }, ...
//   }
// A mapping is valid only if it has exactly slotCount entries, all distinct,
// each equal to an integer 0..actionCount-1; otherwise the standard mapping
// applies. A missing option falls back to the app's global value.
#ifndef CU_CONTROLLER_BINDINGS_H
#define CU_CONTROLLER_BINDINGS_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

// C access through the shared store (CUControllerBindingStore.shared) and the
// current gamepad (GCController.current, else the first extended gamepad).
// Main thread.
// Writes up to `capacity` action indices for the slots; returns the slot
// count (0 without a shared store).
CU_EXPORT unsigned CUControllerBindingsCurrentMapping(unsigned *CU_INPUT_NULLABLE actions, unsigned capacity);
// Per-device override of `option`, else `fallback`, clamped to [minimum, maximum].
CU_EXPORT double CUControllerBindingsCurrentOption(const char *CU_INPUT_NULLABLE option, double fallback, double minimum,
                                                   double maximum);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class GCController, GCExtendedGamepad;

NS_ASSUME_NONNULL_BEGIN

@interface CUControllerBindingStore : NSObject
// Optional app-wide store for the C API.
@property(class, nonatomic, strong, nullable) CUControllerBindingStore *shared;

// NOLF2: defaultsKey @"NOLFControllerBindings", standardMapping
// @[@0,@1,@2,@8,@4,@5,@6,@7], actionCount 9.
- (instancetype)initWithDefaultsKey:(NSString *)defaultsKey
                    standardMapping:(NSArray<NSNumber *> *)standardMapping
                        actionCount:(NSUInteger)actionCount NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;

@property(nonatomic, readonly, copy) NSString *defaultsKey;
@property(nonatomic, readonly, copy) NSArray<NSNumber *> *standardMapping;
@property(nonatomic, readonly) NSUInteger actionCount;
@property(nonatomic, readonly) NSUInteger slotCount; // standardMapping.count.
@property(nonatomic, copy) NSString *mappingKey;     // @"Buttons".
@property(nonatomic, strong) NSUserDefaults *defaults; // standardUserDefaults.

// "<productCategory>/<vendorName or empty>"; nil without a controller.
+ (nullable NSString *)deviceKeyForController:(nullable GCController *)controller;
+ (nullable NSString *)deviceKeyForGamepad:(nullable GCExtendedGamepad *)gamepad;
// Localized names of the default slots (A, B, X, Y, right trigger, left
// trigger, left shoulder, right shoulder), `fallback` per slot when the
// controller gives none or there is no controller. fallback must have 8 names.
+ (NSArray<NSString *> *)slotLabelsForGamepad:(nullable GCExtendedGamepad *)gamepad
                                     fallback:(NSArray<NSString *> *)fallback;
// NOLF2's fallback names: A, B, X, Y, Right trigger, Left trigger, Left bumper, Right bumper.
+ (NSArray<NSString *> *)defaultSlotLabels;

// ---- Pure transforms, usable on a settings draft ----
// Stored value if it is a dictionary, else @{}.
- (NSDictionary *)profilesFromValue:(nullable id)value;
// Entry for `deviceKey` if it is a dictionary, else @{}.
- (NSDictionary *)optionsForDevice:(nullable NSString *)deviceKey inProfiles:(nullable NSDictionary *)profiles;
- (NSArray<NSNumber *> *)mappingFromOptions:(nullable NSDictionary *)options;
- (BOOL)isValidMapping:(nullable id)mapping;
// Returns profiles with options[key] = value for the device (value nil removes it).
- (NSDictionary *)profiles:(nullable NSDictionary *)profiles
            bySettingValue:(nullable id)value
                 forOption:(NSString *)key
                    device:(NSString *)deviceKey;
- (NSDictionary *)profiles:(nullable NSDictionary *)profiles byRemovingDevice:(NSString *)deviceKey;
// NOLF2's remap gesture: an assigned action swaps with the next slot
// (wrapping); an unassigned action takes `unassignedSlot`. Returns the new
// mapping; *slot receives the action's new slot.
- (NSArray<NSNumber *> *)mapping:(NSArray<NSNumber *> *)mapping
                  byCyclingAction:(NSUInteger)action
                   unassignedSlot:(NSUInteger)unassignedSlot
                          newSlot:(NSUInteger *_Nullable)slot;
// options[key] ?: fallback, as a double clamped to [minimum, maximum].
+ (double)doubleOption:(NSString *)key
               options:(nullable NSDictionary *)options
              fallback:(double)fallback
               minimum:(double)minimum
               maximum:(double)maximum;

// ---- NSUserDefaults-backed ----
- (NSDictionary *)storedProfiles;
- (void)storeProfiles:(NSDictionary *)profiles;
- (NSDictionary *)optionsForGamepad:(nullable GCExtendedGamepad *)gamepad;
- (NSArray<NSNumber *> *)mappingForGamepad:(nullable GCExtendedGamepad *)gamepad;
- (double)doubleOption:(NSString *)key
            forGamepad:(nullable GCExtendedGamepad *)gamepad
              fallback:(double)fallback
               minimum:(double)minimum
               maximum:(double)maximum;
// Without a controller, nothing is stored and NO is returned.
- (BOOL)setValue:(nullable id)value forOption:(NSString *)key gamepad:(nullable GCExtendedGamepad *)gamepad;
- (BOOL)resetGamepad:(nullable GCExtendedGamepad *)gamepad;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
