// Picture-frame math for an external display on Apple systems: the portable
// frame and crop math (ports/ExternalDisplay/include/CUDisplayFit.h) plus
// CoreGraphics pointer mapping. Self-contained (C, C++, Objective-C; macOS and
// iOS): engine code may include it by relative path without the commonUtils
// include directories.
#ifndef CU_EXTERNAL_DISPLAY_GEOMETRY_H
#define CU_EXTERNAL_DISPLAY_GEOMETRY_H

#include "../../../../ports/ExternalDisplay/include/CUDisplayFit.h"
#include <CoreGraphics/CGGeometry.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// `picture` scaled to fit `bounds`, centered (CGRectZero when empty).
static inline CGRect CUAspectFitRect(CGRect bounds, CGSize picture) {
    if (CGRectIsEmpty(bounds) || picture.width <= 0 || picture.height <= 0) return CGRectZero;
    const CGFloat scale = fmin(bounds.size.width / picture.width, bounds.size.height / picture.height);
    const CGFloat width = picture.width * scale, height = picture.height * scale;
    return CGRectMake(CGRectGetMidX(bounds) - width / 2, CGRectGetMidY(bounds) - height / 2, width, height);
}

// Maps a pointer position on the device's `input` area onto the external
// `picture` (both in points). `verticalInset` is the fraction of the input
// cropped at the top and at the bottom of the external picture; a point in a
// cropped band, or outside the input, maps nowhere.
static inline bool CUExternalPointerPoint(CGPoint point, CGRect input, CGRect picture, CGFloat verticalInset,
                                          CGPoint *mapped) {
    if (CGRectIsEmpty(picture) || !CGRectContainsPoint(input, point)) return false;
    const CGFloat x = (point.x - input.origin.x) / input.size.width;
    const CGFloat y = (point.y - input.origin.y) / input.size.height;
    if (y < verticalInset || y >= 1 - verticalInset) return false;
    *mapped = CGPointMake(picture.origin.x + x * picture.size.width,
        picture.origin.y + (y - verticalInset) * picture.size.height / (1 - 2 * verticalInset));
    return true;
}

// The same for a mirrored view (a launcher) aspect-fitted into `display`.
static inline bool CUMirrorPointerPoint(CGPoint point, CGRect source, CGRect display, CGPoint *mapped) {
    return CUExternalPointerPoint(point, source, CUAspectFitRect(display, source.size), 0, mapped);
}

// Retro cursors scale by whole pixels: one source pixel per 1024 output pixels of width.
static inline CGFloat CUCursorPixel(CGFloat pictureWidth, CGFloat scale) {
    if (!(scale > 0)) return 1;
    return fmax(1, round(pictureWidth * scale / 1024.0)) / scale;
}

// Whether the external scene's window shows: always, unless the app lets iOS
// mirror the device while neither the game picture (`presenting`) nor a
// mirrored view goes out (`keepsSystemMirroring`, see CUExternalDisplay).
static inline bool CUExternalWindowVisible(bool keepsSystemMirroring, bool presenting, bool mirroring) {
    return !keepsSystemMirroring || presenting || mirroring;
}

#ifdef __cplusplus
}
#endif

#endif
