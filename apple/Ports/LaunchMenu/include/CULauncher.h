// The launcher and settings framework shared by the game ports: a home
// screen (Play, Import Game Files, Settings, a category shortcut, About &
// Diagnostics, the input-connection line) and settings in fixed categories
// with the same names and order in every port, so players always know where
// to find an option. The app supplies the rows of each category (and any
// nested pages) through CULauncherBuilder, its palette, and callbacks.
//
// Layout follows the window: a category rail beside the detail page when
// the area is wide enough (or across the two panes of an open fold), a
// single column otherwise and always at accessibility text sizes; iOS 27.1
// occlusion regions and fold divisions are avoided. Navigation works with
// touch, a pointer, a hardware keyboard (arrows, Return, Escape) and a game
// controller (D-pad or left stick, A, B).
//
// Requires the Input module (CUMenuNavigation, CUInputDevices).
#ifndef CU_LAUNCHER_H
#define CU_LAUNCHER_H

#include "CUPortsBase.h"
#include "CULaunchLayout.h"

#ifdef __OBJC__
#import <UIKit/UIKit.h>

@class GCExtendedGamepad;

NS_ASSUME_NONNULL_BEGIN

// The standard categories, in display order.
typedef NS_ENUM(NSInteger, CUSettingsCategory) {
    CUSettingsCategoryTouch,
    CUSettingsCategoryController,
    CUSettingsCategoryKeyboard,        // "Keyboard & mouse"
    CUSettingsCategoryDisplay,
    CUSettingsCategoryAccessibility,
    CUSettingsCategoryProgression,     // "Saves & Progression"
};
CU_EXPORT NSString *CUSettingsCategoryTitle(CUSettingsCategory category);
CU_EXPORT NSArray<NSNumber *> *CUSettingsAllCategories(void);

// Option values in NSUserDefaults. Keys are full defaults keys (the app's
// prefix included, e.g. "GameFrameRate"); `defaults` holds every option the
// launcher edits with its default value. `validator` returns whether a
// stored value is acceptable (type checking against the default happens
// first); an invalid value reads as its default.
@interface CUSettingsStore : NSObject
- (instancetype)initWithKeyPrefix:(NSString *)prefix defaults:(NSDictionary<NSString *, id> *)defaults;
@property(nonatomic, readonly, copy) NSString *keyPrefix;
@property(nonatomic, readonly, copy) NSDictionary<NSString *, id> *defaults;
@property(nonatomic, strong) NSUserDefaults *userDefaults;           // standardUserDefaults
@property(nonatomic, copy, nullable) BOOL (^validator)(NSString *key, id value);
// prefix + name.
- (NSString *)keyForName:(NSString *)name;
// The stored value when valid, else the default (`invalid` set to YES).
- (nullable id)valueForKey:(NSString *)key invalid:(BOOL *_Nullable)invalid;
- (BOOL)hasInvalidValues;
// Writes the keys of `draft` whose value differs from `saved`; returns whether any did.
- (BOOL)saveDraft:(NSDictionary<NSString *, id> *)draft comparedWith:(NSDictionary<NSString *, id> *_Nullable)saved;
@end

// Colors for one appearance (home or pause).
@interface CULauncherPalette : NSObject
@property(nonatomic, strong) UIColor *background;
@property(nonatomic) UIUserInterfaceStyle interfaceStyle;
@property(nonatomic, strong) UIColor *ink, *secondaryInk;
@property(nonatomic, strong) UIColor *surface;                       // sections, rows, the rail
@property(nonatomic) BOOL surfaceIsLight;
@property(nonatomic, strong) UIColor *primaryFill, *primaryInk;
@property(nonatomic) BOOL primaryFillIsLight;
@property(nonatomic, strong) UIColor *selectedFill, *selectedInk;    // the selected rail category
@property(nonatomic, strong) UIColor *outline;                       // button edges (drawn at .46 alpha)
@property(nonatomic, strong) UIColor *focusOnLight, *focusOnDark;    // focus ring over light/dark fills
@property(nonatomic, strong) UIColor *sectionHeading;
@end

