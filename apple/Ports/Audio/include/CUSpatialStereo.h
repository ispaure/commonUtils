// Spatial audio rendered by the app: a game's final stereo mix played as two
// virtual speakers in front of the player on headphones, through Apple's
// AUSpatialMixer (an ambience bed with the stereo channel layout, rendered
// for headphones with the system HRTF, personalized when the player made a
// profile and the app has com.apple.developer.spatial-audio.profile-access).
// With head tracking (iOS 18, the com.apple.developer.coremotion.head-pose
// entitlement, compatible AirPods) the speakers stay in place as the player
// turns their head.
//
// For an app that sets AVGameBypassSystemSpatialAudio (CUSpatialAudio.h,
// CUSpatialAudioModeApp), so iOS does not spatialize the same mix twice.
// The player switches it with "Spatial audio" in the launcher's Sound section.
//
// Threads: create, follow and destroy on the main thread, with no render
// running; process on the audio thread, one call at a time. Processing
// allocates nothing, takes no lock and makes no Objective-C call. It is in
// place, for blocks of any length (longer ones go through in slices of
// `maximumFrames`). While inactive the samples are left untouched; turning it
// on or off fades between the two over 20 ms.
//
// C API, usable from C, C++, Objective-C and Objective-C++.
#ifndef CU_SPATIAL_STEREO_H
#define CU_SPATIAL_STEREO_H

#include "CUPortsBase.h"

CU_EXTERN_C_BEGIN

typedef struct CUSpatialStereo CUSpatialStereo;

// A renderer for stereo at `sampleRate` (Hz), `maximumFrames` per slice
// (4096 when 0). `headTracking` asks for head tracking: pass true only when
// the app has the head-pose entitlement. NULL when the spatial mixer cannot
// be set up (then play the mix as it is).
CU_EXPORT CUSpatialStereo *CU_NULLABLE CUSpatialStereoCreate(double sampleRate, uint32_t maximumFrames,
                                                              bool headTracking);
CU_EXPORT void CUSpatialStereoDestroy(CUSpatialStereo *CU_NULLABLE renderer);

// Spatializes (true) or passes the mix through (false). Any thread.
CU_EXPORT void CUSpatialStereoSetActive(CUSpatialStereo *CU_NONNULL renderer, bool active);
CU_EXPORT bool CUSpatialStereoIsActive(const CUSpatialStereo *CU_NONNULL renderer);
// Whether the mixer accepted head tracking (asked for, iOS 18 or macOS 12.3).
CU_EXPORT bool CUSpatialStereoHeadTracks(const CUSpatialStereo *CU_NONNULL renderer);
CU_EXPORT double CUSpatialStereoSampleRate(const CUSpatialStereo *CU_NONNULL renderer);

// iOS: keeps the renderer active while the player's "Spatial audio" is on
// (CUSpatialAudioEnabled) and the output is headphones, following route
// changes and CUSpatialAudioDidChangeNotification until destroyed. Elsewhere
// it does nothing. Main thread.
CU_EXPORT void CUSpatialStereoFollowSession(CUSpatialStereo *CU_NONNULL renderer);

// Audio thread, in place. Interleaved float (L R L R …), separate float
// channels, or interleaved signed 16-bit.
CU_EXPORT void CUSpatialStereoProcessInterleaved(CUSpatialStereo *CU_NONNULL renderer, float *CU_NONNULL samples,
                                                 uint32_t frames);
CU_EXPORT void CUSpatialStereoProcessPlanar(CUSpatialStereo *CU_NONNULL renderer, float *CU_NONNULL left,
                                            float *CU_NONNULL right, uint32_t frames);
CU_EXPORT void CUSpatialStereoProcessInt16(CUSpatialStereo *CU_NONNULL renderer, int16_t *CU_NONNULL samples,
                                           uint32_t frames);

CU_EXTERN_C_END

#endif
