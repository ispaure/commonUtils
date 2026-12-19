// External display for game ports: with a USB-C or AirPlay display
// connected, the app gets a non-interactive scene there. Its window holds a
// CAMetalLayer-backed surface the renderer draws the game picture into,
// paced by that display's own display link, while touch, controller and
// keyboard input stay on the device. Optionally the scene mirrors a device
// view (a launcher) as a snapshot with the pointer drawn on it.
//
// Adoption: declare CUExternalDisplaySceneDelegate for the
// UIWindowSceneSessionRoleExternalDisplayNonInteractive role in Info.plist
// (earlier systems), and call -registerAccessoryWithViewController: from the
// main scene's root view controller once it exists (iOS 27 scene accessory).
#ifndef CU_EXTERNAL_DISPLAY_H
#define CU_EXTERNAL_DISPLAY_H

#include "CUPortsBase.h"
#include "CUExternalDisplayGeometry.h"

CU_EXTERN_C_BEGIN

// All functions: main thread.
// An external scene is connected and in the foreground.
CU_EXPORT bool CUExternalDisplayAttached(void);
// The surface's CAMetalLayer while the game picture goes out (attached,
// presenting, not mirroring), else NULL. With `takeFrame` it also consumes
// the display's pending refresh: NULL until the next one, so frames sent to
// the display follow its rate.
CU_EXPORT void *CU_NULLABLE CUExternalDisplayMetalLayer(bool takeFrame);
// Whether the game picture should go out (default false: the scene stays black).
CU_EXPORT void CUExternalDisplaySetPresenting(bool presenting);
// Where the renderer placed the picture in a drawable of drawableWidth ×
// drawableHeight pixels, from a source sourceHeight rows tall. Used to map
// the pointer onto the display.
CU_EXPORT void CUExternalDisplaySetPicture(CUExternalPicture picture, double drawableWidth, double drawableHeight,
                                           unsigned sourceHeight);
// The game's pointer on the device: `point` within `input` (points). Drawn
// on the display with the cursor image while `visible`.
CU_EXPORT void CUExternalDisplaySetPointer(CGPoint point, CGRect input, bool visible);
// Called on each refresh of the external display (pace rendering from it),
// and when the attachment changes.
CU_EXPORT void CUExternalDisplaySetFrameCallback(void (*CU_NULLABLE callback)(void *CU_NULLABLE context),
                                                 void *CU_NULLABLE context);
CU_EXPORT void CUExternalDisplaySetAttachmentCallback(void (*CU_NULLABLE callback)(bool attached, void *CU_NULLABLE context),
                                                      void *CU_NULLABLE context);

CU_EXTERN_C_END

#ifdef __OBJC__
#import <UIKit/UIKit.h>

NS_ASSUME_NONNULL_BEGIN

// The external surface: a CAMetalLayer sized to the display's native pixels.
@interface CUExternalDisplayView : UIView
@property(nonatomic, readonly) CAMetalLayer *metalLayer;
// The picture rectangle in points, and the cropped fraction at top and bottom.
@property(nonatomic) CGRect picture;
@property(nonatomic) CGFloat verticalInset;
@end

@interface CUExternalDisplay : NSObject
@property(class, nonatomic, readonly) CUExternalDisplay *shared;

// iOS 27: present the external display through a scene accessory on a
// visible view controller. Earlier systems use the Info.plist scene. Safe
// to call repeatedly.
- (void)registerAccessoryWithViewController:(UIViewController *)controller;
@property(nonatomic, copy) NSString *sceneConfigurationName;          // "External Display"

@property(nonatomic, readonly, getter=isAttached) BOOL attached;
@property(nonatomic, readonly, nullable) CUExternalDisplayView *surface;
@property(nonatomic, readonly, nullable) UIWindowScene *scene;
@property(nonatomic) BOOL presenting;
// Hide the external window while neither the game picture (`presenting`) nor
// `mirrorSource` goes out, so iOS keeps mirroring the device there: for a
// renderer that cannot draw into the surface (an OpenGL fallback) or a player
// who turned the display off. Default NO: the display stays black instead.
@property(nonatomic) BOOL keepsSystemMirroring;

// Mirror this device view on the display instead of the game picture
// (snapshots at mirrorFramesPerSecond, aspect-fitted). The module tracks
// the hardware pointer over it and draws the cursor at the same spot.
@property(nonatomic, weak, nullable) UIView *mirrorSource;
@property(nonatomic) double mirrorFramesPerSecond;                    // 30

// Cursor drawn for the game pointer and over the mirror (nil: arrow.up.left).
// Pixel-art cursors are scaled by whole pixels (CUCursorPixel); their hotspot
// is `cursorHotspot` source pixels from the top-left.
@property(nonatomic, strong, nullable) UIImage *cursorImage;
@property(nonatomic) CGPoint cursorHotspot;                           // (1, 1)

// Called after a scene connects (add overlays to `surface`), on refreshes,
// and when the attachment changes (show the device-side cover).
@property(nonatomic, copy, nullable) void (^surfaceConnected)(CUExternalDisplayView *surface);
@property(nonatomic, copy, nullable) void (^frameRequested)(void);
@property(nonatomic, copy, nullable) void (^attachmentChanged)(BOOL attached);
@property(nonatomic, copy, nullable) void (^log)(NSString *message);

// Refresh the game cursor (after -setPointer:… or a cursor image change).
- (void)setPointer:(CGPoint)point input:(CGRect)input visible:(BOOL)visible;

// A black view with a centered note for the device's game area while the
// picture is on the display ("Playing on the external display").
+ (UIView *)coverViewWithText:(nullable NSString *)text;
@end

// Named in Info.plist for the external-display role, and used by the iOS 27 accessory.
@interface CUExternalDisplaySceneDelegate : UIResponder <UIWindowSceneDelegate>
@property(nonatomic, strong, nullable) UIWindow *window;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