@interface CULauncherStyle : NSObject
+ (instancetype)systemStyle;                                         // neutral system colors
@property(nonatomic, strong) CULauncherPalette *home, *pause;
@property(nonatomic, strong, nullable) UIFont *titleFont;            // home title, scaled for Dynamic Type
@property(nonatomic) CGFloat maximumContentWidth;                    // 780
@end

@class CULauncher;

// Builds the rows of a page. Rows go into the current section (or the page
// itself before the first section). Every control is focusable and keeps
// its accessibility identifier (the title by default) so focus survives a
// rebuild.
@interface CULauncherBuilder : NSObject
@property(nonatomic, readonly, weak) CULauncher *launcher;
@property(nonatomic, readonly) NSMutableDictionary<NSString *, id> *draft;
@property(nonatomic, readonly) BOOL pause;                           // quick settings over a paused game
@property(nonatomic, readonly) BOOL console;                         // rail + detail layout
@property(nonatomic, readonly) UIStackView *stack;                   // where rows go now

- (void)section:(NSString *)title;
// Cycles through `values` (titles shown as "Label · Value").
- (UIButton *)choice:(NSString *)label key:(NSString *)key values:(NSArray *)values titles:(NSArray<NSString *> *)titles;
// Off / On choice for a BOOL key.
- (UIButton *)toggle:(NSString *)label key:(NSString *)key;
// − and + buttons around "Label · value suffix"; `change` receives the clamped value.
- (void)stepper:(NSString *)label value:(double)value step:(double)step minimum:(double)minimum
        maximum:(double)maximum suffix:(NSString *)suffix change:(void (^)(CULauncher *launcher, double value))change;
// A stepper over a fraction key shown as a percentage (default 25–250 %, steps of 10).
- (void)sensitivity:(NSString *)label key:(NSString *)key;
- (void)sensitivity:(NSString *)label key:(NSString *)key minimum:(double)minimum maximum:(double)maximum step:(double)step;
- (UIButton *)button:(NSString *)title icon:(nullable NSString *)icon
              action:(void (^)(CULauncher *launcher, UIButton *button))action;
// A capsule button (not a row); `primary` uses the primary fill. Not added to the stack.
- (UIButton *)capsule:(NSString *)title icon:(nullable NSString *)icon primary:(BOOL)primary
               action:(void (^)(CULauncher *launcher, UIButton *button))action;
// Makes a custom control part of keyboard and controller focus order.
- (void)addFocusable:(UIButton *)button;
// A row that opens a nested page with its own Back.
- (UIButton *)page:(NSString *)title icon:(nullable NSString *)icon build:(void (^)(CULauncherBuilder *builder))build;
- (UILabel *)note:(NSString *)text;                                  // footnote
- (UILabel *)text:(NSString *)text style:(UIFontTextStyle)style;
- (UILabel *)heading:(NSString *)text;                               // large title
- (void)addView:(UIView *)view;
// The live line of keyboard, mouse and controller icons: solid when one is
// detected, struck out when not. VoiceOver reads the names.
- (UILabel *)inputStatus;
// Erase Saved Games (CloudSaves' confirm dialog: this device only, or this
// device and iCloud), when the app uses CUCloudSaves; nil otherwise or in
// pause settings. Saves & Progression adds it at the end of the page by
// itself: call this only to place it elsewhere on that page.
- (nullable UIButton *)eraseSavedGames;
@end

