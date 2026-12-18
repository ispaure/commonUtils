// Touch-screen haptics. See include/CUTouchHaptics.h.
#import "CUTouchHaptics.h"

#import <UIKit/UIKit.h>

#define CUImpactStyleCount 5u

static UIImpactFeedbackStyle CUUIKitImpactStyle(CUTouchImpactStyle style) {
    switch (style) {
        case CU_TOUCH_IMPACT_MEDIUM: return UIImpactFeedbackStyleMedium;
        case CU_TOUCH_IMPACT_HEAVY: return UIImpactFeedbackStyleHeavy;
        case CU_TOUCH_IMPACT_SOFT: return UIImpactFeedbackStyleSoft;
        case CU_TOUCH_IMPACT_RIGID: return UIImpactFeedbackStyleRigid;
        case CU_TOUCH_IMPACT_LIGHT:
        default: return UIImpactFeedbackStyleLight;
    }
}

@implementation CUTouchHaptics {
    UIImpactFeedbackGenerator *_impacts[CUImpactStyleCount];
    UISelectionFeedbackGenerator *_selection;
    UINotificationFeedbackGenerator *_notification;
}

+ (CUTouchHaptics *)shared {
    static CUTouchHaptics *shared;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ shared = [CUTouchHaptics new]; });
    return shared;
}

- (instancetype)init {
    if ((self = [super init])) {
        _enabled = YES;
        _prefersViewAttachedGenerators = YES;
    }
    return self;
}

- (void)dropGenerators {
    for (NSUInteger i = 0; i < CUImpactStyleCount; ++i) _impacts[i] = nil;
    _selection = nil;
    _notification = nil;
}

- (void)setView:(UIView *)view {
    if (_view == view) return;
    _view = view;
    [self dropGenerators];
}

- (void)setPrefersViewAttachedGenerators:(BOOL)prefers {
    if (_prefersViewAttachedGenerators == prefers) return;
    _prefersViewAttachedGenerators = prefers;
    [self dropGenerators];
}

- (UIView *)attachmentView {
    return _prefersViewAttachedGenerators ? _view : nil;
}

- (UIImpactFeedbackGenerator *)impactGenerator:(CUTouchImpactStyle)style {
    const NSUInteger index = (NSUInteger)style < CUImpactStyleCount ? (NSUInteger)style : 0;
    if (!_impacts[index]) {
        UIView *view = [self attachmentView];
        const UIImpactFeedbackStyle uiStyle = CUUIKitImpactStyle((CUTouchImpactStyle)index);
        if (@available(iOS 17.5, *)) {
            if (view) _impacts[index] = [UIImpactFeedbackGenerator feedbackGeneratorWithStyle:uiStyle forView:view];
        }
        if (!_impacts[index]) _impacts[index] = [[UIImpactFeedbackGenerator alloc] initWithStyle:uiStyle];
    }
    return _impacts[index];
}

- (UISelectionFeedbackGenerator *)selectionGenerator {
    if (!_selection) {
        UIView *view = [self attachmentView];
        if (@available(iOS 17.5, *)) {
            if (view) _selection = [UISelectionFeedbackGenerator feedbackGeneratorForView:view];
        }
        if (!_selection) _selection = [UISelectionFeedbackGenerator new];
    }
    return _selection;
}

- (UINotificationFeedbackGenerator *)notificationGenerator {
    if (!_notification) {
        UIView *view = [self attachmentView];
        if (@available(iOS 17.5, *)) {
            if (view) _notification = [UINotificationFeedbackGenerator feedbackGeneratorForView:view];
        }
        if (!_notification) _notification = [UINotificationFeedbackGenerator new];
    }
    return _notification;
}

- (void)prepare {
    if (!_enabled) return;
    [[self impactGenerator:CU_TOUCH_IMPACT_LIGHT] prepare];
    [[self selectionGenerator] prepare];
}

- (void)impact:(CUTouchImpactStyle)style {
    [self impact:style intensity:-1];
}

- (void)impact:(CUTouchImpactStyle)style intensity:(float)intensity {
    if (!_enabled) return;
    UIImpactFeedbackGenerator *generator = [self impactGenerator:style];
    if (intensity < 0) [generator impactOccurred];
    else [generator impactOccurredWithIntensity:intensity > 1 ? 1 : intensity];
    [generator prepare];
}

- (void)selection {
    if (!_enabled) return;
    UISelectionFeedbackGenerator *generator = [self selectionGenerator];
    [generator selectionChanged];
    [generator prepare];
}

- (void)notify:(CUTouchNotificationType)type {
    if (!_enabled) return;
    const UINotificationFeedbackType uiType = type == CU_TOUCH_NOTIFY_WARNING ? UINotificationFeedbackTypeWarning :
        type == CU_TOUCH_NOTIFY_ERROR ? UINotificationFeedbackTypeError : UINotificationFeedbackTypeSuccess;
    UINotificationFeedbackGenerator *generator = [self notificationGenerator];
    [generator notificationOccurred:uiType];
    [generator prepare];
}
@end

static void CURunOnMain(dispatch_block_t block) {
    if (NSThread.isMainThread) block();
    else dispatch_async(dispatch_get_main_queue(), block);
}

void CUTouchHapticsSetEnabled(bool enabled) {
    CURunOnMain(^{ CUTouchHaptics.shared.enabled = enabled; });
}

void CUTouchHapticsPrepare(void) {
    CURunOnMain(^{ [CUTouchHaptics.shared prepare]; });
}

void CUTouchHapticsImpact(CUTouchImpactStyle style, float intensity) {
    CURunOnMain(^{ [CUTouchHaptics.shared impact:style intensity:intensity]; });
}

void CUTouchHapticsSelection(void) {
    CURunOnMain(^{ [CUTouchHaptics.shared selection]; });
}

void CUTouchHapticsNotify(CUTouchNotificationType type) {
    CURunOnMain(^{ [CUTouchHaptics.shared notify:type]; });
}
