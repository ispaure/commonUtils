// Verified import of a player's own game files (include/CURetailImport.h).
#import "CURetailImport.h"
#import <CommonCrypto/CommonDigest.h>

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

NSErrorDomain const CURetailImportErrorDomain = @"CURetailImportErrorDomain";
NSErrorUserInfoKey const CURetailImportFileKey = @"CURetailImportFile";

#pragma mark - Helpers

static NSString *CUHex(const unsigned char *bytes, size_t length) {
    static const char digits[] = "0123456789abcdef";
    char text[2 * CC_SHA256_DIGEST_LENGTH + 1];
    if (length > CC_SHA256_DIGEST_LENGTH) length = CC_SHA256_DIGEST_LENGTH;
    for (size_t i = 0; i < length; ++i) {
        text[2 * i] = digits[bytes[i] >> 4];
        text[2 * i + 1] = digits[bytes[i] & 15];
    }
    text[2 * length] = 0;
    return @(text);
}

static NSString *CUFinish(CC_SHA256_CTX *digest) {
    unsigned char bytes[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(bytes, digest);
    return CUHex(bytes, sizeof(bytes));
}

static BOOL CUIsDigest(id value) {
    if (![value isKindOfClass:NSString.class] || [value length] != 64) return NO;
    return [value rangeOfCharacterFromSet:[NSCharacterSet characterSetWithCharactersInString:@"0123456789abcdef"]
                                              .invertedSet]
               .location == NSNotFound;
}

// A relative, "/"-separated path without empty, "." or ".." components.
static BOOL CUSafeRelativePath(NSString *path) {
    if (![path isKindOfClass:NSString.class] || !path.length || [path hasPrefix:@"/"] ||
        [path rangeOfString:@"\0"].location != NSNotFound)
        return NO;
    for (NSString *part in [path componentsSeparatedByString:@"/"])
        if (!part.length || [part isEqual:@"."] || [part isEqual:@".."]) return NO;
    return YES;
}

// A JSON integer (not a boolean or a fraction) of at least `minimum`.
static BOOL CUIsInteger(id value, long long minimum) {
    return [value isKindOfClass:NSNumber.class] && CFGetTypeID((__bridge CFTypeRef)value) == CFNumberGetTypeID() &&
           !CFNumberIsFloatType((__bridge CFNumberRef)value) && [value longLongValue] >= minimum;
}

static int CUClose(int fd) {
    return fd >= 0 ? close(fd) : 0;
}

#pragma mark - Manifest

@implementation CURetailImportFile
+ (instancetype)fileWithSourcePath:(NSString *)sourcePath sha256:(NSString *)sha256 size:(int64_t)size {
    CURetailImportFile *file = [self new];
    file->_sourcePath = [sourcePath copy];
    file->_sha256 = [sha256.lowercaseString copy];
    file->_size = size < 0 ? -1 : size;
    return file;
}
@end

@implementation CURetailImportGroup
+ (instancetype)groupWithFolder:(NSString *)folder
                     extensions:(NSArray<NSString *> *)extensions
                          count:(NSUInteger)count
                         sha256:(NSString *)sha256 {
    CURetailImportGroup *group = [self new];
    group->_folder = [folder copy];
    NSMutableSet *lower = [NSMutableSet set];
    for (NSString *extension in extensions) [lower addObject:extension.lowercaseString];
    group->_extensions = [lower copy];
    group->_count = count;
    group->_sha256 = [sha256.lowercaseString copy];
    return group;
}
@end

@implementation CURetailImportManifest

static NSError *CUManifestError(NSString *detail) {
    return [NSError errorWithDomain:CURetailImportErrorDomain code:CURetailImportErrorManifestUnavailable userInfo:@{
        NSLocalizedDescriptionKey : @"The build's game file manifest is unavailable.",
        NSLocalizedFailureReasonErrorKey : detail,
    }];
}

+ (instancetype)manifestWithData:(NSData *)data groupRoot:(NSString *)groupRoot error:(NSError **)error {
    NSError *issue = nil;
    id root = data.length ? [NSJSONSerialization JSONObjectWithData:data options:0 error:&issue] : nil;
    NSDictionary *files = [root isKindOfClass:NSDictionary.class] ? root[@"files"] : nil;
    NSDictionary *loose = [root isKindOfClass:NSDictionary.class] ? root[@"loose"] : nil;
    if (![root isKindOfClass:NSDictionary.class] || (files && ![files isKindOfClass:NSDictionary.class]) ||
        (loose && ![loose isKindOfClass:NSDictionary.class])) {
        if (error) *error = issue ?: CUManifestError(@"The manifest is not a JSON object with files and loose groups.");
        return nil;
    }
    if (groupRoot.length && !CUSafeRelativePath(groupRoot)) {
        if (error) *error = CUManifestError(@"Unsafe group root.");
        return nil;
    }
    NSMutableArray *entries = [NSMutableArray array];
    for (NSString *path in [files.allKeys sortedArrayUsingSelector:@selector(compare:)]) {
        id value = files[path];
        NSString *digest = [value isKindOfClass:NSDictionary.class] ? value[@"sha256"] : value;
        id size = [value isKindOfClass:NSDictionary.class] ? value[@"size"] : nil;
        BOOL sizeOK = !size || CUIsInteger(size, 0);
        if (!CUSafeRelativePath(path) || !CUIsDigest([digest isKindOfClass:NSString.class] ? digest.lowercaseString : nil) ||
            !sizeOK) {
            if (error) *error = CUManifestError([@"Invalid file entry: " stringByAppendingString:[path description]]);
            return nil;
        }
        [entries addObject:[CURetailImportFile fileWithSourcePath:path sha256:digest
                                                             size:size ? [size longLongValue] : -1]];
    }
    NSMutableArray *groups = [NSMutableArray array];
    for (NSString *name in [loose.allKeys sortedArrayUsingSelector:@selector(compare:)]) {
        NSDictionary *rule = loose[name];
        NSArray *extensions = [rule isKindOfClass:NSDictionary.class] ? rule[@"extensions"] : nil;
        NSNumber *count = [rule isKindOfClass:NSDictionary.class] ? rule[@"count"] : nil;
        NSString *digest = [rule isKindOfClass:NSDictionary.class] ? rule[@"sha256"] : nil;
        BOOL valid = CUSafeRelativePath(name) && [extensions isKindOfClass:NSArray.class] && extensions.count &&
                     CUIsInteger(count, 1) &&
                     CUIsDigest([digest isKindOfClass:NSString.class] ? digest.lowercaseString : nil);
        for (id extension in valid ? extensions : @[])
            if (![extension isKindOfClass:NSString.class] || ![extension hasPrefix:@"."] || [extension length] < 2)
                valid = NO;
        if (!valid) {
            if (error) *error = CUManifestError([@"Invalid loose group: " stringByAppendingString:[name description]]);
            return nil;
        }
        NSString *folder = groupRoot.length ? [groupRoot stringByAppendingPathComponent:name] : name;
        [groups addObject:[CURetailImportGroup groupWithFolder:folder extensions:extensions
                                                         count:count.unsignedIntegerValue sha256:digest]];
    }
    return [[self alloc] initWithFiles:entries groups:groups contract:data];
}

- (instancetype)initWithFiles:(NSArray<CURetailImportFile *> *)files
                       groups:(NSArray<CURetailImportGroup *> *)groups
                     contract:(NSData *)contract {
    if (!(self = [super init])) return nil;
    _files = [files copy] ?: @[];
    _groups = [groups copy] ?: @[];
    _contract = [contract copy] ?: [NSData data];
    int64_t count = (int64_t)_files.count, bytes = _groups.count ? -1 : 0;
    for (CURetailImportGroup *group in _groups) count += (int64_t)group.count;
    for (CURetailImportFile *file in _files) {
        if (bytes < 0) break;
        bytes = file.size < 0 ? -1 : bytes + file.size;
    }
    _totalFileCount = count;
    _knownByteCount = bytes;
    return self;
}
@end

#pragma mark - Options

@implementation CURetailImportOptions
- (instancetype)init {
    if ((self = [super init])) {
        _verifiesStagedCopy = YES;
        _checksFreeSpace = YES;
        _bufferSize = 256 * 1024;
    }
    return self;
}

- (id)copyWithZone:(NSZone *)zone {
    CURetailImportOptions *copy = [[CURetailImportOptions allocWithZone:zone] init];
    copy.destinationForSource = self.destinationForSource;
    copy.caseInsensitiveSourceNames = self.caseInsensitiveSourceNames;
    copy.verifiesStagedCopy = self.verifiesStagedCopy;
    copy.synchronizesFiles = self.synchronizesFiles;
    copy.checksFreeSpace = self.checksFreeSpace;
    copy.progressCountsBytes = self.progressCountsBytes;
    copy.bufferSize = self.bufferSize;
    copy.messageForError = self.messageForError;
    copy.progressDescription = self.progressDescription;
    copy.stringsTable = self.stringsTable;
    copy.stringsBundle = self.stringsBundle;
    return copy;
}

- (NSString *)localized:(NSString *)key value:(NSString *)value {
    return [(self.stringsBundle ?: NSBundle.mainBundle) localizedStringForKey:key value:value table:self.stringsTable];
}

- (NSString *)messageFor:(CURetailImportError)code file:(NSString *)file posix:(int)posix {
    if (self.messageForError) return self.messageForError(code, file, posix);
    NSString *name = file ?: [self localized:@"CURetailImport.GameFiles" value:@"the game files"];
    switch (code) {
    case CURetailImportErrorSourceUnavailable:
        return [self localized:@"CURetailImport.Error.SourceUnavailable"
                         value:@"Choose the folder that contains the game files."];
    case CURetailImportErrorManifestUnavailable:
        return [self localized:@"CURetailImport.Error.ManifestUnavailable"
                         value:@"The build's game file manifest is unavailable."];
    case CURetailImportErrorBusy:
        return [self localized:@"CURetailImport.Error.Busy" value:@"Game file storage is busy. Try importing again."];
    case CURetailImportErrorMissingFile:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.MissingFile"
                                                     value:@"Missing or unreadable game file: %@"], name];
    case CURetailImportErrorMissingFolder:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.MissingFolder"
                                                     value:@"Missing or linked game folder: %@"], name];
    case CURetailImportErrorDuplicateFile:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.DuplicateFile"
                                                     value:@"Duplicate or linked game file: %@"], name];
    case CURetailImportErrorMismatch:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.Mismatch"
                                                     value:@"This file does not match the supported game files: %@"],
                                          name];
    case CURetailImportErrorIncompleteGroup:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.IncompleteGroup"
                                                     value:@"Incomplete game files in %@"], name];
    case CURetailImportErrorIncompatibleGroup:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.IncompatibleGroup"
                                                     value:@"Incompatible game files in %@"], name];
    case CURetailImportErrorInsufficientSpace:
        return [self localized:@"CURetailImport.Error.InsufficientSpace"
                         value:@"There is insufficient space for the game files. Free some storage and try again."];
    case CURetailImportErrorIO:
        return [NSString stringWithFormat:[self localized:@"CURetailImport.Error.IO" value:@"Could not access %@ (%@)."],
                                          name, @(strerror(posix))];
    case CURetailImportErrorCancelled:
        return [self localized:@"CURetailImport.Error.Cancelled" value:@"Import cancelled."];
    }
    return [self localized:@"CURetailImport.Error.Cancelled" value:@"Import cancelled."];
}
@end

