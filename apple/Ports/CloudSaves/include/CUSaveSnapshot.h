// Save snapshots for CUCloudSaves: what is synced, how it is digested and
// archived, and how a downloaded copy is installed. Everything here is pure
// Foundation plus one plain C function, so it runs in host tests on macOS.
#ifndef CU_SAVE_SNAPSHOT_H
#define CU_SAVE_SNAPSHOT_H

#include "CUPortsBase.h"

CU_EXTERN_C_BEGIN

// What to do after comparing this device's digest (`local`), iCloud's
// (`remote`, NULL when there is no record yet) and the digest both had at
// this device's last sync (`base`, NULL when it never synced). `has_local`
// is false when this device holds no saves at all. An empty device never
// deletes the iCloud copy: it downloads, or asks.
typedef enum {
    CU_SAVE_ACTION_CURRENT = 0,   // nothing to do
    CU_SAVE_ACTION_UPLOAD,        // this device's copy goes to iCloud
    CU_SAVE_ACTION_DOWNLOAD,      // iCloud's copy replaces this device's
    CU_SAVE_ACTION_CHOOSE         // both changed since the last sync: ask
} CUSaveAction;

CU_EXPORT CUSaveAction cu_save_choose(const char *CU_NULLABLE local, bool has_local,
                                        const char *CU_NULLABLE remote, const char *CU_NULLABLE base);

// Whether an empty device offers the iCloud record before Play, whatever the
// sync switch says: not when this device holds saves (`has_local`), the player
// chose to start fresh or erased here (`fresh_start`, the marker in the save
// root), a restore can no longer install (`can_restore`), or the record holds
// no saves or is an erase ("This Device and iCloud" on some device). The copy
// an erase replaced is never offered: only the iCloud Saves menu brings it back.
typedef enum {
    CU_SAVE_OFFER_NONE = 0,
    CU_SAVE_OFFER_RECORD          // the sync record
} CUSaveOffer;

CU_EXPORT CUSaveOffer cu_save_offer(bool has_local, bool fresh_start, bool can_restore, bool record_has_saves,
                                    bool record_erased);

// One sync's whole decision, cu_save_choose included. Erases come first: the
// record carries the date of its last erase ("This Device and iCloud" on some
// device, `erased_at`, copied forward by every later upload) and each device
// remembers the one it last synced with (`seen_erased_at`; 0: none). An erase
// this device has not seen, whether the record is the erased copy or a new
// game started after it, is never followed silently: a device with saves
// asks (ASK_ERASE); one without saves takes the record (TAKE_ERASE). Once it
// has seen it, a device without saves that changed since publishes its copy
// still marked erased (REPUBLISH_ERASE), so devices with saves keep asking.
// Then cu_save_choose; a choice becomes MERGE only when the game combines
// copies (`merges`) and the record is no erase, so an erase never reaches the
// merge.
typedef struct {
    const char *CU_NULLABLE local;      // this device's digest
    const char *CU_NULLABLE remote;     // iCloud's (NULL: no record)
    const char *CU_NULLABLE base;       // the last synced one
    bool has_local;                     // this device holds saves
    bool record_is_erase;               // the record is an erase's copy (its digest is marked)
    double erased_at;                   // the record's last erase, seconds since 1970 (0: none)
    double seen_erased_at;              // the erase this device last synced with (0: none)
    bool merges;                        // the game combines copies, and the sync may install
} CUSaveSyncState;

typedef enum {
    CU_SAVE_STEP_CURRENT = 0,     // nothing to move: remember this copy
    CU_SAVE_STEP_UPLOAD,
    CU_SAVE_STEP_DOWNLOAD,
    CU_SAVE_STEP_CHOOSE,          // ask which copy to keep
    CU_SAVE_STEP_MERGE,           // combine both copies (config.merge)
    CU_SAVE_STEP_TAKE_ERASE,      // install the record (no saves here to lose)
    CU_SAVE_STEP_ASK_ERASE,       // ask: follow the erase, or keep this device's saves
    CU_SAVE_STEP_REPUBLISH_ERASE  // upload this device's copy, still marked erased
} CUSaveStep;

CU_EXPORT CUSaveStep cu_save_step(CUSaveSyncState state);

// What this device's saves and iCloud's last had in common, when an earlier
// upload ended without an answer (`uploading`, its digest; NULL when none did).
typedef enum {
    CU_SAVE_BASE_LAST_SYNC = 0,   // the last sync, as usual: that upload never arrived
    CU_SAVE_BASE_UPLOAD,          // the upload arrived: iCloud holds exactly it
    CU_SAVE_BASE_UNKNOWN          // iCloud changed since, with or without it
} CUSaveBase;

CU_EXPORT CUSaveBase cu_save_base(const char *CU_NULLABLE remote, const char *CU_NULLABLE base,
                                  const char *CU_NULLABLE uploading);

