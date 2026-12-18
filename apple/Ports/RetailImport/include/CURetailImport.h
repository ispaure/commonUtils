// Verified import of a player's own game files into app storage.
//
// A folder the player picked in Files is checked against a manifest of
// SHA-256 digests (single files, and folders of loose files checked as a
// group), copied into a Pending folder inside a dedicated store, then
// published as Active with one atomic rename. An interrupted import leaves
// either the previous Active tree or the new one, never a mix; Pending is
// disposable. Progress and cancellation go through NSProgress.
//
// Objective-C only (Foundation); the header is includable from C and C++
// translation units, which see nothing. Guide: apple/Ports/RetailImport/RetailImport.md
#ifndef CU_RETAIL_IMPORT_H
#define CU_RETAIL_IMPORT_H

#include "CUPortsBase.h"

#ifdef __OBJC__
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

FOUNDATION_EXTERN CU_EXPORT NSErrorDomain const CURetailImportErrorDomain;
// The manifest-relative name the error is about (NSString), when there is one.
FOUNDATION_EXTERN CU_EXPORT NSErrorUserInfoKey const CURetailImportFileKey;

typedef NS_ERROR_ENUM(CURetailImportErrorDomain, CURetailImportError) {
    CURetailImportErrorSourceUnavailable = 1, // the picked folder can't be opened
    CURetailImportErrorManifestUnavailable = 2, // empty manifest, or an unsafe path in it
    CURetailImportErrorBusy = 3,              // another import holds the store
    CURetailImportErrorMissingFile = 4,       // missing, linked or not a regular file
    CURetailImportErrorMissingFolder = 5,     // a group folder is missing or linked
    CURetailImportErrorDuplicateFile = 6,     // two sources for one destination, ambiguous case, or a linked entry
    CURetailImportErrorMismatch = 7,          // a file's digest or size differs
    CURetailImportErrorIncompleteGroup = 8,   // a group folder has the wrong number of files
    CURetailImportErrorIncompatibleGroup = 9, // a group's combined digest differs
    CURetailImportErrorInsufficientSpace = 10,
    CURetailImportErrorIO = 11,               // POSIX error in NSUnderlyingErrorKey
    CURetailImportErrorCancelled = 12,
};

// One required file: its path relative to the picked folder and its digest.
@interface CURetailImportFile : NSObject
+ (instancetype)fileWithSourcePath:(NSString *)sourcePath sha256:(NSString *)sha256 size:(int64_t)size;
@property(nonatomic, readonly, copy) NSString *sourcePath;
@property(nonatomic, readonly, copy) NSString *sha256; // lower-case hex
@property(nonatomic, readonly) int64_t size;           // -1: not checked
@end

// Every file under `folder` (recursive) whose lower-cased extension is in
// `extensions` (".ltb"); exactly `count` of them, and the SHA-256 of
// "<destination>\0<file sha256 hex>\n" over them, sorted by destination
// (literal comparison), must equal `sha256`.
@interface CURetailImportGroup : NSObject
+ (instancetype)groupWithFolder:(NSString *)folder
                     extensions:(NSArray<NSString *> *)extensions
                          count:(NSUInteger)count
                         sha256:(NSString *)sha256;
@property(nonatomic, readonly, copy) NSString *folder;
@property(nonatomic, readonly, copy) NSSet<NSString *> *extensions;
@property(nonatomic, readonly) NSUInteger count;
@property(nonatomic, readonly, copy) NSString *sha256;
@end

@interface CURetailImportManifest : NSObject
// JSON: {"files": {"<path>": "<sha256>" | {"sha256": "...", "size": N}, ...},
//        "loose": {"<group>": {"extensions": [...], "count": N, "sha256": "..."}, ...}}
// Group folders are "<groupRoot>/<group>" ("Game" for NOLF2; "" for none).
// The exact bytes become the receipt (`contract`) of a verified import.
+ (nullable instancetype)manifestWithData:(NSData *)data
                                groupRoot:(NSString *)groupRoot
                                    error:(NSError *_Nullable *_Nullable)error;
// A manifest built in code; `contract` is what the receipt must contain.
- (instancetype)initWithFiles:(NSArray<CURetailImportFile *> *)files
                       groups:(NSArray<CURetailImportGroup *> *)groups
                     contract:(NSData *)contract NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;
@property(nonatomic, readonly, copy) NSArray<CURetailImportFile *> *files;
@property(nonatomic, readonly, copy) NSArray<CURetailImportGroup *> *groups;
@property(nonatomic, readonly, copy) NSData *contract;
@property(nonatomic, readonly) int64_t totalFileCount;  // files + every group's count
@property(nonatomic, readonly) int64_t knownByteCount;  // sum of file sizes; -1 unless every size is known and there are no groups
@end

