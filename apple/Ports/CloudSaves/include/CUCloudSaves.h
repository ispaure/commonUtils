// iCloud save sync for game ports: one CloudKit record in the player's
// private database holds a snapshot of the synced save files. Each device
// remembers the digest of its last sync and compares it with its own and
// iCloud's to decide who changed (cu_save_choose); when both changed the
// player chooses, and the copy not chosen is kept as a backup.
//
// Typical use (main thread):
//   CUCloudSavesConfiguration *config = [CUCloudSavesConfiguration configurationWithSaveRoot:root layout:layout];
//   config.defaultsPrefix = @"MyGame";
//   [CUCloudSaves setupWithConfiguration:config];
//   launcher Play button:  [CUCloudSaves.shared beforePlayFrom:vc canRestore:!started proceed:^{ ... }];
//   launcher iCloud button: [CUCloudSaves.shared manageFrom:vc canRestore:!started];
//   launcher Erase button:  [CUCloudSaves.shared eraseSavesFrom:vc canErase:!started];
//   while playing:          CUCloudSavesUploadChanges(false) each frame or after saving;
//   leaving the foreground: CUCloudSavesUploadChanges(true).
#ifndef CU_CLOUD_SAVES_H
#define CU_CLOUD_SAVES_H

#include "CUPortsBase.h"
#include "CUSaveSnapshot.h"

CU_EXTERN_C_BEGIN
// Main thread. False before setup, or when the build cannot use the container.
CU_EXPORT bool CUCloudSavesAvailable(void);
// Main thread. Uploads changed saves when sync is on (at most once per
// uploadInterval; `background` skips the throttle and holds a background task).
CU_EXPORT void CUCloudSavesUploadChanges(bool background);
CU_EXTERN_C_END

#ifdef __OBJC__
#import <UIKit/UIKit.h>

NS_ASSUME_NONNULL_BEGIN

// Combines this device's saves and iCloud's when both changed since the last
// sync, instead of asking which to keep. `localDate` and `remoteDate` are when
// each copy last changed (nil when unknown). Return the combined files, or nil
// to ask as usual. Main thread.
typedef CUSaveFiles *_Nullable (^CUSaveMerge)(CUSaveFiles *local, NSDate *_Nullable localDate,
                                              CUSaveFiles *remote, NSDate *_Nullable remoteDate);

// The same, also given `base`: the copy both had when they last synced, so the
// game can tell what each side added from what it removed or spent on purpose.
// nil when there is none or it is not certain (a first sync, an emptied copy):
// then combine without losing anything either copy has.
typedef CUSaveFiles *_Nullable (^CUSaveMergeWithBase)(CUSaveFiles *local, NSDate *_Nullable localDate,
                                                      CUSaveFiles *remote, NSDate *_Nullable remoteDate,
                                                      CUSaveFiles *_Nullable base);

@interface CUCloudSavesConfiguration : NSObject
+ (instancetype)configurationWithSaveRoot:(NSURL *)root layout:(id<CUSaveLayout>)layout;

// CloudKit container. Default: the Info.plist string under
// containerInfoPlistKey, when it starts with "iCloud.". nil disables sync.
@property(nonatomic, copy, nullable) NSString *containerIdentifier;
@property(nonatomic, copy) NSString *containerInfoPlistKey;           // "CUCloudSavesContainer"
// Refuse the container when the embedded provisioning profile does not list
// it (CKContainer would raise). Store builds carry no embedded profile and
// are trusted. Default YES.
@property(nonatomic) BOOL verifiesProvisioningProfile;
// Offer sync in Simulator builds that carry no provisioning profile (their
// iCloud entitlement can't be checked). Default NO: unavailable there.
@property(nonatomic) BOOL availableInSimulator;

@property(nonatomic, copy) NSString *recordName;                      // "game-saves-v1"
@property(nonatomic, copy) NSString *recordType;                      // "GameSaves"

// NSUserDefaults keys: "<prefix>CloudSavesEnabled" (BOOL) and
// "<prefix>CloudSavesBaseline" ({account, digest}). Set the explicit keys to
// keep an existing app's names.
@property(nonatomic, copy) NSString *defaultsPrefix;                  // "CU"
@property(nonatomic, copy, nullable) NSString *enabledDefaultsKey;
@property(nonatomic, copy, nullable) NSString *baselineDefaultsKey;
@property(nonatomic, copy, nullable) NSString *errorDomain;           // "<prefix>CloudSaves"

