// Picture-frame math for an external display. Self-contained (C, C++,
// Objective-C; macOS and iOS): engine code may include it by relative path
// without the commonUtils include directories.
#ifndef CU_EXTERNAL_DISPLAY_GEOMETRY_H
#define CU_EXTERNAL_DISPLAY_GEOMETRY_H

#include <CoreGraphics/CGGeometry.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Rows to crop from the top and the bottom of a width × height picture so it
// shows at aspectWidth:aspectHeight around its optical center (0 when it is
// already as wide). NOLF2 crops its 4:3 scripted camera to 16:9.
static inline unsigned CUExternalCropInset(unsigned width, unsigned height, unsigned aspectWidth,
                                           unsigned aspectHeight) {
    if (!aspectWidth || !aspectHeight) return 0;
    const uint64_t pictureHeight = (uint64_t)width * aspectHeight / aspectWidth;
    return pictureHeight < height ? (unsigned)((height - pictureHeight) / 2) : 0;
}

typedef struct {
    double x, y, width, height;   // in output pixels
    unsigned inset;               // source rows cropped at the top and at the bottom
} CUExternalPicture;

// Where a width × height source goes on an outputWidth × outputHeight
// display. The picture sits, centered, in a slot of `slotAspect` (≤ 0: the
// source's own aspect) and keeps its own aspect inside it (a narrower
// source is pillarboxed in the slot). With a crop aspect (cropWidth > 0) the
// source is cropped to it and fills a slot of that aspect.
static inline CUExternalPicture CUExternalPictureFrame(unsigned width, unsigned height, unsigned outputWidth,
                                                       unsigned outputHeight, double slotAspect,
                                                       unsigned cropWidth, unsigned cropHeight) {
    CUExternalPicture result = {0, 0, 0, 0, 0};
    if (!width || !height || !outputWidth || !outputHeight) return result;
    const bool crop = cropWidth && cropHeight;
    result.inset = crop ? CUExternalCropInset(width, height, cropWidth, cropHeight) : 0;
    const double sourceAspect = (double)width / height;
    const double slot = crop ? (double)cropWidth / cropHeight : (slotAspect > 0 ? slotAspect : sourceAspect);
    const double slotWidth = fmin(outputWidth, outputHeight * slot);
    const double aspect = crop ? slot : sourceAspect;
    const double pictureWidth = fmin(slotWidth, slotWidth / slot * aspect);
    const double pictureHeight = pictureWidth / aspect;
    result.x = (outputWidth - pictureWidth) / 2;
    result.y = (outputHeight - pictureHeight) / 2;
    result.width = pictureWidth;
    result.height = pictureHeight;
    return result;
}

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
