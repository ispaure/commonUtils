// The game ports' audio standard (apple/Ports/Ports.md, "Audio"):
//
// - Ambient by default: the Ring/Silent switch (or Silent mode on the Action
//   button) mutes the game, and the player's own music or podcast keeps
//   playing alongside it. A game never stops the player's audio by starting.
// - While another app's audio plays (secondaryAudioShouldBeSilencedHint),
//   the game silences its own music and keeps its sound effects.
// - "Play sound in silent mode" (CUAudioPlaysInSilentModeKey, a Bool in the
//   standard user defaults) switches to Playback mixed with other audio, so
//   the switch no longer mutes the game. It is off unless the app's
//   Info.plist sets CUAudioPlaysInSilentModeByDefault to true. CULauncher
//   shows it on the "Display & Sound" page of every port.
//
// Header-only, so a port adds no source file. Objective-C (and
// Objective-C++) only: a C engine calls it from its .m/.mm glue.
//
// SDL ports: SDL sets the category itself whenever it opens audio, from
// SDL_HINT_AUDIO_CATEGORY. Set that hint from CUAudioSessionSDLCategoryHint()
// before SDL_Init(SDL_INIT_AUDIO) instead of calling CUAudioSessionApply.
// With no hint, SDL 2.30 plays with Playback mixed with other audio and
// ducks it (lowers the player's music while the game plays): that is what
// "Play sound in silent mode" gives in an SDL port.
#ifndef CU_AUDIO_SESSION_H
#define CU_AUDIO_SESSION_H

#ifdef __OBJC__
#import <AVFAudio/AVFAudio.h>
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

#define CUAudioPlaysInSilentModeKey @"CUAudioPlaysInSilentMode"
#define CUAudioPlaysInSilentModeDefaultInfoKey @"CUAudioPlaysInSilentModeByDefault"

// The app's default for "Play sound in silent mode": its Info.plist's
// CUAudioPlaysInSilentModeByDefault, or NO.
static inline BOOL CUAudioPlaysInSilentModeByDefault(void) {
    id value = [NSBundle.mainBundle objectForInfoDictionaryKey:CUAudioPlaysInSilentModeDefaultInfoKey];
    return [value isKindOfClass:NSNumber.class] && [value boolValue];
}

// The player's choice, or the app's default when they never chose.
static inline BOOL CUAudioPlaysInSilentMode(void) {
    id value = [NSUserDefaults.standardUserDefaults objectForKey:CUAudioPlaysInSilentModeKey];
    return [value isKindOfClass:NSNumber.class] ? [value boolValue] : CUAudioPlaysInSilentModeByDefault();
}

// Sets the session's category for the player's choice (Ambient, or Playback
// mixed with other audio) and, with `activate`, activates it. Call it before
// the game's audio starts and again after the choice changes; the category
// can change while audio plays.
static inline BOOL CUAudioSessionApply(BOOL activate, NSError *_Nullable *_Nullable error) {
    AVAudioSession *session = AVAudioSession.sharedInstance;
    BOOL ok = CUAudioPlaysInSilentMode()
        ? [session setCategory:AVAudioSessionCategoryPlayback mode:AVAudioSessionModeDefault
                       options:AVAudioSessionCategoryOptionMixWithOthers error:error]
        : [session setCategory:AVAudioSessionCategoryAmbient mode:AVAudioSessionModeDefault options:0 error:error];
    return ok && (!activate || [session setActive:YES error:error]);
}

// For SDL_HINT_AUDIO_CATEGORY: "AVAudioSessionCategoryAmbient" by default,
// NULL (leave the hint unset) when the game plays in silent mode.
static inline const char *_Nullable CUAudioSessionSDLCategoryHint(void) {
    return CUAudioPlaysInSilentMode() ? NULL : "AVAudioSessionCategoryAmbient";
}

// Whether another app's audio is playing, so the game's music should be
// silent (its sound effects keep playing).
static inline BOOL CUAudioOtherAudioIsPlaying(void) {
    return AVAudioSession.sharedInstance.secondaryAudioShouldBeSilencedHint;
}

// Calls `change` on the main queue now and each time another app's audio
// starts or stops. Keep the returned observer for
// [NSNotificationCenter.defaultCenter removeObserver:] to stop.
static inline id CUAudioObserveOtherAudio(void (^change)(BOOL otherAudioPlaying)) {
    dispatch_async(dispatch_get_main_queue(), ^{ change(CUAudioOtherAudioIsPlaying()); });
    return [NSNotificationCenter.defaultCenter addObserverForName:AVAudioSessionSilenceSecondaryAudioHintNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
            NSNumber *type = note.userInfo[AVAudioSessionSilenceSecondaryAudioHintTypeKey];
            change(type ? type.unsignedIntegerValue == AVAudioSessionSilenceSecondaryAudioHintTypeBegin
                        : CUAudioOtherAudioIsPlaying());
        }];
}

// Posted (object nil) after CULauncher saves a new "Play sound in silent
// mode" choice and re-applies the category; SDL ports re-set their hint here.
#define CUAudioPlaysInSilentModeDidChangeNotification @"CUAudioPlaysInSilentModeDidChange"

NS_ASSUME_NONNULL_END
#endif  // __OBJC__
#endif  // CU_AUDIO_SESSION_H