@property(nonatomic, copy) NSURL *saveRoot;
@property(nonatomic, strong) id<CUSaveLayout> layout;
@property(nonatomic, strong) id<CUSaveArchiveCodec> codec;            // CUPlistSaveArchive
@property(nonatomic, strong) CUSaveInstallOptions *installOptions;
@property(nonatomic) NSUInteger maxArchiveBytes;                      // 128 MiB
// After an iCloud account change, sync stops until the player turns iCloud
// Saves on again from -manageFrom:. With a toggle the app cannot watch (a
// Settings bundle switch), set this instead: the next sync then compares the
// saves as a first sync would (a conflict asks, nothing is replaced unasked).
@property(nonatomic) BOOL followsAccountChanges;                      // NO

// Names in user-facing text: where the iCloud Saves button lives, and the
// temporary asset and background task names.
@property(nonatomic, copy) NSString *settingsLocationName;            // "Saves & Progression"
@property(nonatomic, copy) NSString *assetFilePrefix;                 // "Saves"
@property(nonatomic, copy) NSString *backgroundTaskName;              // "Sync saves"
// Strings go through NSLocalizedStringFromTableInBundle with the English
// text as key. nil table: Localizable.strings of `stringsBundle` (main bundle).
// A key the table lacks falls back to the module's own translations of the
// restore offer and Erase Saved Games (cs, de, es, fr, hu, it, pl, ru,
// zh-Hans, zh-Hant) in the app's language, else English: a game overrides the
// wording only if it wants to.
@property(nonatomic, copy, nullable) NSString *stringsTable;
@property(nonatomic, strong, nullable) NSBundle *stringsBundle;

// The manage prompt's description while sync is off (nil: "Sync saved games
// across devices signed in to the same iCloud account.").
@property(nonatomic, copy, nullable) NSString *enableDescription;
// The restore prompt's count line, a format with one %lu: how many synced
// files hold saves of their own (CUSaveLayout -hasSavesInFiles:, one path at
// a time; every file without it). Default "Saved games: %lu".
@property(nonatomic, copy) NSString *saveCountFormat;
// Offer iCloud's saves to an empty device before Play (default YES).
@property(nonatomic) BOOL offersRestore;

// "Start Fresh" and "Erase Saved Games" leave this hidden file in the save
// root, so an empty device stops offering iCloud's saves. Layouts never sync
// hidden files, and a reinstall or an outside wipe of the folder removes it,
// so the offer returns then. Default ".CUCloudSavesFreshStart".
@property(nonatomic, copy) NSString *freshStartMarkerName;
// Where "This Device and iCloud" keeps the record it replaces (recordName
// + "-previous" when nil). An empty device whose iCloud record holds no saves
// offers this one instead.
@property(nonatomic, copy, nullable) NSString *previousRecordName;
// Erase Saved Games resets the game to a fresh install: it removes everything
// under saveRoot, synced or not, keeping only the paths `keepsOnErase` accepts
// (relative to saveRoot, "/"-separated): the launcher's own settings files,
// when the launcher keeps any there. Default nil: keep nothing.
@property(nonatomic, copy, nullable) BOOL (^keepsOnErase)(NSString *path);
// Game data outside saveRoot that Erase Saved Games also removes (the game's
// own config files, for example). Default nil.
@property(nonatomic, copy, nullable) NSArray<NSURL *> *alsoErases;
// Simulator builds only (ignored on devices): keep the record in this folder
// instead of CloudKit, so UI tests can exercise the restore and erase flows
// in an unsigned build. Sync is then available in the Simulator.
@property(nonatomic, copy, nullable) NSURL *simulatedCloudDirectory;

@property(nonatomic) NSTimeInterval uploadInterval;                   // 10 s between change checks
// A background upload waits until every synced file has been unchanged this
// long (0: no wait), for games that rewrite a save in place (truncate, then
// write) so a snapshot never catches one half-written. The next check comes
// one second after the wait would end.
@property(nonatomic) NSTimeInterval settleInterval;
@property(nonatomic) NSTimeInterval retryDelay;                       // 30 s after a failed background sync
// Optional: for games whose saves can be combined (lists of results, settings
// where the newest wins). The combined copy is installed here (the previous
// one kept as "Previous sync") and uploaded. nil (default): the player chooses.
// Used only when the sync may restore (`canRestore`); otherwise it asks.
@property(nonatomic, copy, nullable) CUSaveMerge merge;
// Optional, instead of `merge`: the last synced copy is then kept in the
// backups folder ("Last sync.plist") and passed as the base.
@property(nonatomic, copy, nullable) CUSaveMergeWithBase mergeWithBase;
// Optional: for games that read their saves again whenever told to, so a sync
// can install while they run (-syncQuietlyFrom:, and uploads that find a newer
// iCloud copy). `savesInstalled` runs right after a sync replaced the files,
// before anything else on the main thread: read them again there.
// `savesWillBeRead` runs before a sync reads them: write what is only in
// memory. What the player does during the sync is combined too, so set one of
// the merge blocks with it. Main thread.
@property(nonatomic, copy, nullable) void (^savesInstalled)(void);
@property(nonatomic, copy, nullable) void (^savesWillBeRead)(void);
@property(nonatomic, copy, nullable) void (^log)(NSString *message);  // default NSLog
@end

