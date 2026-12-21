// Host test for CUDisplayFit.h (plain C, any host). The NOLF2 cases are its
// tests/native/test_pointer_display.mm expectations.
#include "CUDisplayFit.h"

#include <stdio.h>

static int failures, checks;
#define CHECK(cond) do { ++checks; if (!(cond)) { ++failures; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); } } while (0)


// NOLF2: 4:3 slot for gameplay, 16:9 crop for scripted cameras.
static CUExternalPicture Nolf(unsigned w, unsigned h, unsigned ow, unsigned oh, bool cinematic) {
    return CUExternalPictureFrame(w, h, ow, oh, 4. / 3., cinematic ? 16 : 0, 9);
}

int main(void) {
    CHECK(CUExternalCropInset(1600, 1200, 16, 9) == 150);
    CHECK(CUExternalCropInset(1920, 1080, 16, 9) == 0);
    CHECK(CUExternalCropInset(2853, 2007, 16, 9) == 201);
    CHECK(CUExternalCropInset(1600, 1200, 0, 9) == 0);
    CUExternalPicture p = Nolf(1600, 1200, 1920, 1080, false);
    CHECK(p.x == 240 && p.y == 0 && p.width == 1440 && p.height == 1080 && p.inset == 0);
    p = Nolf(1600, 1200, 1920, 1080, true);
    CHECK(p.x == 0 && p.y == 0 && p.width == 1920 && p.height == 1080 && p.inset == 150);
    p = Nolf(2853, 2007, 1920, 1080, false);
    CHECK(p.x == 240 && p.y > 0 && p.inset == 0);
    // Source aspect slot (FlatOut 2 and Portal 2 style letterboxing).
    p = CUExternalPictureFrame(2556, 1179, 1920, 1080, 0, 0, 0);
    CHECK(p.x == 0 && p.width == 1920 && p.y > 0 && p.height < 1080);
    p = CUExternalPictureFrame(0, 1179, 1920, 1080, 0, 0, 0);
    CHECK(p.width == 0 && p.height == 0);
    printf("display fit: %d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
