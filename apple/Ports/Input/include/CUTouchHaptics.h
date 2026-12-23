// Touch-screen haptics: prepared UIKit feedback generators behind a C API.
// For example, a light impact for HUD buttons (intensity .45) and a full one
// for a selection wheel. On iOS 17.5+ generators can be attached to a view
// (the modern path, so feedback follows the view's window and scene); set
// prefersViewAttachedGenerators = NO to force the older generators.
// Devices without a Taptic Engine (iPads) silently do nothing.
// The C API may be called from any thread (off-main calls are dispatched
// asynchronously to main).
#ifndef CU_TOUCH_HAPTICS_H
#define CU_TOUCH_HAPTICS_H

#include "CUInputBase.h"

CU_EXTERN_C_BEGIN
CU_INPUT_ASSUME_NONNULL_BEGIN

typedef enum CUTouchImpactStyle {
    CU_TOUCH_IMPACT_LIGHT = 0,
    CU_TOUCH_IMPACT_MEDIUM = 1,
    CU_TOUCH_IMPACT_HEAVY = 2,
    CU_TOUCH_IMPACT_SOFT = 3,
    CU_TOUCH_IMPACT_RIGID = 4
} CUTouchImpactStyle;

typedef enum CUTouchNotificationType {
    CU_TOUCH_NOTIFY_SUCCESS = 0,
    CU_TOUCH_NOTIFY_WARNING = 1,
    CU_TOUCH_NOTIFY_ERROR = 2
} CUTouchNotificationType;

CU_EXPORT void CUTouchHapticsSetEnabled(bool enabled);
// Prepare the generators ahead of a likely interaction (lowers latency).
CU_EXPORT void CUTouchHapticsPrepare(void);
// intensity in 0..1; a negative intensity plays the style's default.
CU_EXPORT void CUTouchHapticsImpact(CUTouchImpactStyle style, float intensity);
CU_EXPORT void CUTouchHapticsSelection(void);
CU_EXPORT void CUTouchHapticsNotify(CUTouchNotificationType type);

CU_INPUT_ASSUME_NONNULL_END
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

@class UIView;

NS_ASSUME_NONNULL_BEGIN

// Main thread only.
@interface CUTouchHaptics : NSObject
@property(class, nonatomic, readonly) CUTouchHaptics *shared;
@property(nonatomic) BOOL enabled; // YES.
// Modern path switch (iOS 17.5+): attach generators to `view`. YES.
@property(nonatomic) BOOL prefersViewAttachedGenerators;
// Changing the view recreates the generators.
@property(nonatomic, weak, nullable) UIView *view;
- (void)prepare;
- (void)impact:(CUTouchImpactStyle)style;
- (void)impact:(CUTouchImpactStyle)style intensity:(float)intensity;
- (void)selection;
- (void)notify:(CUTouchNotificationType)type;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