@interface CUCloudSaves : NSObject
// The instance made by setupWithConfiguration:, nil before.
@property(class, nonatomic, readonly, nullable) CUCloudSaves *shared;
+ (instancetype)setupWithConfiguration:(CUCloudSavesConfiguration *)configuration;
- (instancetype)initWithConfiguration:(CUCloudSavesConfiguration *)configuration NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;

@property(nonatomic, readonly) CUCloudSavesConfiguration *configuration;
// The build can sync: a container is configured and the signature allows it.
@property(nonatomic, readonly) BOOL availableInBuild;
// The player turned sync on for this device.
@property(nonatomic, readonly) BOOL enabled;
// A sync is in progress.
@property(nonatomic, readonly) BOOL busy;

// The "iCloud Saves" button: turn sync on or off, or sync now; Restore Erased
// Saves while iCloud keeps a copy that "This Device and iCloud" erased (as last
// seen by a sync here). `canRestore` is NO once the game has read its saves
// (a download then waits for the next launch).
- (void)manageFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore;
// Before the game starts: sync, then call `proceed` (also after "Play Offline").
// Call it on every Play, whether sync is on or off: with nothing to do it
// calls `proceed` at once. When this device holds no saves and iCloud does,
// it first offers them (`offersRestore`), whether sync is on or off: Restore (installs them and turns sync on) or
// Start Fresh (leaves the fresh-start marker; sync stays off here). No offer
// without an account, offline, in a build not signed for the container, after
// a fresh start or erase on this device, or when `canRestore` is NO.
- (void)beforePlayFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore proceed:(void (^)(void))proceed;
// The same sync, in the background while the game runs, for games that set
// `savesInstalled`: no progress and no error messages (a failure is logged and
// tried again). It only asks what a sync can't decide: the restore offer of an
// empty device, an erase on another device, two copies the game can't combine;
// and only if `presenter` shows nothing else then, otherwise the next sync asks.
- (void)syncQuietlyFrom:(nullable UIViewController *)presenter;
// Sync stopped until the player looks at it (-manageFrom:, Sync Now): the
// iCloud account changed, or a question went unanswered.
@property(nonatomic, readonly) BOOL needsReview;
// The "Erase Saved Games" button: confirms (then, with iCloud in the build,
// asks whether iCloud's copy goes too), then resets the game's data on
// this device to a fresh install (saves and the game's own settings; see
// `keepsOnErase`, `alsoErases`), keeps what it removed as a dated "Erased"
// backup and leaves the fresh-start marker. "This Device Only" (first, the
// safe choice) turns sync off here and keeps the iCloud copy; "This Device and
// iCloud" first publishes an erased record, keeping the replaced one as the
// erased copy (`previousRecordName`). Another device that still has saves asks
// before following an erase (erase there too, or keep its saves and publish
// them); one without saves takes it. The erased copy is never offered on its
// own: the iCloud Saves menu (-manageFrom:) shows Restore Erased Saves while
// it is there. `canErase` is NO once the game has read its saves (erasing then
// waits for the next launch).
- (void)eraseSavesFrom:(UIViewController *)presenter canErase:(BOOL)canErase;
// The same, erasing only until -beforePlayFrom: has let the game start
// (CULauncher's Saves & Progression page uses this one).
- (void)eraseSavesFrom:(UIViewController *)presenter;
// "Erase Saved Games", localized.
@property(nonatomic, readonly) NSString *eraseSavedGamesTitle;
// -beforePlayFrom: called `proceed`: the game may have read its saves.
@property(nonatomic, readonly) BOOL playStarted;
// The device holds no saves of its own (missing root included).
- (BOOL)deviceHasNoSaves;
// A fresh start or an erase on this device left its marker in the save root.
@property(nonatomic, readonly) BOOL freshStartChosen;
// Simulator UI tests: writes `files` as the iCloud record when the simulated
// store holds none. NO elsewhere, or when a record exists.
- (BOOL)seedSimulatedRecordWithFiles:(CUSaveFiles *)files device:(NSString *)device savedAt:(NSDate *)savedAt;
// Simulator only: replaces the simulated sync record with one erased on `device` now, as "This Device and
// iCloud" there would publish it; with `newGame`, the game `device` published after that erase (NO on a device
// or without simulatedCloudDirectory).
- (BOOL)seedSimulatedErasedRecordFromDevice:(NSString *)device newGame:(nullable CUSaveFiles *)newGame;
// While playing: upload changed saves.
- (void)uploadChangesInBackground:(BOOL)background;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
