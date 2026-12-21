// Picture-frame math for a second display (an external monitor or TV): where
// the game's picture goes and what it crops. Pure C, self-contained (C, C++,
// Objective-C; any platform): engine code may include it by relative path
// without the commonUtils include directories. The Apple frontend adds
// CoreGraphics pointer mapping (apple/Ports/ExternalDisplay/include/
// CUExternalDisplayGeometry.h); the Android one places its Presentation the
// same way (android/Ports, ExternalDisplay).
#ifndef CU_DISPLAY_FIT_H
#define CU_DISPLAY_FIT_H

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

#ifdef __cplusplus
}
#endif

#endif