// Per-port behaviour. Defaults reproduce NOLF2's import.
@interface CURetailImportOptions : NSObject <NSCopying>
// On-disk name for a source path (relative, "/"-separated). nil: unchanged.
// NOLF2 lower-cases everything under "Game/" and moves two seeds to "Defaults/".
@property(nonatomic, copy, nullable) NSString *_Nonnull (^destinationForSource)(NSString *sourcePath);
// Match source path components ignoring case (two matches are an error). NO.
@property(nonatomic) BOOL caseInsensitiveSourceNames;
// YES: hash the staged copy after writing it (what is on disk is what was
// verified). NO: hash while copying.
@property(nonatomic) BOOL verifiesStagedCopy;
@property(nonatomic) BOOL synchronizesFiles;           // fsync each copy and the receipt. NO.
@property(nonatomic) BOOL checksFreeSpace;             // when knownByteCount is known. YES.
// Progress units are bytes when knownByteCount is known; files otherwise. NO: files.
@property(nonatomic) BOOL progressCountsBytes;
@property(nonatomic) NSUInteger bufferSize;            // 256 KiB
// User-facing text for an error. nil: the strings table, then English
// defaults (RetailImport.md lists them). `file` may be nil; `posixError` is 0
// unless the error is IO or InsufficientSpace.
@property(nonatomic, copy, nullable) NSString *_Nonnull (^messageForError)(CURetailImportError code,
                                                                           NSString *_Nullable file, int posixError);
// progress.localizedAdditionalDescription while a file or group is checked.
// nil: "Copying and checking <name>" (localizable "CURetailImport.Progress").
@property(nonatomic, copy, nullable) NSString *_Nonnull (^progressDescription)(NSString *name);
@property(nonatomic, copy, nullable) NSString *stringsTable;   // nil: "Localizable"
@property(nonatomic, strong, nullable) NSBundle *stringsBundle; // nil: main bundle
@end

// A dedicated store: <URL>/<pendingName> while importing, <URL>/<activeName>
// once verified, with the files under <activeName>/<payloadName> and the
// receipt at <activeName>/<receiptName>. Only those two folders belong to
// the import; nothing else in the store is touched.
@interface CURetailStore : NSObject
- (instancetype)initWithURL:(NSURL *)URL NS_DESIGNATED_INITIALIZER;
- (instancetype)init NS_UNAVAILABLE;
// Library/Application Support/<name>.
+ (instancetype)storeInApplicationSupportNamed:(NSString *)name;
@property(nonatomic, readonly, copy) NSURL *URL;
@property(nonatomic, copy) NSString *pendingName;          // "Pending"
@property(nonatomic, copy) NSString *activeName;           // "Active"
@property(nonatomic, copy, nullable) NSString *payloadName; // "Retail"; nil: files directly in Active
@property(nonatomic, copy) NSString *receiptName;          // "contract.json"
@property(nonatomic) BOOL excludesFromBackup;              // YES: the player can import again
@property(nonatomic, readonly) NSURL *activeURL;
@property(nonatomic, readonly) NSURL *pendingURL;
@property(nonatomic, readonly) NSURL *payloadURL;          // where the game reads its files

// The Active receipt equals manifest.contract; with `checkSizes`, every
// manifest file of known size is also a regular file of that size.
- (BOOL)hasVerifiedImportForManifest:(CURetailImportManifest *)manifest
                             options:(nullable CURetailImportOptions *)options
                          checkSizes:(BOOL)checkSizes;
// Removes Pending unless an import holds the store (call at launch, off the main thread).
- (void)discardInterruptedImport;
// Synchronous. The caller holds coordinated, security-scoped read access to
// `source`. A previous verified import stays Active on any failure.
- (BOOL)importFromFolder:(NSURL *)source
                manifest:(CURetailImportManifest *)manifest
                 options:(nullable CURetailImportOptions *)options
                progress:(nullable NSProgress *)progress
                   error:(NSError *_Nullable *_Nullable)error;
// Background helper for a folder from UIDocumentPickerViewController: takes
// security-scoped access, coordinates reading (cancelling the progress
// cancels the coordinator), imports, and calls `completion` on the main queue.
- (void)importFromPickedFolder:(NSURL *)folder
                      manifest:(CURetailImportManifest *)manifest
                       options:(nullable CURetailImportOptions *)options
                      progress:(NSProgress *)progress
                    completion:(void (^)(BOOL imported, NSError *_Nullable error))completion;
@end

NS_ASSUME_NONNULL_END

#endif // __OBJC__
#endif
