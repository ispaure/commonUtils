// Spatial audio for the game ports (apple/Ports/Ports.md, "Audio", rule 4).
//
// From iOS 18, iOS itself adds spatial audio to a game's output with
// compatible AirPods: the stereo mix plays from virtual speakers in front of
// the player, with some room reverb. iOS treats an app as a game when it
// declares a games category (LSApplicationCategoryType public.app-category.games
// or a *-games subcategory). The player turns it off or on per app in Control
// Center (touch and hold the volume control, then Spatial Audio); iOS
// remembers the choice for the app. No API lets an app change that choice at
// run time. An app opts out for good only with the Info.plist key
// AVGameBypassSystemSpatialAudio, which also removes the Control Center
// toggle.
//
// That gives a port two ways to play spatially:
//
// - CUSpatialAudioModeSystem: the app declares a games category and does not
//   set AVGameBypassSystemSpatialAudio. iOS spatializes; CULauncher's Sound
//   section explains where the switch is. Nothing to compile.
// - CUSpatialAudioModeApp: the app sets AVGameBypassSystemSpatialAudio and
//   renders spatial audio itself with the Audio module's CUSpatialStereo
//   (apple/Ports/Audio), which can follow the player's head with the
//   com.apple.developer.coremotion.head-pose entitlement. CULauncher then
//   shows "Spatial audio" (CUSpatialAudioKey, on unless the Info.plist sets
//   CUSpatialAudioByDefault to false) in the Sound section, and posts
//   CUSpatialAudioDidChangeNotification when it changes.
//
// Header-only, Objective-C. The Foundation part compiles on every Apple
// platform (host tests); the AVAudioSession part is iOS only.
#ifndef CU_SPATIAL_AUDIO_H
#define CU_SPATIAL_AUDIO_H

#ifdef __OBJC__
#import <Foundation/Foundation.h>
#include <TargetConditionals.h>
#if TARGET_OS_IPHONE
#import <AVFAudio/AVFAudio.h>
#endif

NS_ASSUME_NONNULL_BEGIN

#define CUSpatialAudioKey @"CUSpatialAudio"
#define CUSpatialAudioDefaultInfoKey @"CUSpatialAudioByDefault"
#define CUSpatialAudioBypassInfoKey @"AVGameBypassSystemSpatialAudio"
// Posted (object nil) after CULauncher saves a new "Spatial audio" choice.
#define CUSpatialAudioDidChangeNotification @"CUSpatialAudioDidChange"

typedef NS_ENUM(NSInteger, CUSpatialAudioMode) {
    CUSpatialAudioModeNone,     // not a game to iOS, or before iOS 18: plain stereo
    CUSpatialAudioModeSystem,   // iOS adds spatial audio; Control Center switches it
    CUSpatialAudioModeApp,      // the app renders it (CUSpatialStereo); the launcher switches it
};

// Whether an LSApplicationCategoryType value is a games category.
static inline BOOL CUSpatialAudioCategoryIsGame(id _Nullable category) {
    if (![category isKindOfClass:NSString.class]) return NO;
    NSString *value = category;
    return [value isEqualToString:@"public.app-category.games"] ||
        ([value hasPrefix:@"public.app-category."] && [value hasSuffix:@"-games"]);
}

static inline BOOL CUSpatialAudioInfoBool(NSDictionary *_Nullable info, NSString *key, BOOL fallback) {
    id value = info[key];
    return [value isKindOfClass:NSNumber.class] ? [value boolValue] : fallback;
}

// Who spatializes for an app with Info.plist `info` on `os`.
static inline CUSpatialAudioMode CUSpatialAudioModeFor(NSDictionary *_Nullable info, NSOperatingSystemVersion os) {
    if (CUSpatialAudioInfoBool(info, CUSpatialAudioBypassInfoKey, NO)) return CUSpatialAudioModeApp;
    if (os.majorVersion >= 18 && CUSpatialAudioCategoryIsGame(info[@"LSApplicationCategoryType"]))
        return CUSpatialAudioModeSystem;
    return CUSpatialAudioModeNone;
}

static inline CUSpatialAudioMode CUSpatialAudioCurrentMode(void) {
    return CUSpatialAudioModeFor(NSBundle.mainBundle.infoDictionary, NSProcessInfo.processInfo.operatingSystemVersion);
}

// The player's "Spatial audio" choice (CUSpatialAudioModeApp), or the app's
// default (Info.plist CUSpatialAudioByDefault, YES when absent).
static inline BOOL CUSpatialAudioEnabledIn(NSDictionary *_Nullable info, NSUserDefaults *defaults) {
    id value = [defaults objectForKey:CUSpatialAudioKey];
    return [value isKindOfClass:NSNumber.class] ? [value boolValue]
                                                : CUSpatialAudioInfoBool(info, CUSpatialAudioDefaultInfoKey, YES);
}

static inline BOOL CUSpatialAudioEnabled(void) {
    return CUSpatialAudioEnabledIn(NSBundle.mainBundle.infoDictionary, NSUserDefaults.standardUserDefaults);
}

#if TARGET_OS_IPHONE
// Whether the session's current output is stereo headphones: the headphone port or
// Bluetooth (A2DP or LE). Not the Bluetooth headset profile (HFP), which is
// mono while a microphone is in use.
static inline BOOL CUSpatialAudioRouteIsHeadphones(void) {
    for (AVAudioSessionPortDescription *port in AVAudioSession.sharedInstance.currentRoute.outputs)
        if ([port.portType isEqualToString:AVAudioSessionPortHeadphones] ||
            [port.portType isEqualToString:AVAudioSessionPortBluetoothA2DP] ||
            [port.portType isEqualToString:AVAudioSessionPortBluetoothLE])
            return YES;
    return NO;
}

// One line for the diagnostics journal (CUDiagRecord("%s", ….UTF8String)):
// who spatializes, the player's choice, the output and whether iOS reports
// spatial audio on it, and the session's category, mode and channels.
static inline NSString *CUSpatialAudioDescription(void) {
    AVAudioSession *session = AVAudioSession.sharedInstance;
    NSMutableArray<NSString *> *outputs = [NSMutableArray array];
    for (AVAudioSessionPortDescription *port in session.currentRoute.outputs)
        [outputs addObject:[NSString stringWithFormat:@"%@%@", port.portType,
                                     port.spatialAudioEnabled ? @" (spatial)" : @""]];
    static NSString *const modes[] = {@"none", @"system", @"app"};
    CUSpatialAudioMode mode = CUSpatialAudioCurrentMode();
    return [NSString stringWithFormat:@"spatial audio: %@%@, output %@, category %@, mode %@, %ld channels",
            modes[mode], mode == CUSpatialAudioModeApp ? (CUSpatialAudioEnabled() ? @" on" : @" off") : @"",
            outputs.count ? [outputs componentsJoinedByString:@" + "] : @"none", session.category, session.mode,
            (long)session.outputNumberOfChannels];
}
#endif

NS_ASSUME_NONNULL_END
#endif  // __OBJC__
#endif  // CU_SPATIAL_AUDIO_H