#pragma mark - Transaction

// One import run: options, progress, buffer and the first error.
@interface CURetailImportRun : NSObject
@property(nonatomic, strong) CURetailImportOptions *options;
@property(nonatomic, strong) NSProgress *progress;
@property(nonatomic, strong) NSMutableData *buffer;
@property(nonatomic, strong) NSError *error;
@property(nonatomic) BOOL countsBytes;
@end

@implementation CURetailImportRun
- (BOOL)fail:(CURetailImportError)code file:(NSString *)file posix:(int)posix {
    NSMutableDictionary *info = [NSMutableDictionary dictionary];
    info[NSLocalizedDescriptionKey] = [self.options messageFor:code file:file posix:posix];
    if (file) info[CURetailImportFileKey] = file;
    if (posix) info[NSUnderlyingErrorKey] = [NSError errorWithDomain:NSPOSIXErrorDomain code:posix userInfo:nil];
    self.error = [NSError errorWithDomain:CURetailImportErrorDomain code:code userInfo:info];
    return NO;
}

- (BOOL)disk:(int)code file:(NSString *)file {
    if (code == ENOSPC || code == EDQUOT) return [self fail:CURetailImportErrorInsufficientSpace file:file posix:code];
    return [self fail:CURetailImportErrorIO file:file posix:code ? code : EIO];
}

