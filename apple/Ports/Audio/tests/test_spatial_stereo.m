// Host tests for CUSpatialStereo (the real AUSpatialMixer, offline) and the
// Foundation part of LaunchMenu's CUSpatialAudio.h, built for macOS.
// Run: apple/Ports/Audio/tests/run_tests.sh
#import "CUSpatialAudio.h"
#import "CUSpatialStereo.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures;
#define CHECK(condition)                                                                 \
    do {                                                                                 \
        if (!(condition)) {                                                              \
            fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #condition); \
            ++failures;                                                                  \
        }                                                                                \
    } while (0)

enum { Rate = 48000, Frames = Rate / 2 };

// Half a second of a 440 Hz tone at -12 dBFS in the left channel, and in the
// right one too unless `leftOnly`.
static float *Tone(bool leftOnly) {
    float *samples = calloc(2 * (size_t)Frames, sizeof(float));
    for (uint32_t i = 0; i < Frames; ++i) {
        const float value = 0.25f * sinf(2.0f * (float)M_PI * 440.0f * (float)i / Rate);
        samples[2 * i] = value;
        samples[2 * i + 1] = leftOnly ? 0 : value;
    }
    return samples;
}

static double Energy(const float *samples, uint32_t from, uint32_t to, int channel) {
    double sum = 0;
    for (uint32_t i = from; i < to; ++i) sum += (double)samples[2 * i + channel] * samples[2 * i + channel];
    return sum;
}

static bool Finite(const float *samples, size_t count) {
    for (size_t i = 0; i < count; ++i)
        if (!isfinite(samples[i])) return false;
    return true;
}

// Processes `samples` in blocks of `block` frames.
static void Run(CUSpatialStereo *renderer, float *samples, uint32_t block) {
    for (uint32_t done = 0; done < Frames; done += block)
        CUSpatialStereoProcessInterleaved(renderer, samples + 2 * (size_t)done, Frames - done < block ? Frames - done : block);
}

static void TestPassThroughWhileInactive(void) {
    CUSpatialStereo *renderer = CUSpatialStereoCreate(Rate, 512, false);
    CHECK(renderer != NULL);
    if (!renderer) return;
    CHECK(!CUSpatialStereoIsActive(renderer));
    CHECK(CUSpatialStereoSampleRate(renderer) == Rate);
    float *samples = Tone(false), *original = Tone(false);
    Run(renderer, samples, 480);
    CHECK(memcmp(samples, original, 2 * sizeof(float) * Frames) == 0);
    free(samples), free(original);
    CUSpatialStereoDestroy(renderer);
}

static void TestSpatializesWhileActive(void) {
    CUSpatialStereo *renderer = CUSpatialStereoCreate(Rate, 512, true);
    CHECK(renderer != NULL);
    if (!renderer) return;
    CUSpatialStereoSetActive(renderer, true);
    CHECK(CUSpatialStereoIsActive(renderer));
    // A left-only tone: the virtual left speaker reaches both ears, the left one more.
    float *samples = Tone(true), *original = Tone(true);
    Run(renderer, samples, 1000);   // longer than the 512-frame slice
    CHECK(Finite(samples, 2 * (size_t)Frames));
    const uint32_t from = Rate / 10;   // past the fade and the mixer's start
    const double left = Energy(samples, from, Frames, 0), right = Energy(samples, from, Frames, 1);
    const double input = Energy(original, from, Frames, 0);
    printf("spatial: left %.3f, right %.3f of the input's energy; head tracking %s\n", left / input, right / input,
           CUSpatialStereoHeadTracks(renderer) ? "accepted" : "not accepted");
    CHECK(right > 0.01 * input);
    CHECK(left > right);
    CHECK(left + right > 0.1 * input && left + right < 4 * input);
    CHECK(memcmp(samples, original, 2 * sizeof(float) * Frames) != 0);
    free(samples), free(original);

    // Off again: after the 20 ms fade the mix passes through untouched.
    CUSpatialStereoSetActive(renderer, false);
    samples = Tone(false), original = Tone(false);
    Run(renderer, samples, 256);
    const uint32_t settled = Rate / 20;
    CHECK(memcmp(samples + 2 * settled, original + 2 * settled, 2 * sizeof(float) * (Frames - settled)) == 0);
    CHECK(Finite(samples, 2 * (size_t)Frames));
    // The fade has no step: neighbouring samples stay close.
    float jump = 0;
    for (uint32_t i = 1; i < settled; ++i) jump = fmaxf(jump, fabsf(samples[2 * i] - samples[2 * i - 2]));
    CHECK(jump < 0.1f);
    free(samples), free(original);
    CUSpatialStereoDestroy(renderer);
}

