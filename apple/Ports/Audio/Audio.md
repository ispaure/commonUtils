# Audio

For developers of the iOS game ports. After reading this you know who plays a
port's sound in spatial audio on AirPods (iOS, or the port), and you can make the
port render it itself: its stereo mix from two virtual speakers in front of the
player, which stay in place as they turn their head, switched by "Spatial audio" in
the launcher's Sound section.

The session rules every port follows (Ambient, the silent switch, other apps' music)
are in [Ports.md, "Audio"](../Ports.md#audio) and `LaunchMenu/include/CUAudioSession.h`.

## Who spatializes

From iOS 18, iOS adds spatial audio to a game's output by itself when the player
wears compatible AirPods: virtual speakers in front of the player, with some room
reverb. It is on by default; the player turns it off or on for each app in Control
Center (touch and hold the volume control, then Spatial Audio) and iOS remembers
the choice. iOS treats an app as a game when its Info.plist declares a games
category (`LSApplicationCategoryType` `public.app-category.games` or a `*-games`
subcategory, as `AppTemplate/Info.base.plist` does). No API lets the app change
the player's choice at run time; the Info.plist key `AVGameBypassSystemSpatialAudio`
turns the effect off for good and removes its Control Center toggle.

`LaunchMenu/include/CUSpatialAudio.h` (header-only) names the three cases:

| `CUSpatialAudioCurrentMode()` | When | Sound section shows |
| --- | --- | --- |
| `CUSpatialAudioModeSystem` | iOS 18 or later, a games category, no bypass key | a note on the Control Center switch |
| `CUSpatialAudioModeApp` | `AVGameBypassSystemSpatialAudio` is true | "Spatial audio" (`CUSpatialAudioKey`) and a note |
| `CUSpatialAudioModeNone` | another category, or iOS 16–17 | nothing |

A port needs nothing to get the system effect. It loses it when its session or
route cannot carry spatial audio: the Bluetooth headset profile (HFP, mono, used
while the AirPods microphone is on: `PlayAndRecord` with an input, or the voice
chat modes), or a route without spatial support. `CUSpatialAudioDescription()`
gives one line for the diagnostics journal (who spatializes, the player's choice,
the output port and whether iOS reports spatial audio on it, category, mode,
channels); record it at audio start and after route changes when sound on AirPods
is in question.

## The port's own renderer: CUSpatialStereo

`CUSpatialStereo.h` is a C API around Apple's `AUSpatialMixer`: the final stereo mix
is an ambience bed with the stereo channel layout, rendered for headphones with the
system HRTF (the player's personal profile when they made one and the app has the
`com.apple.developer.spatial-audio.profile-access` entitlement). With head tracking
(iOS 18, `com.apple.developer.coremotion.head-pose`, compatible AirPods) the
speakers stay in place as the player turns their head. Its switch is in the
launcher, and off gives plain stereo.

It processes in place on the audio thread, with no allocation, lock or
Objective-C call: interleaved float, separate float channels, or interleaved 16-bit,
blocks of any length. While inactive the samples are left untouched (no cost);
switching fades over 20 ms. It is active while the player's "Spatial audio" is on
and the output is stereo headphones (the headphone port, Bluetooth A2DP or LE), and
only when the app set `AVGameBypassSystemSpatialAudio`, so the same mix is never
spatialized twice.

### Adoption

1. Compile `apple/Ports/Audio/src/CUSpatialStereo.m` (ARC). Add
   `ports/Common/include`, `apple/Ports/LaunchMenu/include` (for `CUSpatialAudio.h`)
   and `apple/Ports/Audio/include`. Link `AudioToolbox` and `AVFAudio`.
2. Info.plist: `AVGameBypassSystemSpatialAudio` true. `CUSpatialAudioByDefault`
   false only if the port should start in plain stereo.
3. Entitlements (optional, both Boolean true; the App ID needs the capability):
   `com.apple.developer.coremotion.head-pose` for head tracking,
   `com.apple.developer.spatial-audio.profile-access` for the personal profile.
4. Where the audio output starts, at the rate of the mix the game hands to the
   output (not the hardware rate):

   ```c
   #include "CUSpatialStereo.h"
   static CUSpatialStereo *spatial;
   spatial = CUSpatialStereoCreate(mixRate, 4096, /* head-pose entitlement */ true);   // main thread
   if (spatial) CUSpatialStereoFollowSession(spatial);
   ```

   Create it again when the mix rate changes, and destroy it after the output stops.
5. At the end of the output callback, after the game's mix and before the samples
   leave:

   ```c
   if (spatial) CUSpatialStereoProcessInterleaved(spatial, samples, frames);   // or …Planar, …Int16
   ```

The launcher shows the switch by itself in `CUSpatialAudioModeApp`. Translated
ports add "Spatial audio", its note and the system note (both in
`CULauncher.m`, `buildSoundSection`) to their strings table.

## Verification

`tests/run_tests.sh <out>` compiles the module for iOS device and Simulator with
warnings as errors, includes the header from C, C++, Objective-C and
Objective-C++, and runs the host tests on macOS with ASan and UBSan: the real
`AUSpatialMixer` rendered offline (untouched while inactive, a left-only tone
reaching both ears with the left one louder, energy kept, a click-free fade back to
the exact input, the three sample formats agreeing, slices longer than the maximum)
and the settings in `CUSpatialAudio.h`. How it sounds, head tracking, the personal
profile and the Control Center switch need AirPods on a device.