// Whether a build may open its CloudKit container. A provisioning profile
// decides when one is embedded (it must list the container); without one, a
// device build is an App Store or TestFlight install whose entitlements are
// the declared ones, but a Simulator build is unsigned or ad-hoc signed and
// CKContainer would raise: refused unless the app allows the Simulator.
CU_EXPORT bool cu_cloud_saves_signing_allows(bool simulator, bool simulator_allowed, bool has_profile,
                                             bool profile_lists_container);
CU_EXTERN_C_END

#ifdef __OBJC__
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

// Relative path ('/'-separated, below the save root) to file contents.
typedef NSDictionary<NSString *, NSData *> CUSaveFiles;

// A version map is a cheap change marker: two equal maps mean the saves did
// not change. Each value is an array of NSNumbers whose element 1, when
// present, is the modification time in seconds since 1970 (used to show the
// save date in the conflict alert).
typedef NSDictionary<NSString *, NSArray<NSNumber *> *> CUSaveVersions;

// Which files of the save root are synced. Implement this for a game whose
// saves need structural rules, or use CUFileTreeSaveLayout.
@protocol CUSaveLayout <NSObject>
// The current version map; @{} when there are no saves (missing root
// included); nil with `error` on a read failure.
- (nullable CUSaveVersions *)versionsAtRoot:(NSURL *)root error:(NSError **)error;
// The synced files for `versions`, reading at most `limit` payload bytes.
// Fail (nil) when the saves changed meanwhile: compare versions after reading.
- (nullable CUSaveFiles *)captureAtRoot:(NSURL *)root versions:(CUSaveVersions *)versions
                                  limit:(NSUInteger)limit error:(NSError **)error;
// Whether a decoded archive may be installed: every path is one this
// layout syncs, and the set is structurally complete.
- (BOOL)acceptsFiles:(CUSaveFiles *)files;
// Whether one path belongs to the synced set (used to keep a device's
// unsynced files when CUSaveInstallOptions.preservesUnsyncedFiles is set).
- (BOOL)syncsPath:(NSString *)path;
@optional
// Extra directories (relative) that must exist once `path` is installed,
// such as a work folder the engine opens even when it is empty.
- (NSArray<NSString *> *)directoriesForPath:(NSString *)path;
// Whether captured `files` hold saves of their own. A device whose synced
// files are only shared settings (an options file) counts as empty, so it
// downloads iCloud's copy instead of offering it against another device's
// saves. Default (not implemented): any synced file counts.
- (BOOL)hasSavesInFiles:(CUSaveFiles *)files;
@end

// Every regular, non-hidden file below the root that `filter` accepts. The
// filter receives the path components relative to the root. Versions are
// keyed by relative path: [inode, mtime s, mtime ns, size].
@interface CUFileTreeSaveLayout : NSObject <CUSaveLayout>
- (instancetype)initWithFilter:(BOOL (^)(NSArray<NSString *> *components))filter NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;
// Descend into subfolders (default YES). With NO only the root's own files count.
@property(nonatomic) BOOL recursive;
// Which synced paths are saves of their own (-hasSavesInFiles:). nil (default): every synced path.
@property(nonatomic, copy, nullable) BOOL (^savesFilter)(NSArray<NSString *> *components);
@end

// Modification dates of synced files: relative path to date.
typedef NSDictionary<NSString *, NSDate *> CUSaveDates;

// Archive and digest format. The digest decides "same saves" across devices,
// so every device of one game must use the same codec.
@protocol CUSaveArchiveCodec <NSObject>
// 64 lowercase hexadecimal digits.
- (NSString *)digestOfFiles:(CUSaveFiles *)files;
- (BOOL)writeFiles:(CUSaveFiles *)files toURL:(NSURL *)url limit:(NSUInteger)limit error:(NSError **)error;
- (nullable CUSaveFiles *)readURL:(NSURL *)url limit:(NSUInteger)limit error:(NSError **)error;
@optional
// Formats that record each file's modification date (for games that list
// saves by file date). CUCloudSaves then archives the dates of
// the captured versions (CUSaveVersionDates) and gives downloaded files their
// recorded dates (CUSaveInstallFilesWithDates). Dates do not enter the digest.
- (BOOL)writeFiles:(CUSaveFiles *)files dates:(nullable CUSaveDates *)dates toURL:(NSURL *)url
             limit:(NSUInteger)limit error:(NSError **)error;
- (nullable CUSaveFiles *)readURL:(NSURL *)url limit:(NSUInteger)limit dates:(CUSaveDates *_Nullable *_Nullable)dates
                            error:(NSError **)error;
@end

// The default archive format: a binary property list mapping
// relative paths to data; SHA-256 over the sorted paths, each path and
// payload preceded by its big-endian 64-bit length.
@interface CUPlistSaveArchive : NSObject <CUSaveArchiveCodec>
@end

