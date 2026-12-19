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
@property(nonatomic, copy, nullable) NSString *stringsTable;
@property(nonatomic, strong, nullable) NSBundle *stringsBundle;

// The manage prompt's description while sync is off (nil: "Sync saved games
// across devices signed in to the same iCloud account.").
@property(nonatomic, copy, nullable) NSString *enableDescription;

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

// The "iCloud Saves" button: turn sync on or off, or sync now. `canRestore`
// is NO once the game has read its saves (a download then waits for the
// next launch).
- (void)manageFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore;
// Before the game starts: sync, then call `proceed` (also after "Play Offline").
- (void)beforePlayFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore proceed:(void (^)(void))proceed;
// While playing: upload changed saves.
- (void)uploadChangesInBackground:(BOOL)background;
@end

NS_ASSUME_NONNULL_END
#endif

#endif
