// Host test for CUExternalDisplayGeometry.h's CoreGraphics helpers (plain C on
// macOS). The frame and crop math is tested in ports/ExternalDisplay/tests.
#include "CUExternalDisplayGeometry.h"

#include <stdio.h>

static int failures, checks;
#define CHECK(cond) do { ++checks; if (!(cond)) { ++failures; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); } } while (0)

int main(void) {
    const CGRect phone = CGRectMake(10, 20, 400, 300), external = CGRectMake(120, 0, 720, 540);
    CGPoint m;
    CHECK(CUExternalPointerPoint(CGPointMake(110, 95), phone, external, 0, &m) && CGPointEqualToPoint(m, CGPointMake(300, 135)));
    CHECK(!CUExternalPointerPoint(CGPointMake(0, 95), phone, external, 0, &m));
    CHECK(!CUExternalPointerPoint(CGPointMake(110, 40), phone, external, .125, &m));
    CHECK(CUExternalPointerPoint(CGPointMake(110, 170), phone, external, .125, &m) && CGPointEqualToPoint(m, CGPointMake(300, 270)));
    const CGRect upright = CGRectMake(0, 0, 500, 1000), tv = CGRectMake(0, 0, 1920, 1080);
    CHECK(CGRectEqualToRect(CUAspectFitRect(tv, upright.size), CGRectMake(690, 0, 540, 1080)));
    CHECK(CUMirrorPointerPoint(CGPointMake(125, 250), upright, tv, &m) && CGPointEqualToPoint(m, CGPointMake(825, 270)));
    CHECK(!CUMirrorPointerPoint(CGPointMake(-1, 250), upright, tv, &m));
    const CGRect wide = CGRectMake(10, 20, 1000, 500);
    CHECK(CGRectEqualToRect(CUAspectFitRect(tv, wide.size), CGRectMake(0, 60, 1920, 960)));
    CHECK(CUMirrorPointerPoint(CGPointMake(260, 145), wide, tv, &m) && CGPointEqualToPoint(m, CGPointMake(480, 300)));
    CHECK(CUCursorPixel(1440, 1) == 1 && CUCursorPixel(1920, 2) == 2 && CUCursorPixel(100, 0) == 1);
    // The window shows unless the app keeps the system's mirroring while idle.
    CHECK(CUExternalWindowVisible(false, false, false));
    CHECK(!CUExternalWindowVisible(true, false, false));
    CHECK(CUExternalWindowVisible(true, true, false) && CUExternalWindowVisible(true, false, true));
    printf("external display geometry: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