// Shared helpers for custom layouts.
CU_EXPORT BOOL CUSavePathComponentIsSafe(NSString *component);
// Splits and checks a relative path (no empty, hidden, '\\' or NUL parts).
CU_EXPORT NSArray<NSString *> *_Nullable CUSaveSafeComponents(NSString *path);
// Reads `candidates` (relative path → file URL) into `files`, refusing
// non-regular files, files the layout does not sync and more than `*remaining`
// bytes. Identical payloads are stored once and counted once.
CU_EXPORT BOOL CUSaveReadCandidates(NSDictionary<NSString *, NSURL *> *candidates, id<CUSaveLayout> layout,
                                    NSUInteger *remaining, NSMutableSet<NSData *> *payloads,
                                    NSMutableDictionary<NSString *, NSData *> *files, NSError **error);
// The error used for oversize or malformed snapshots.
CU_EXPORT BOOL CUSaveInvalidSnapshot(NSError **error);
// Newest element-1 timestamp in a version map, nil when empty.
CU_EXPORT NSDate *_Nullable CUSaveLatestDate(CUSaveVersions *versions);
// Each path's element-1 timestamp (whole seconds), for paths that have one.
CU_EXPORT CUSaveDates *CUSaveVersionDates(CUSaveVersions *versions);

typedef NS_ENUM(NSInteger, CUSaveInstall) {
    CUSaveInstallBackup,              // keep `files` as a dated "iCloud copy" backup; the live saves stay
    CUSaveInstallReplace,             // replace the live saves; the old ones become "Previous sync"
    CUSaveInstallReplaceWithBackup    // replace; the old ones are kept as a dated "This device" backup
};

@interface CUSaveInstallOptions : NSObject
// Where backups go. Default: a sibling of the root named "<root name> Backups".
@property(nonatomic, copy, nullable) NSURL *backupsDirectory;
// Keep this device's files that the layout does not sync (default NO: the
// whole root is replaced by the synced copy).
@property(nonatomic) BOOL preservesUnsyncedFiles;
// Backup folder names (dated ones get " yyyy-MM-dd HH.mm.ss" appended).
@property(nonatomic, copy) NSString *previousSyncName;   // "Previous sync"
@property(nonatomic, copy) NSString *deviceBackupPrefix; // "This device"
@property(nonatomic, copy) NSString *cloudBackupPrefix;  // "iCloud copy"
@property(nonatomic, copy) NSString *erasedBackupPrefix; // "Erased" (what Erase Saved Games removed)
@end

// How many of `files` hold saves of their own: paths the layout's
// -hasSavesInFiles: accepts one at a time (every path without it).
CU_EXPORT NSUInteger CUSaveCount(CUSaveFiles *files, id<CUSaveLayout> layout);

// The fresh-start marker: a hidden file `name` in `root` (layouts never sync
// hidden files). Writing creates the root when it is missing.
CU_EXPORT BOOL CUSaveFreshStartMarked(NSURL *root, NSString *name);
CU_EXPORT BOOL CUSaveMarkFreshStart(NSURL *root, NSString *name, NSError **error);
CU_EXPORT void CUSaveClearFreshStart(NSURL *root, NSString *name);

// Installs `files` under `root`. Replacing builds the new tree beside the
// root and swaps the two folders atomically, so an interruption leaves one
// complete set either way.
CU_EXPORT BOOL CUSaveInstallFiles(NSURL *root, CUSaveFiles *files, CUSaveInstall action, id<CUSaveLayout> layout,
                                  CUSaveInstallOptions *_Nullable options, NSError **error);
// The same, then gives each installed file its date in `dates` (paths without
// one keep the time of the install).
CU_EXPORT BOOL CUSaveInstallFilesWithDates(NSURL *root, CUSaveFiles *files, CUSaveDates *_Nullable dates,
                                           CUSaveInstall action, id<CUSaveLayout> layout,
                                           CUSaveInstallOptions *_Nullable options, NSError **error);
// Resets the game's data to a fresh install: everything under `root`, synced
// or not, except the paths `keeps` accepts (relative to `root`, "/"-separated;
// hidden files are never kept), and the files or folders `others` outside it.
// The root is swapped for the kept files in one step; what was erased becomes
// a dated "Erased" backup in the backups directory (`others` in its "Other
// files" folder). Then the fresh-start marker `marker` is left in `root`.
CU_EXPORT BOOL CUSaveEraseGameData(NSURL *root, BOOL (^_Nullable keeps)(NSString *path),
                                   NSArray<NSURL *> *_Nullable others, CUSaveInstallOptions *_Nullable options,
                                   NSString *marker, NSError **error);

NS_ASSUME_NONNULL_END
#endif

#endif