@protocol CULauncherDelegate <NSObject>
// The rows of one category page.
- (void)launcher:(CULauncher *)launcher buildCategory:(CUSettingsCategory)category builder:(CULauncherBuilder *)builder;
@optional
// Hide a category with nothing to show (default: shown).
- (BOOL)launcher:(CULauncher *)launcher showsCategory:(CUSettingsCategory)category;
// Show the shared "Play sound in silent mode" setting (CUAudioSession.h) in a
// Sound section at the end of "Display & Sound", which is then always shown
// (default: YES), followed by spatial audio (CUSpatialAudio.h: a note on the
// Control Center switch, or "Spatial audio" when the app renders it). Return NO
// only for an app that offers these choices elsewhere.
- (BOOL)launcherShowsSilentModeSetting:(CULauncher *)launcher;
// Show the shared "Save battery in Low Power Mode" setting (CUPowerSaving.h) in a
// Battery section of "Display & Sound", before Sound (default: NO). Return YES
// once the app caps its frame rate with CUPowerSavingFrameCap.
- (BOOL)launcherShowsPowerSavingSetting:(CULauncher *)launcher;
// The subtitle under a category in the single-column index.
- (nullable NSString *)launcher:(CULauncher *)launcher summaryForCategory:(CUSettingsCategory)category;
// Before each build of the home page (also when it returns from a pushed page
// or the import picker): update playReady, importAvailable, importMessage, homeNotices.
- (void)launcherWillShowHome:(CULauncher *)launcher;
// Extra home actions, after Play and Import.
- (void)launcher:(CULauncher *)launcher buildHomeActions:(CULauncherBuilder *)builder;
// After the draft is loaded from the store (add values stored elsewhere).
- (void)launcher:(CULauncher *)launcher didLoadDraft:(NSMutableDictionary<NSString *, id> *)draft;
// Save values stored elsewhere before the options; return whether something changed.
- (BOOL)launcher:(CULauncher *)launcher saveExtraSettings:(NSMutableDictionary<NSString *, id> *)draft;
// Each navigation frame (live previews), with the gamepad the frame samples,
// before its input is dispatched; also while a view controller is presented.
- (void)launcher:(CULauncher *)launcher navigationTick:(GCExtendedGamepad *_Nullable)gamepad;
// The navigation controller changed (rebuild per-controller rows). Not called
// while a view controller is presented.
- (void)launcher:(CULauncher *)launcher gamepadChanged:(GCExtendedGamepad *_Nullable)gamepad;
// A page is about to be replaced: release page-scoped state (previews, sensors).
- (void)launcherWillRebuild:(CULauncher *)launcher;
// Navigation started or stopped (scene activation): pause page sensors.
- (void)launcher:(CULauncher *)launcher navigationActive:(BOOL)active;
// After the launcher laid out its views (position custom previews).
- (void)launcherDidLayoutSubviews:(CULauncher *)launcher;
// Focus moved to `button`.
- (void)launcher:(CULauncher *)launcher didFocus:(nullable UIButton *)button;
@end

@interface CULauncher : UIViewController
- (instancetype)initWithStore:(CUSettingsStore *)store style:(CULauncherStyle *)style NS_DESIGNATED_INITIALIZER;
- (instancetype)initWithNibName:(nullable NSString *)nib bundle:(nullable NSBundle *)bundle NS_UNAVAILABLE;
- (instancetype)initWithCoder:(NSCoder *)coder NS_UNAVAILABLE;

@property(nonatomic, weak, nullable) id<CULauncherDelegate> delegate;
@property(nonatomic, readonly) CUSettingsStore *store;
@property(nonatomic, readonly) CULauncherStyle *style;
@property(nonatomic) CULauncherConsoleRule consoleRule;

// Home content.
@property(nonatomic, copy) NSString *gameTitle;
@property(nonatomic, strong, nullable) UIImage *coverImage;
// Art behind the home page, dimmed behind the settings and other pages, absent from
// pause settings and under Reduce Transparency. It fills the window past the safe area:
// the tall picture in a window taller than wide, the wide one otherwise, or whichever is
// set. Default: LauncherBackground.webp and LauncherBackgroundPortrait.webp in the main bundle.
@property(nonatomic, copy, nullable) NSURL *backgroundImage, *portraitBackgroundImage;
@property(nonatomic) BOOL playReady;                                 // YES
@property(nonatomic) BOOL requiresRelaunch;                          // Play disabled, relaunch note
@property(nonatomic) BOOL importAvailable;                           // show Import Game Files
@property(nonatomic, copy, nullable) NSString *importMessage;
@property(nonatomic, copy) NSArray<NSString *> *homeNotices;         // footnotes under the actions
// Categories with a home shortcut (default: Saves & Progression) and their icons.
@property(nonatomic, copy) NSArray<NSNumber *> *homeShortcuts;
@property(nonatomic, copy) NSDictionary<NSNumber *, NSString *> *shortcutIcons;
// Options left out of the pause quick settings (applied only at Play).
@property(nonatomic, copy) NSSet<NSString *> *launchOnlyKeys;

// Saves & Progression ends with Erase Saved Games when the app uses
// CUCloudSaves (default YES; erasing waits for the next launch once Play has
// started the game through -[CUCloudSaves beforePlayFrom:…]).
@property(nonatomic) BOOL offersEraseSavedGames;

