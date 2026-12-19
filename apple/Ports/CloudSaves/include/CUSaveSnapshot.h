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
// Formats that record each file's modification date (games that list saves
// by file date, such as Portal 2). CUCloudSaves then archives the dates of
// the captured versions (CUSaveVersionDates) and gives downloaded files their
// recorded dates (CUSaveInstallFilesWithDates). Dates do not enter the digest.
- (BOOL)writeFiles:(CUSaveFiles *)files dates:(nullable CUSaveDates *)dates toURL:(NSURL *)url
             limit:(NSUInteger)limit error:(NSError **)error;
- (nullable CUSaveFiles *)readURL:(NSURL *)url limit:(NSUInteger)limit dates:(CUSaveDates *_Nullable *_Nullable)dates
                            error:(NSError **)error;
@end

// The format NOLF2 and FlatOut 2 publish: a binary property list mapping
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
@end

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

NS_ASSUME_NONNULL_END
#endif

#endif