- (BOOL)proceed {
    return !self.progress.cancelled || [self fail:CURetailImportErrorCancelled file:nil posix:0];
}

- (void)describe:(NSString *)name {
    self.progress.localizedAdditionalDescription =
        self.options.progressDescription
            ? self.options.progressDescription(name)
            : [NSString stringWithFormat:[self.options localized:@"CURetailImport.Progress" value:@"Copying and checking %@"],
                                         name];
}

- (NSString *)destinationFor:(NSString *)source {
    NSString *destination = self.options.destinationForSource ? self.options.destinationForSource(source) : source;
    return CUSafeRelativePath(destination) ? destination : nil;
}

// The on-disk spelling of `path` under `root` when names are matched ignoring
// case; the path itself otherwise or when nothing matches (opening it then fails).
- (NSString *)resolve:(NSString *)path root:(int)root display:(NSString *)display {
    if (!self.options.caseInsensitiveSourceNames) return path;
    NSArray<NSString *> *parts = [path componentsSeparatedByString:@"/"];
    NSMutableArray<NSString *> *resolved = [NSMutableArray array];
    int directory = dup(root);
    for (NSUInteger index = 0; index < parts.count; ++index) {
        NSString *wanted = parts[index], *found = nil;
        int listing = directory >= 0 ? dup(directory) : -1;
        DIR *folder = listing >= 0 ? fdopendir(listing) : NULL;
        if (!folder) CUClose(listing);
        if (folder) {
            rewinddir(folder);
            for (struct dirent *entry; (entry = readdir(folder));) {
                NSString *name = [NSFileManager.defaultManager stringWithFileSystemRepresentation:entry->d_name
                                                                                           length:strlen(entry->d_name)];
                if ([name isEqual:@"."] || [name isEqual:@".."] ||
                    [name caseInsensitiveCompare:wanted] != NSOrderedSame)
                    continue;
                if (found) {
                    closedir(folder);
                    CUClose(directory);
                    [self fail:CURetailImportErrorDuplicateFile file:display posix:0];
                    return nil;
                }
                found = name;
            }
            closedir(folder);
        }
        [resolved addObject:found ?: wanted];
        if (index + 1 < parts.count) {
            int next = directory >= 0 ? openat(directory, (found ?: wanted).fileSystemRepresentation,
                                               O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
                                      : -1;
            CUClose(directory);
            directory = next;
        }
    }
    CUClose(directory);
    return [resolved componentsJoinedByString:@"/"];
}

// Copies `path` (relative to `root`) to `destination` and returns its SHA-256.
- (NSString *)copy:(NSString *)path root:(int)root display:(NSString *)display to:(NSURL *)destination
              size:(int64_t)expected {
    // O_NOFOLLOW_ANY checks every component relative to the picked folder, also during a
    // provider rename. O_NONBLOCK rejects special files without hanging.
    int input = openat(root, path.fileSystemRepresentation, O_RDONLY | O_NOFOLLOW_ANY | O_NONBLOCK | O_CLOEXEC);
    struct stat info;
    if (input < 0 || fstat(input, &info) != 0 || !S_ISREG(info.st_mode)) {
        CUClose(input);
        [self fail:CURetailImportErrorMissingFile file:display posix:0];
        return nil;
    }
    if (expected >= 0 && info.st_size != expected) {
        close(input);
        [self fail:CURetailImportErrorMismatch file:display posix:0];
        return nil;
    }
    NSError *issue = nil;
    if (![NSFileManager.defaultManager createDirectoryAtURL:destination.URLByDeletingLastPathComponent
                                withIntermediateDirectories:YES
                                                 attributes:nil
                                                      error:&issue]) {
        close(input);
        self.error = issue;
        return nil;
    }
    int output = open(destination.fileSystemRepresentation, O_CREAT | O_EXCL | O_RDWR | O_CLOEXEC, 0600);
    if (output < 0) {
        int code = errno;
        close(input);
        [self disk:code file:display];
        return nil;
    }
    unsigned char *buffer = self.buffer.mutableBytes;
    size_t capacity = self.buffer.length;
    CC_SHA256_CTX digest;
    CC_SHA256_Init(&digest);
    BOOL ok = YES;
    int64_t copied = 0;
    while (ok) {
        if (![self proceed]) { ok = NO; break; }
        ssize_t count = read(input, buffer, capacity);
        if (count < 0 && errno == EINTR) continue;
        if (count < 0) { ok = [self disk:errno file:display]; break; }
        if (count == 0) break;
        for (ssize_t offset = 0; ok && offset < count;) {
            ssize_t written = write(output, buffer + offset, (size_t)(count - offset));
            if (written < 0 && errno == EINTR) continue;
            if (written <= 0) ok = [self disk:written < 0 ? errno : EIO file:display];
            else offset += written;
        }
        if (ok && !self.options.verifiesStagedCopy) CC_SHA256_Update(&digest, buffer, (CC_LONG)count);
        copied += count;
        if (ok && self.countsBytes) self.progress.completedUnitCount += count;
    }
    close(input);
    if (ok && expected >= 0 && copied != expected) ok = [self fail:CURetailImportErrorMismatch file:display posix:0];
    // Hash the staged bytes: the picked folder may disappear right after the import.
    if (ok && self.options.verifiesStagedCopy) {
        if (lseek(output, 0, SEEK_SET) < 0) ok = [self disk:errno file:display];
        while (ok) {
            if (![self proceed]) { ok = NO; break; }
            ssize_t count = read(output, buffer, capacity);
            if (count < 0 && errno == EINTR) continue;
            if (count < 0) { ok = [self disk:errno file:display]; break; }
            if (count == 0) break;
            CC_SHA256_Update(&digest, buffer, (CC_LONG)count);
        }
    }
    if (ok && self.options.synchronizesFiles && fsync(output) != 0) ok = [self disk:errno file:display];
    if (close(output) != 0 && ok) ok = [self disk:errno file:display];
    if (!ok) return nil;
    if (!self.countsBytes) self.progress.completedUnitCount += 1;
    return CUFinish(&digest);
}

// Regular files (and links, reported as such) under `directory`, relative paths.
- (BOOL)collect:(int)directory prefix:(NSString *)prefix group:(CURetailImportGroup *)group
           into:(NSMutableDictionary<NSString *, NSString *> *)inputs folder:(NSString *)folder
         source:(NSString *)sourceFolder {
    int listing = dup(directory);
    DIR *entries = listing >= 0 ? fdopendir(listing) : NULL;
    if (!entries) {
        int code = errno;
        CUClose(listing);
        return [self disk:code file:folder];
    }
    rewinddir(entries);
    BOOL ok = YES;
    for (struct dirent *entry; ok && (entry = readdir(entries));) {
        if (!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..")) continue;
        if (![self proceed]) { ok = NO; break; }
        NSString *name = [NSFileManager.defaultManager stringWithFileSystemRepresentation:entry->d_name
                                                                                   length:strlen(entry->d_name)];
        NSString *relative = prefix.length ? [prefix stringByAppendingPathComponent:name] : name;
        struct stat info;
        if (fstatat(directory, entry->d_name, &info, AT_SYMLINK_NOFOLLOW) != 0) {
            ok = [self disk:errno file:[folder stringByAppendingPathComponent:relative]];
            break;
        }
        if (S_ISDIR(info.st_mode)) {
            int child = openat(directory, entry->d_name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
            if (child < 0) { ok = [self disk:errno file:[folder stringByAppendingPathComponent:relative]]; break; }
            ok = [self collect:child prefix:relative group:group into:inputs folder:folder source:sourceFolder];
            close(child);
            continue;
        }
        NSString *extension = [@"." stringByAppendingString:name.pathExtension.lowercaseString];
        if (![group.extensions containsObject:extension]) continue;
        NSString *display = [folder stringByAppendingPathComponent:relative];
        NSString *destination = [self destinationFor:display];
        if (!destination) { ok = [self fail:CURetailImportErrorManifestUnavailable file:display posix:0]; break; }
        if (inputs[destination] || S_ISLNK(info.st_mode)) {
            ok = [self fail:CURetailImportErrorDuplicateFile file:display posix:0];
            break;
        }
        inputs[destination] = [sourceFolder stringByAppendingPathComponent:relative];
    }
    closedir(entries);
    return ok;
}

- (BOOL)stageGroup:(CURetailImportGroup *)group root:(int)root tree:(NSURL *)tree {
    [self describe:group.folder];
    NSString *folder = [self resolve:group.folder root:root display:group.folder];
    if (!folder) return NO;
    int directory = openat(root, folder.fileSystemRepresentation, O_DIRECTORY | O_RDONLY | O_NOFOLLOW_ANY | O_CLOEXEC);
    if (directory < 0) return [self fail:CURetailImportErrorMissingFolder file:group.folder posix:0];
    NSMutableDictionary<NSString *, NSString *> *inputs = [NSMutableDictionary dictionary];
    BOOL ok = [self collect:directory prefix:@"" group:group into:inputs folder:group.folder source:folder];
    close(directory);
    if (!ok) return NO;
    if (inputs.count != group.count) return [self fail:CURetailImportErrorIncompleteGroup file:group.folder posix:0];
    CC_SHA256_CTX digest;
    CC_SHA256_Init(&digest);
    NSArray *names = [inputs.allKeys sortedArrayUsingComparator:^NSComparisonResult(NSString *a, NSString *b) {
        return [a compare:b options:NSLiteralSearch];
    }];
    for (NSString *destination in names) {
        @autoreleasepool {
            NSString *source = inputs[destination];
            NSString *display = [group.folder stringByAppendingPathComponent:
                                                  [source substringFromIndex:MIN(folder.length + 1, source.length)]];
            NSString *hash = [self copy:source root:root display:display
                                     to:[tree URLByAppendingPathComponent:destination] size:-1];
            if (!hash) return NO;
            const char *path = destination.UTF8String;
            CC_SHA256_Update(&digest, path, (CC_LONG)strlen(path) + 1);
            CC_SHA256_Update(&digest, hash.UTF8String, CC_SHA256_DIGEST_LENGTH * 2);
            CC_SHA256_Update(&digest, "\n", 1);
        }
    }
    if (![group.sha256 isEqual:CUFinish(&digest)])
        return [self fail:CURetailImportErrorIncompatibleGroup file:group.folder posix:0];
    return YES;
}

- (BOOL)stage:(NSURL *)source manifest:(CURetailImportManifest *)manifest tree:(NSURL *)tree {
    int root = open(source.fileSystemRepresentation, O_DIRECTORY | O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (root < 0) return [self fail:CURetailImportErrorSourceUnavailable file:nil posix:0];
    self.countsBytes = self.options.progressCountsBytes && manifest.knownByteCount >= 0;
    self.progress.totalUnitCount = self.countsBytes ? manifest.knownByteCount : manifest.totalFileCount;
    self.buffer = [NSMutableData dataWithLength:MAX(self.options.bufferSize, (NSUInteger)4096)];
    BOOL ok = YES;
    for (CURetailImportFile *file in manifest.files) {
        @autoreleasepool {
            [self describe:file.sourcePath];
            NSString *destination = [self destinationFor:file.sourcePath];
            NSString *path = destination ? [self resolve:file.sourcePath root:root display:file.sourcePath] : nil;
            if (!destination) ok = [self fail:CURetailImportErrorManifestUnavailable file:file.sourcePath posix:0];
            NSString *hash = path ? [self copy:path root:root display:file.sourcePath
                                            to:[tree URLByAppendingPathComponent:destination]
                                          size:file.size]
                                  : nil;
            if (!hash) ok = NO;
            else if (![hash isEqual:file.sha256]) ok = [self fail:CURetailImportErrorMismatch file:file.sourcePath posix:0];
        }
        if (!ok) break;
    }
    for (CURetailImportGroup *group in ok ? manifest.groups : @[]) {
        @autoreleasepool {
            ok = [self stageGroup:group root:root tree:tree];
        }
        if (!ok) break;
    }
    close(root);
    return ok;
}
@end

#pragma mark - Store

@implementation CURetailStore

- (instancetype)initWithURL:(NSURL *)URL {
    if (!(self = [super init])) return nil;
    _URL = [URL copy];
    _pendingName = @"Pending";
    _activeName = @"Active";
    _payloadName = @"Retail";
    _receiptName = @"contract.json";
    _excludesFromBackup = YES;
    return self;
}

+ (instancetype)storeInApplicationSupportNamed:(NSString *)name {
    NSURL *support = [NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory
                                                          inDomains:NSUserDomainMask].firstObject;
    return [[self alloc] initWithURL:[support URLByAppendingPathComponent:name isDirectory:YES]];
}

- (NSURL *)activeURL {
    return [_URL URLByAppendingPathComponent:_activeName isDirectory:YES];
}

- (NSURL *)pendingURL {
    return [_URL URLByAppendingPathComponent:_pendingName isDirectory:YES];
}

- (NSURL *)payloadURL {
    return _payloadName.length ? [self.activeURL URLByAppendingPathComponent:_payloadName isDirectory:YES]
                               : self.activeURL;
}

- (BOOL)hasVerifiedImportForManifest:(CURetailImportManifest *)manifest
                             options:(CURetailImportOptions *)options
                          checkSizes:(BOOL)checkSizes {
    NSData *receipt = [NSData dataWithContentsOfURL:[self.activeURL URLByAppendingPathComponent:_receiptName]];
    if (!manifest.contract.length || ![manifest.contract isEqualToData:receipt]) return NO;
    if (!checkSizes) return YES;
    for (CURetailImportFile *file in manifest.files) {
        if (file.size < 0) continue;
        NSString *destination = options.destinationForSource ? options.destinationForSource(file.sourcePath)
                                                             : file.sourcePath;
        if (!CUSafeRelativePath(destination)) return NO;
        struct stat info;
        NSURL *url = [self.payloadURL URLByAppendingPathComponent:destination];
        if (lstat(url.fileSystemRepresentation, &info) != 0 || !S_ISREG(info.st_mode) || info.st_size != file.size)
            return NO;
    }
    return YES;
}

- (void)discardInterruptedImport {
    int lock = open(_URL.fileSystemRepresentation, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (lock >= 0 && flock(lock, LOCK_EX | LOCK_NB) == 0)
        [NSFileManager.defaultManager removeItemAtURL:self.pendingURL error:nil];
    CUClose(lock);
}

- (BOOL)writeReceipt:(NSData *)contract to:(NSURL *)url run:(CURetailImportRun *)run {
    int fd = open(url.fileSystemRepresentation, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd < 0) return [run disk:errno file:_receiptName];
    const char *bytes = contract.bytes;
    size_t left = contract.length;
    BOOL ok = YES;
    while (ok && left) {
        ssize_t written = write(fd, bytes, left);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) ok = [run disk:written < 0 ? errno : EIO file:_receiptName];
        else bytes += written, left -= (size_t)written;
    }
    if (ok && run.options.synchronizesFiles && fsync(fd) != 0) ok = [run disk:errno file:_receiptName];
    if (close(fd) != 0 && ok) ok = [run disk:errno file:_receiptName];
    return ok;
}

// Space for `bytes`: the "important usage" capacity (which counts purgeable space on
// iOS) or the free blocks, whichever is larger. Some volumes (disk images) report 0
// important-usage capacity, and an unknown answer lets the copy report ENOSPC instead.
- (BOOL)hasRoomFor:(int64_t)bytes {
    NSNumber *important = nil;
    if ([_URL getResourceValue:&important forKey:NSURLVolumeAvailableCapacityForImportantUsageKey error:nil] &&
        important.longLongValue >= bytes)
        return YES;
    struct statfs volume;
    if (statfs(_URL.fileSystemRepresentation, &volume) != 0) return YES;
    return (unsigned long long)volume.f_bavail * volume.f_bsize >= (unsigned long long)bytes;
}

- (BOOL)importFromFolder:(NSURL *)source
                manifest:(CURetailImportManifest *)manifest
                 options:(CURetailImportOptions *)options
                progress:(NSProgress *)progress
                   error:(NSError **)error {
    CURetailImportRun *run = [CURetailImportRun new];
    run.options = options ? [options copy] : [CURetailImportOptions new];
    run.progress = progress;
    BOOL ok = [self importWithRun:run source:source manifest:manifest];
    if (!ok && error) *error = run.error;
    return ok;
}

- (BOOL)importWithRun:(CURetailImportRun *)run source:(NSURL *)source manifest:(CURetailImportManifest *)manifest {
    NSFileManager *files = NSFileManager.defaultManager;
    if (![run proceed]) return NO;
    if (!manifest.totalFileCount) return [run fail:CURetailImportErrorManifestUnavailable file:nil posix:0];
    NSError *issue = nil;
    if (![files createDirectoryAtURL:_URL withIntermediateDirectories:YES attributes:nil error:&issue] ||
        (_excludesFromBackup && ![_URL setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:&issue])) {
        run.error = issue;
        return NO;
    }
    int lock = open(_URL.fileSystemRepresentation, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (lock < 0 || flock(lock, LOCK_EX | LOCK_NB) != 0) {
        CUClose(lock);
        return [run fail:CURetailImportErrorBusy file:nil posix:0];
    }
    NSURL *pending = self.pendingURL, *active = self.activeURL;
    BOOL ok = YES;
    if ([files fileExistsAtPath:pending.path] && ![files removeItemAtURL:pending error:&issue]) ok = NO;
    if (ok && ![files createDirectoryAtURL:pending withIntermediateDirectories:NO attributes:nil error:&issue]) ok = NO;
    if (!ok) {
        run.error = issue;
        close(lock);
        return NO;
    }
    if (run.options.checksFreeSpace && manifest.knownByteCount >= 0 && ![self hasRoomFor:manifest.knownByteCount])
        ok = [run fail:CURetailImportErrorInsufficientSpace file:nil posix:0];
    NSURL *tree = _payloadName.length ? [pending URLByAppendingPathComponent:_payloadName isDirectory:YES] : pending;
    ok = ok && [run stage:source manifest:manifest tree:tree] &&
         [self writeReceipt:manifest.contract to:[pending URLByAppendingPathComponent:_receiptName] run:run] &&
         [run proceed];
    if (ok) {
        // A killed process leaves either complete tree visible at Active, and a failed
        // swap never removes the previous copy. Pending is disposable on both sides.
        struct stat info;
        unsigned flags = lstat(active.fileSystemRepresentation, &info) == 0 ? RENAME_SWAP : RENAME_EXCL;
        if (renamex_np(pending.fileSystemRepresentation, active.fileSystemRepresentation, flags) != 0)
            ok = [run disk:errno file:nil];
    }
    [files removeItemAtURL:pending error:nil];
    close(lock);
    return ok;
}

- (void)importFromPickedFolder:(NSURL *)folder
                      manifest:(CURetailImportManifest *)manifest
                       options:(CURetailImportOptions *)options
                      progress:(NSProgress *)progress
                    completion:(void (^)(BOOL, NSError *))completion {
    NSFileCoordinator *coordinator = [[NSFileCoordinator alloc] initWithFilePresenter:nil];
    void (^previous)(void) = progress.cancellationHandler;
    progress.cancellationHandler = ^{
        if (previous) previous();
        [coordinator cancel];
    };
    CURetailImportOptions *settings = options ? [options copy] : [CURetailImportOptions new];
    void (^done)(BOOL, NSError *) = [completion copy];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL scoped = [folder startAccessingSecurityScopedResource];
        __block BOOL imported = NO;
        __block NSError *importError = nil;
        NSError *accessError = nil;
        [coordinator coordinateReadingItemAtURL:folder options:NSFileCoordinatorReadingWithoutChanges
                                          error:&accessError
                                     byAccessor:^(NSURL *url) {
                                         imported = [self importFromFolder:url manifest:manifest options:settings
                                                                  progress:progress error:&importError];
                                     }];
        if (scoped) [folder stopAccessingSecurityScopedResource];
        NSError *failure = imported ? nil : importError;
        if (!imported && !failure) {
            CURetailImportRun *run = [CURetailImportRun new];
            run.options = settings;
            if (progress.cancelled) [run fail:CURetailImportErrorCancelled file:nil posix:0];
            else if (!accessError) [run fail:CURetailImportErrorSourceUnavailable file:nil posix:0];
            failure = run.error ?: accessError;
        }
        dispatch_async(dispatch_get_main_queue(), ^{ done(imported, failure); });
    });
}
@end