// Strings go through this table (English keys).
@property(nonatomic, copy, nullable) NSString *stringsTable;
@property(nonatomic, strong, nullable) NSBundle *stringsBundle;
- (NSString *)text:(NSString *)english;

// Callbacks.
@property(nonatomic, copy, nullable) void (^play)(void);
@property(nonatomic, copy, nullable) void (^dismissSettings)(BOOL resumeGame);
@property(nonatomic, copy, nullable) void (^settingsChanged)(void);
// Import: the launcher picks a folder and shows progress; the handler
// imports (off the main thread as it likes) and calls completion on the
// main queue with the message to show ("Game files verified…").
@property(nonatomic, copy, nullable) void (^importFolder)(NSURL *folder, NSProgress *progress,
                                                          void (^completion)(NSString *message));
// About & Diagnostics.
@property(nonatomic, copy, nullable) NSString *buildDescription;
@property(nonatomic, copy, nullable) NSURL *_Nullable (^exportDiagnostics)(NSString *note);
@property(nonatomic, copy, nullable) void (^discardDiagnostics)(NSURL *report);

// State.
@property(nonatomic, readonly) BOOL fromPause;
@property(nonatomic, readonly) BOOL settingsVisible;
@property(nonatomic, readonly) CUSettingsCategory category;
// The single-column category index is showing (then `category` is not on screen).
@property(nonatomic, readonly) BOOL showingCategoryIndex;
@property(nonatomic, readonly, nullable) NSMutableDictionary<NSString *, id> *draft;
@property(nonatomic, readonly, nullable) GCExtendedGamepad *navigationGamepad;
@property(nonatomic, readonly, nullable) NSProgress *importProgress;
@property(nonatomic, readonly) UIScrollView *scrollView;
@property(nonatomic, readonly, weak, nullable) UIButton *focusedButton;
// The number of pushed pages above the home or settings page.
@property(nonatomic, readonly) NSUInteger pageDepth;
// The palette of the current appearance (home or pause).
@property(nonatomic, readonly) CULauncherPalette *palette;

// A wrapping label in the current palette, not added to any page (for
// custom rows). The text is shown as given.
- (UILabel *)label:(NSString *)text style:(UIFontTextStyle)style;

- (void)showHome;
- (void)showPauseSettings;
- (void)openSettingsAtCategory:(nullable NSNumber *)category;          // nil: the index (or first category)
- (void)showDiagnostics;
// Pushes a page (Back returns to the current one, focusing `returnFocus`).
// It opens on its first control, without scrolling.
- (void)pushPage:(NSString *)title returnFocus:(nullable NSString *)returnFocus
           build:(void (^)(CULauncherBuilder *builder))build;
// Like pushPage, opening on the control identified by `focus` (scrolled into
// view and announced to VoiceOver), with `backTitle` on the header's back
// button (nil: "Back"; its identifier stays "Back").
- (void)pushPage:(NSString *)title returnFocus:(nullable NSString *)returnFocus focus:(nullable NSString *)focus
       backTitle:(nullable NSString *)backTitle build:(void (^)(CULauncherBuilder *builder))build;
// Like pushPage, with hardware key presses offered to `presses` first (key
// capture). Return YES when handled. Escape still goes back unless handled.
- (void)pushCapturePage:(NSString *)title returnFocus:(nullable NSString *)returnFocus
                  build:(void (^)(CULauncherBuilder *builder))build
                presses:(BOOL (^)(NSSet<UIPress *> *presses, BOOL began))presses;
- (void)goBack;
// Leaves the top pushed page focusing `identifier` (nil: its returnFocus).
// Without a pushed page, the same as goBack.
- (void)goBackFocusing:(nullable NSString *)identifier;
// Saves the draft and rebuilds the current page, keeping `identifier`'s row
// where it was on screen.
- (void)refreshAt:(nullable NSString *)identifier;
- (void)saveSettings;
- (void)rebuildFocusing:(nullable NSString *)identifier;
- (void)focusNamed:(nullable NSString *)identifier;
- (void)setNavigationActive:(BOOL)active;
- (void)presentNotice:(NSString *)title message:(nullable NSString *)message;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
