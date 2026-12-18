// Screen-shape helpers for launchers and game layouts on iPhone, iPad and
// the foldable iPhone Duo: device detection, camera occlusion and fold
// division handling (iOS 27.1 reserved regions), and the settings layout
// rule. Plain C on CoreGraphics; includable from C, C++ and Objective-C.
#ifndef CU_LAUNCH_LAYOUT_H
#define CU_LAUNCH_LAYOUT_H

#include "CUPortsBase.h"
#include <CoreGraphics/CGGeometry.h>

CU_EXTERN_C_BEGIN

// The foldable iPhone Duo (model iPhone19,4; in the Simulator, its device type).
CU_EXPORT bool CUDeviceIsDuo(void);
// The Duo's small outer (cover) display, by native pixel size.
CU_EXPORT bool CUDuoCoverDisplay(CGSize nativePixels);

typedef struct {
    CGRect first;      // the whole usable area, or the first pane of a fold
    CGRect second;     // the second pane; CGRectZero without a usable fold
    bool sideBySide;   // the panes are left and right (a vertical fold)
} CULauncherPanes;

// The safe area with a reported occlusion (camera) cut off along the
// bounds edge it is closest to. UIKit already reports interactive margins.
CU_EXPORT CGRect CULauncherAvoidOcclusion(CGRect bounds, CGRect safe, CGRect occlusion);
// Splits the safe area at a fold division that spans the whole bounds.
CU_EXPORT CULauncherPanes CULauncherFoldPanes(CGRect bounds, CGRect safe, CGRect division);

// The settings console (category rail beside the detail page) fits: on a
// fold when both panes are large enough, otherwise when the single area is
// at least `wideWidth` points wide (`duoLandscapeWidth` on the open Duo in
// landscape). Accessibility text sizes always use a single column.
typedef struct {
    double wideWidth;            // 620
    double duoLandscapeWidth;    // 540
    double paneMinFirstWidth;    // 200 (rail pane)
    double paneMinSecondWidth;   // 240 (detail pane)
    double paneMinHeight;        // 128
} CULauncherConsoleRule;
CU_EXPORT CULauncherConsoleRule CULauncherConsoleRuleDefault(void);
CU_EXPORT bool CULauncherUsesConsole(CULauncherConsoleRule rule, CULauncherPanes panes, double fallbackWidth,
                                     bool accessibilityText, bool openDuoLandscape);

CU_EXTERN_C_END

#endif