// Planar and 16-bit input give what interleaved float gives.
static void TestFormatsAgree(void) {
    CUSpatialStereo *a = CUSpatialStereoCreate(Rate, 0, false), *b = CUSpatialStereoCreate(Rate, 0, false),
                    *c = CUSpatialStereoCreate(Rate, 0, false);
    CHECK(a && b && c);
    if (!a || !b || !c) return;
    CUSpatialStereoSetActive(a, true), CUSpatialStereoSetActive(b, true), CUSpatialStereoSetActive(c, true);
    float *interleaved = Tone(true);
    float *left = calloc(Frames, sizeof(float)), *right = calloc(Frames, sizeof(float));
    int16_t *pcm = calloc(2 * (size_t)Frames, sizeof(int16_t));
    for (uint32_t i = 0; i < Frames; ++i) {
        left[i] = interleaved[2 * i], right[i] = interleaved[2 * i + 1];
        pcm[2 * i] = (int16_t)lrintf(interleaved[2 * i] * 32768.0f), pcm[2 * i + 1] = 0;
    }
    for (uint32_t done = 0; done < Frames; done += 960) {
        const uint32_t n = Frames - done < 960 ? Frames - done : 960;
        CUSpatialStereoProcessInterleaved(a, interleaved + 2 * (size_t)done, n);
        CUSpatialStereoProcessPlanar(b, left + done, right + done, n);
        CUSpatialStereoProcessInt16(c, pcm + 2 * (size_t)done, n);
    }
    float planar = 0, sixteen = 0;
    for (uint32_t i = 0; i < Frames; ++i) {
        planar = fmaxf(planar, fmaxf(fabsf(left[i] - interleaved[2 * i]), fabsf(right[i] - interleaved[2 * i + 1])));
        sixteen = fmaxf(sixteen, fmaxf(fabsf(pcm[2 * i] / 32768.0f - interleaved[2 * i]),
                                       fabsf(pcm[2 * i + 1] / 32768.0f - interleaved[2 * i + 1])));
    }
    CHECK(planar < 1e-6f);
    CHECK(sixteen < 1e-3f);
    free(interleaved), free(left), free(right), free(pcm);
    CUSpatialStereoDestroy(a), CUSpatialStereoDestroy(b), CUSpatialStereoDestroy(c);
}

static void TestRejectsBadRates(void) {
    CHECK(CUSpatialStereoCreate(0, 512, false) == NULL);
    CHECK(CUSpatialStereoCreate(NAN, 512, false) == NULL);
    CUSpatialStereoDestroy(NULL);
}

static void TestSettings(void) {
    const NSOperatingSystemVersion ios17 = {17, 5, 0}, ios18 = {18, 0, 0};
    NSDictionary *game = @{@"LSApplicationCategoryType" : @"public.app-category.racing-games"};
    CHECK(CUSpatialAudioModeFor(game, ios18) == CUSpatialAudioModeSystem);
    CHECK(CUSpatialAudioModeFor(game, ios17) == CUSpatialAudioModeNone);
    CHECK(CUSpatialAudioModeFor(@{@"LSApplicationCategoryType" : @"public.app-category.games"}, ios18) ==
          CUSpatialAudioModeSystem);
    CHECK(CUSpatialAudioModeFor(@{@"LSApplicationCategoryType" : @"public.app-category.books"}, ios18) ==
          CUSpatialAudioModeNone);
    CHECK(CUSpatialAudioModeFor(@{@"LSApplicationCategoryType" : @"public.app-category.gamesx"}, ios18) ==
          CUSpatialAudioModeNone);
    CHECK(CUSpatialAudioModeFor(nil, ios18) == CUSpatialAudioModeNone);
    NSMutableDictionary *bypass = [game mutableCopy];
    bypass[@"AVGameBypassSystemSpatialAudio"] = @YES;
    CHECK(CUSpatialAudioModeFor(bypass, ios18) == CUSpatialAudioModeApp);
    bypass[@"AVGameBypassSystemSpatialAudio"] = @NO;
    CHECK(CUSpatialAudioModeFor(bypass, ios18) == CUSpatialAudioModeSystem);
    bypass[@"AVGameBypassSystemSpatialAudio"] = @"YES";   // not a Boolean
    CHECK(CUSpatialAudioModeFor(bypass, ios18) == CUSpatialAudioModeSystem);

    NSString *suite = [NSString stringWithFormat:@"test.spatial.%d", getpid()];
    NSUserDefaults *defaults = [[NSUserDefaults alloc] initWithSuiteName:suite];
    CHECK(CUSpatialAudioEnabledIn(nil, defaults));
    CHECK(!CUSpatialAudioEnabledIn(@{@"CUSpatialAudioByDefault" : @NO}, defaults));
    [defaults setBool:NO forKey:CUSpatialAudioKey];
    CHECK(!CUSpatialAudioEnabledIn(nil, defaults));
    [defaults setBool:YES forKey:CUSpatialAudioKey];
    CHECK(CUSpatialAudioEnabledIn(@{@"CUSpatialAudioByDefault" : @NO}, defaults));
    [defaults setObject:@"on" forKey:CUSpatialAudioKey];   // not a Boolean: the default
    CHECK(CUSpatialAudioEnabledIn(nil, defaults));
    [defaults removePersistentDomainForName:suite];
}

int main(void) {
    @autoreleasepool {
        TestPassThroughWhileInactive();
        TestSpatializesWhileActive();
        TestFormatsAgree();
        TestRejectsBadRates();
        TestSettings();
    }
    if (failures) {
        fprintf(stderr, "spatial stereo: %d failure(s)\n", failures);
        return 1;
    }
    printf("spatial stereo: host tests passed\n");
    return 0;
}
