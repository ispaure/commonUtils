// Generalized from NOLF2 (nolf2-ios runtime/kernel/src/sys/ios/ios_viewport.h,
// ios_window.mm IOSIsDuo, ios_launcher.mm usesSettingsConsoleForPanes:).
#include "CULaunchLayout.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <sys/utsname.h>

static const char *const duoModel = "iPhone19,4";

bool CUDeviceIsDuo(void) {
    static int duo = -1;
    if (duo < 0) {
#if TARGET_OS_SIMULATOR
        const char *model = getenv("SIMULATOR_MODEL_IDENTIFIER");
        duo = model && strcmp(model, duoModel) == 0;
#else
        struct utsname device;
        memset(&device, 0, sizeof(device));
        duo = uname(&device) == 0 && strcmp(device.machine, duoModel) == 0;
#endif
    }
    return duo;
}

bool CUDuoCoverDisplay(CGSize pixels) {
    return fmin(pixels.width, pixels.height) == 1398 && fmax(pixels.width, pixels.height) == 2034;
}

CGRect CULauncherAvoidOcclusion(CGRect bounds, CGRect safe, CGRect occlusion) {
    occlusion = CGRectIntersection(bounds, occlusion);
    if (CGRectIsEmpty(occlusion) || !CGRectIntersectsRect(safe, occlusion)) return safe;
    const CGFloat distances[] = {CGRectGetMinX(occlusion) - CGRectGetMinX(bounds),
        CGRectGetMinY(occlusion) - CGRectGetMinY(bounds), CGRectGetMaxX(bounds) - CGRectGetMaxX(occlusion),
        CGRectGetMaxY(bounds) - CGRectGetMaxY(occlusion)};
    unsigned edge = 0;
    for (unsigned i = 1; i < 4; ++i) if (distances[i] < distances[edge]) edge = i;
    CGRect free = bounds;
    switch (edge) {
        case 0: free.origin.x = CGRectGetMaxX(occlusion); free.size.width = CGRectGetMaxX(bounds) - free.origin.x; break;
        case 1: free.origin.y = CGRectGetMaxY(occlusion); free.size.height = CGRectGetMaxY(bounds) - free.origin.y; break;
        case 2: free.size.width = CGRectGetMinX(occlusion) - CGRectGetMinX(bounds); break;
        default: free.size.height = CGRectGetMinY(occlusion) - CGRectGetMinY(bounds); break;
    }
    return CGRectIntersection(safe, free);
}

CULauncherPanes CULauncherFoldPanes(CGRect bounds, CGRect safe, CGRect division) {
    const CULauncherPanes single = {safe, CGRectZero, false};
    const CGRect seam = CGRectIntersection(bounds, division);
    if (CGRectIsEmpty(seam)) return single;
    const bool vertical = seam.size.height > seam.size.width;
    CGRect first = safe, second = safe;
    if (vertical && seam.size.height >= bounds.size.height - 2) {
        first.size.width = CGRectGetMinX(seam) - CGRectGetMinX(safe);
        second.origin.x = CGRectGetMaxX(seam);
        second.size.width = CGRectGetMaxX(safe) - second.origin.x;
        if (first.size.width > 0 && second.size.width > 0) return (CULauncherPanes){first, second, true};
    } else if (!vertical && seam.size.width >= bounds.size.width - 2) {
        first.size.height = CGRectGetMinY(seam) - CGRectGetMinY(safe);
        second.origin.y = CGRectGetMaxY(seam);
        second.size.height = CGRectGetMaxY(safe) - second.origin.y;
        if (first.size.height > 0 && second.size.height > 0) return (CULauncherPanes){first, second, false};
    }
    return single;
}

CULauncherConsoleRule CULauncherConsoleRuleDefault(void) {
    return (CULauncherConsoleRule){620, 540, 200, 240, 128};
}

bool CULauncherUsesConsole(CULauncherConsoleRule rule, CULauncherPanes panes, double fallbackWidth,
                           bool accessibilityText, bool openDuoLandscape) {
    if (!CGRectIsEmpty(panes.second)) {
        return CGRectGetWidth(panes.first) >= rule.paneMinFirstWidth &&
            CGRectGetWidth(panes.second) >= rule.paneMinSecondWidth &&
            CGRectGetHeight(panes.first) >= rule.paneMinHeight && CGRectGetHeight(panes.second) >= rule.paneMinHeight;
    }
    if (accessibilityText) return false;
    double width = CGRectGetWidth(panes.first);
    if (width <= 0) width = fallbackWidth;
    return width >= (openDuoLandscape ? rule.duoLandscapeWidth : rule.wideWidth);
}
