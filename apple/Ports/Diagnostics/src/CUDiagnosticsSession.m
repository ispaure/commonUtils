// Private diagnostics: Foundation and UIKit layer (include/CUDiagnosticsSession.h).
#import "CUDiagnosticsSession.h"

#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <unistd.h>
#if TARGET_OS_IOS
#include <os/proc.h>
#endif

NSErrorDomain const CUDiagnosticsErrorDomain = @"CUDiagnosticsErrorDomain";

static NSString *const kPreviousSectionTitle = @"===== Previous session =====";
static NSString *const kCurrentSectionTitle = @"===== Current session =====";

#pragma mark - Redaction

@implementation CUDiagnosticsRedaction {
    NSMutableArray<NSArray *> *_digitRules; // @[prefix, @(length), replacement]
}

+ (instancetype)emptyRedaction {
    CUDiagnosticsRedaction *rules = [self new];
    rules.literalReplacements = @[];
    return rules;
}

+ (instancetype)defaultRedaction {
    CUDiagnosticsRedaction *rules = [self emptyRedaction];
    NSString *bundle = NSBundle.mainBundle.bundlePath, *home = NSHomeDirectory();
    if (bundle.length > 1) [rules addLiteral:bundle replacement:@"<app>"];
    if (home.length > 1) [rules addLiteral:home replacement:@"<home>"];
    rules.containerReplacement = @"<container>";
    rules.simulatorDeviceReplacement = @"<device>";
    rules.userNameReplacement = @"<user>";
    rules.emailReplacement = @"<email>";
    return rules;
}

- (instancetype)init {
    if ((self = [super init])) {
        _literalReplacements = @[];
        _digitRules = [NSMutableArray array];
    }
    return self;
}

- (id)copyWithZone:(NSZone *)zone {
    CUDiagnosticsRedaction *copy = [[CUDiagnosticsRedaction allocWithZone:zone] init];
    copy.literalReplacements = self.literalReplacements;
    copy.containerReplacement = self.containerReplacement;
    copy.simulatorDeviceReplacement = self.simulatorDeviceReplacement;
    copy.userNameReplacement = self.userNameReplacement;
    copy.emailReplacement = self.emailReplacement;
    copy.fileExtensions = self.fileExtensions;
    copy->_digitRules = [_digitRules mutableCopy];
    return copy;
}

- (void)addLiteral:(NSString *)literal replacement:(NSString *)replacement {
    if (!literal.length) return;
    self.literalReplacements = [self.literalReplacements arrayByAddingObject:@[literal, replacement ?: @""]];
}

- (void)addDigitRunWithPrefix:(NSString *)prefix length:(NSUInteger)length replacement:(NSString *)replacement {
    if (!length || !replacement) return;
    [_digitRules addObject:@[prefix ?: @"", @(length), replacement]];
}

// Fills a C rule set whose strings stay valid while `body` runs.
- (void)withCRules:(void (^)(const CUDiagRedaction *rules))body {
    @autoreleasepool {
        CUDiagRedaction rules = {0};
        NSUInteger literals = self.literalReplacements.count, extensions = self.fileExtensions.count,
                   digits = _digitRules.count;
        CUDiagLiteralRule *literalRules = literals ? calloc(literals, sizeof(*literalRules)) : NULL;
        const char **extensionList = extensions ? calloc(extensions, sizeof(char *)) : NULL;
        CUDiagDigitRule *digitRules = digits ? calloc(digits, sizeof(*digitRules)) : NULL;
        if ((literals && !literalRules) || (extensions && !extensionList) || (digits && !digitRules)) {
            free(literalRules);
            free(extensionList);
            free(digitRules);
            body(NULL);
            return;
        }
        for (NSUInteger i = 0; i < literals; ++i) {
            NSArray<NSString *> *pair = self.literalReplacements[i];
            literalRules[i].literal = pair.count > 0 ? pair[0].UTF8String : NULL;
            literalRules[i].replacement = pair.count > 1 ? pair[1].UTF8String : NULL;
        }
        for (NSUInteger i = 0; i < extensions; ++i) extensionList[i] = self.fileExtensions[i].UTF8String;
        for (NSUInteger i = 0; i < digits; ++i) {
            digitRules[i].prefix = [_digitRules[i][0] UTF8String];
            digitRules[i].length = [_digitRules[i][1] unsignedIntegerValue];
            digitRules[i].replacement = [_digitRules[i][2] UTF8String];
        }
        rules.literals = literalRules;
        rules.literal_count = literals;
        rules.container_replacement = self.containerReplacement.UTF8String;
        rules.simulator_device_replacement = self.simulatorDeviceReplacement.UTF8String;
        rules.user_name_replacement = self.userNameReplacement.UTF8String;
        rules.email_replacement = self.emailReplacement.UTF8String;
        rules.file_extensions = self.fileExtensions ? extensionList : NULL;
        rules.file_extension_count = self.fileExtensions ? extensions : 0;
        rules.digit_rules = digitRules;
        rules.digit_rule_count = digits;
        body(&rules);
        free(literalRules);
        free(extensionList);
        free(digitRules);
    }
}

- (NSString *)redact:(NSString *)text {
    if (!text.length) return text ?: @"";
    const char *bytes = text.UTF8String;
    if (!bytes) return text;
    size_t length = strlen(bytes), size = length * 4 + 1024;
    char *buffer = malloc(size);
    if (!buffer) return text;
    memcpy(buffer, bytes, length + 1);
    __block NSString *result = nil;
    [self withCRules:^(const CUDiagRedaction *rules) {
        if (!rules) return;
        CUDiagRedact(buffer, size, rules);
        result = [NSString stringWithUTF8String:buffer];
    }];
    free(buffer);
    return result ?: text;
}
@end

#pragma mark - Configuration

@implementation CUDiagnosticsConfiguration

+ (instancetype)configurationWithAppName:(NSString *)appName {
    return [[self alloc] initWithAppName:appName];
}

- (instancetype)initWithAppName:(NSString *)appName {
    if (!(self = [super init])) return nil;
    _appName = [appName copy] ?: @"App";
    _format = CUDiagnosticsFormatJSONLines;
    _excludesDirectoryFromBackup = YES;
    _currentFileName = @"diagnostics.jsonl";
    _previousFileName = @"diagnostics.previous.jsonl";
    _lockFileName = @"diagnostics.lock";
    _segmentByteLimit = 64 * 1024;
    _exportSegmentByteLimit = 64 * 1024;
    _buildIdentityResourceName = [_appName stringByAppendingString:@"Build.json"];
    _sourceRevisionInfoKey = @"CUSourceRevision";
    _resumeMarkers = @[];
    _redaction = [CUDiagnosticsRedaction defaultRedaction];
    _redactsMessages = YES;
    _redactsNote = YES;
    _reportTitle = [_appName stringByAppendingString:@" Diagnostics"];
    _exportDirectoryName = [_appName stringByAppendingString:@" Diagnostic Export"];
    _exportFileName = [_appName stringByAppendingString:@" Diagnostics.jsonl"];
    _noteCharacterLimit = 1000;
    _noteReportKey = @"player_description";
    _previousSessionReportKey = @"previous_session";
    return self;
}

- (void)setFormat:(CUDiagnosticsFormat)format {
    // Keep the file names in step with the format unless the port chose its own.
    if (format == CUDiagnosticsFormatText && _format != format) {
        if ([_currentFileName isEqual:@"diagnostics.jsonl"]) _currentFileName = @"session.txt";
        if ([_previousFileName isEqual:@"diagnostics.previous.jsonl"]) _previousFileName = @"previous-session.txt";
        if ([_exportFileName isEqual:[_appName stringByAppendingString:@" Diagnostics.jsonl"]])
            _exportFileName = [_appName stringByAppendingString:@" Diagnostics.txt"];
    } else if (format == CUDiagnosticsFormatJSONLines && _format != format) {
        if ([_currentFileName isEqual:@"session.txt"]) _currentFileName = @"diagnostics.jsonl";
        if ([_previousFileName isEqual:@"previous-session.txt"]) _previousFileName = @"diagnostics.previous.jsonl";
        if ([_exportFileName isEqual:[_appName stringByAppendingString:@" Diagnostics.txt"]])
            _exportFileName = [_appName stringByAppendingString:@" Diagnostics.jsonl"];
    }
    _format = format;
}

- (id)copyWithZone:(NSZone *)zone {
    CUDiagnosticsConfiguration *copy = [[CUDiagnosticsConfiguration allocWithZone:zone] initWithAppName:_appName];
    copy->_format = _format;
    copy.directoryURL = self.directoryURL;
    copy.excludesDirectoryFromBackup = self.excludesDirectoryFromBackup;
    copy.currentFileName = self.currentFileName;
    copy.previousFileName = self.previousFileName;
    copy.lockFileName = self.lockFileName;
    copy.segmentByteLimit = self.segmentByteLimit;
    copy.exportSegmentByteLimit = self.exportSegmentByteLimit;
    copy.buildIdentityResourceName = self.buildIdentityResourceName;
    copy.sourceRevisionInfoKey = self.sourceRevisionInfoKey;
    copy.additionalBuildFields = self.additionalBuildFields;
    copy.bundle = self.bundle;
    copy.activeMarker = self.activeMarker;
    copy.inactiveMarker = self.inactiveMarker;
    copy.backgroundMarker = self.backgroundMarker;
    copy.cleanExitMarker = self.cleanExitMarker;
    copy.resumeMarkers = self.resumeMarkers;
    copy.observesApplicationLifecycle = self.observesApplicationLifecycle;
    copy.redaction = self.redaction;
    copy.redactsMessages = self.redactsMessages;
    copy.redactsNote = self.redactsNote;
    copy.reportTitle = self.reportTitle;
    copy.exportDirectoryName = self.exportDirectoryName;
    copy.exportFileName = self.exportFileName;
    copy.noteCharacterLimit = self.noteCharacterLimit;
    copy.noteReportKey = self.noteReportKey;
    copy.previousSessionReportKey = self.previousSessionReportKey;
    copy.stringsTable = self.stringsTable;
    copy.stringsBundle = self.stringsBundle;
    return copy;
}

- (NSURL *)resolvedDirectoryURL {
    if (self.directoryURL) return self.directoryURL;
    NSURL *library = [NSFileManager.defaultManager URLsForDirectory:NSLibraryDirectory
                                                          inDomains:NSUserDomainMask].firstObject;
    if (!library) library = [NSURL fileURLWithPath:[NSHomeDirectory() stringByAppendingPathComponent:@"Library"]];
#if TARGET_OS_IOS
    NSString *relative = [NSString stringWithFormat:@"Application Support/%@ Diagnostics", self.appName];
#else
    NSString *relative = [@"Logs" stringByAppendingPathComponent:self.appName];
#endif
    return [library URLByAppendingPathComponent:relative isDirectory:YES];
}

- (NSString *)localizedString:(NSString *)key defaultValue:(NSString *)value {
    NSBundle *bundle = self.stringsBundle ?: NSBundle.mainBundle;
    return [bundle localizedStringForKey:key value:value table:self.stringsTable];
}
@end

#pragma mark - Build identity

static NSBundle *CUAppBundle(CUDiagnosticsConfiguration *configuration) {
    if (configuration.bundle) return configuration.bundle;
#if TARGET_OS_IOS
    return NSBundle.mainBundle;
#else
    // An executable launched from inside another app's Contents/MacOS.
    NSURL *executable = NSBundle.mainBundle.executableURL;
    NSURL *contents = executable.URLByDeletingLastPathComponent.URLByDeletingLastPathComponent;
    if ([contents.lastPathComponent isEqualToString:@"Contents"])
        return [NSBundle bundleWithURL:contents.URLByDeletingLastPathComponent] ?: NSBundle.mainBundle;
    return NSBundle.mainBundle;
#endif
}

static NSString *CUMachineModel(void) {
#if TARGET_OS_SIMULATOR
    NSString *model = NSProcessInfo.processInfo.environment[@"SIMULATOR_MODEL_IDENTIFIER"];
    if (model && [model rangeOfString:@"^(iPhone|iPad|iPod)[0-9]+,[0-9]+$" options:NSRegularExpressionSearch].location !=
                     NSNotFound)
        return model;
    return @"Simulator";
#else
    char model[64] = {0};
    size_t length = sizeof(model);
    const char *name = TARGET_OS_IOS ? "hw.machine" : "hw.model";
    if (sysctlbyname(name, model, &length, NULL, 0) == 0 && length > 0 && length <= sizeof(model) &&
        model[length - 1] == 0)
        return @(model);
    return @"unknown";
#endif
}

static NSString *CUMainImageUUID(void) {
    const struct mach_header *image = _dyld_get_image_header(0);
    if (!image || image->magic != MH_MAGIC_64 || image->sizeofcmds > 1024 * 1024 ||
        image->ncmds > image->sizeofcmds / sizeof(struct load_command))
        return @"unknown";
    // dyld mapped and validated this header; the bounds checks keep the walk inside it.
    const char *bytes = (const char *)((const struct mach_header_64 *)(const void *)image + 1);
    size_t remaining = image->sizeofcmds;
    for (uint32_t index = 0; index < image->ncmds; ++index) {
        if (remaining < sizeof(struct load_command)) break;
        const struct load_command *command = (const struct load_command *)(const void *)bytes;
        if (command->cmdsize < sizeof(struct load_command) || command->cmdsize > remaining) break;
        if (command->cmd == LC_UUID && command->cmdsize >= sizeof(struct uuid_command)) {
            const struct uuid_command *uuid = (const struct uuid_command *)(const void *)command;
            return [[NSUUID alloc] initWithUUIDBytes:uuid->uuid].UUIDString;
        }
        bytes += command->cmdsize;
        remaining -= command->cmdsize;
    }
    return @"unknown";
}

static NSString *CUPlatformName(void) {
#if TARGET_OS_SIMULATOR
    return @"iphonesimulator";
#elif TARGET_OS_IOS
    return @"iphoneos";
#else
    return @"macos";
#endif
}

static NSData *CUJSONLine(NSDictionary *fields) {
    if (![NSJSONSerialization isValidJSONObject:fields]) return nil;
    return [NSJSONSerialization dataWithJSONObject:fields options:NSJSONWritingSortedKeys error:nil];
}

#pragma mark - Session

static CUDiagnosticsSession *gCurrentSession;
static BOOL gCleanExitAtExit;

#if TARGET_OS_IOS
static void CUDiagnosticsAtExit(void) {
    if (gCleanExitAtExit) CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_CLEAN_EXIT);
}
#endif

@implementation CUDiagnosticsSession {
    NSMutableArray<id> *_observers;
}

+ (CUDiagnosticsSession *)currentSession {
    @synchronized(self) {
        return gCurrentSession;
    }
}

+ (NSString *)buildVersionStringWithConfiguration:(CUDiagnosticsConfiguration *)configuration {
    NSBundle *bundle = CUAppBundle(configuration);
    NSString *format = configuration ? [configuration localizedString:@"CUDiagnostics.BuildVersion"
                                                          defaultValue:@"Version %@ · Build %@"]
                                     : @"Version %@ · Build %@";
    NSString *version = [bundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"] ?: @"unknown";
    NSString *build = [bundle objectForInfoDictionaryKey:@"CFBundleVersion"] ?: @"unknown";
    // A translation takes two object arguments (%@ or %1$@ and %2$@); anything else falls back to English.
    NSString *probe = [[format stringByReplacingOccurrencesOfString:@"%1$@" withString:@""]
        stringByReplacingOccurrencesOfString:@"%2$@" withString:@""];
    probe = [probe stringByReplacingOccurrencesOfString:@"%@" withString:@""];
    if ([[probe stringByReplacingOccurrencesOfString:@"%%" withString:@""] containsString:@"%"])
        format = @"Version %@ · Build %@";
    return [NSString stringWithFormat:format, version, build];
}

+ (NSDictionary<NSString *, id> *)buildInfoWithConfiguration:(CUDiagnosticsConfiguration *)configuration {
    NSBundle *bundle = CUAppBundle(configuration);
    NSDictionary *identity = nil;
    NSString *resource = configuration.buildIdentityResourceName;
    if (resource.length) {
        NSURL *url = [bundle URLForResource:resource.stringByDeletingPathExtension
                              withExtension:resource.pathExtension.length ? resource.pathExtension : nil];
        NSData *bytes = url ? [NSData dataWithContentsOfURL:url] : nil;
        id parsed = bytes ? [NSJSONSerialization JSONObjectWithData:bytes options:0 error:nil] : nil;
        if ([parsed isKindOfClass:NSDictionary.class]) identity = parsed;
    }
    NSMutableDictionary *info = [@{
        @"identity" : identity ?: @{},
        @"version" : [bundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"] ?: @"unknown",
        @"bundle_build" : [bundle objectForInfoDictionaryKey:@"CFBundleVersion"] ?: @"unknown",
        @"image_uuid" : CUMainImageUUID(),
        @"platform" : CUPlatformName(),
        @"os" : NSProcessInfo.processInfo.operatingSystemVersionString ?: @"unknown",
        @"model" : CUMachineModel(),
    } mutableCopy];
    if (configuration.sourceRevisionInfoKey.length) {
        id revision = [bundle objectForInfoDictionaryKey:configuration.sourceRevisionInfoKey];
        if ([revision isKindOfClass:NSString.class] && [revision length]) info[@"source_revision"] = revision;
    }
    if (configuration.additionalBuildFields) {
        NSDictionary *extra = configuration.additionalBuildFields();
        for (NSString *key in extra) {
            if (![key isKindOfClass:NSString.class]) continue;
            if ([NSJSONSerialization isValidJSONObject:@{key : extra[key]}]) info[key] = extra[key];
        }
    }
    return info;
}

+ (instancetype)startWithConfiguration:(CUDiagnosticsConfiguration *)configuration error:(NSError **)error {
    CUDiagnosticsSession *session = [[self alloc] initWithConfiguration:configuration error:error];
    if (!session) return nil;
    @synchronized(self) {
        if (gCurrentSession && gCurrentSession != session) [gCurrentSession removeObservers];
        gCurrentSession = session;
    }
    [session observeIfRequested];
    return session;
}

- (instancetype)initWithConfiguration:(CUDiagnosticsConfiguration *)configuration error:(NSError **)error {
    if (!(self = [super init])) return nil;
    _configuration = [configuration copy];
    _sessionIdentifier = NSUUID.UUID.UUIDString;
    _buildInfo = [[self class] buildInfoWithConfiguration:_configuration];
    _observers = [NSMutableArray array];

    NSURL *directory = _configuration.resolvedDirectoryURL;
    NSString *header = nil;
    if (_configuration.format == CUDiagnosticsFormatJSONLines) {
        NSData *line = CUJSONLine(@{
            @"schema" : @1,
            @"event" : @"process-start",
            @"session" : _sessionIdentifier,
            @"unix_ms" : @((long long)(NSDate.date.timeIntervalSince1970 * 1000)),
            @"build" : _buildInfo,
        });
        header = line ? [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding] : nil;
    } else {
        header = [NSString stringWithFormat:@"%@ %@ (%@), source %@, %@ %@, %@, session %@", _configuration.appName,
                                            _buildInfo[@"version"], _buildInfo[@"bundle_build"],
                                            _buildInfo[@"source_revision"] ?: @"unknown", _buildInfo[@"model"],
                                            _buildInfo[@"platform"], _buildInfo[@"os"], _sessionIdentifier];
    }

    __block BOOL started = NO;
    __block CUDiagPrevious previous = CU_DIAG_PREVIOUS_NONE;
    [_configuration.redaction withCRules:^(const CUDiagRedaction *rules) {
        if (!rules) return;
        NSArray<NSString *> *resume = self->_configuration.resumeMarkers ?: @[];
        const char **markers = resume.count ? calloc(resume.count, sizeof(char *)) : NULL;
        if (resume.count && !markers) return;
        for (NSUInteger i = 0; i < resume.count; ++i) markers[i] = resume[i].UTF8String;
        CUDiagConfig config = {0};
        config.directory = directory.fileSystemRepresentation;
        config.current_name = self->_configuration.currentFileName.UTF8String;
        config.previous_name = self->_configuration.previousFileName.UTF8String;
        config.lock_name = self->_configuration.lockFileName.UTF8String;
        config.format = (CUDiagFormat)self->_configuration.format;
        config.segment_limit = self->_configuration.segmentByteLimit;
        config.segment_header = header.UTF8String;
        config.lifecycle.active = self->_configuration.activeMarker.UTF8String;
        config.lifecycle.inactive = self->_configuration.inactiveMarker.UTF8String;
        config.lifecycle.background = self->_configuration.backgroundMarker.UTF8String;
        config.lifecycle.clean_exit = self->_configuration.cleanExitMarker.UTF8String;
        config.resume_markers = markers;
        config.resume_marker_count = resume.count;
        config.redaction = rules;
        config.redaction_disabled = !self->_configuration.redactsMessages;
        started = CUDiagStart(&config, &previous);
        free(markers);
    }];
    if (!started) {
        if (error)
            *error = [NSError errorWithDomain:CUDiagnosticsErrorDomain code:CUDiagnosticsErrorUnavailable userInfo:@{
                NSLocalizedDescriptionKey : @"The diagnostics folder or its lock is unavailable.",
                NSFilePathErrorKey : directory.path ?: @"",
            }];
        return nil;
    }
#if TARGET_OS_IOS
    if (_configuration.excludesDirectoryFromBackup)
        [directory setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];
#endif
    _previousSession = previous;
    return self;
}

- (NSString *)previousSessionDescription {
    static NSString *const keys[] = {@"CUDiagnostics.Previous.None", @"CUDiagnostics.Previous.Clean",
                                     @"CUDiagnostics.Previous.Background", @"CUDiagnostics.Previous.Unexpected"};
    NSUInteger index = (NSUInteger)_previousSession < 4 ? (NSUInteger)_previousSession : 3;
    return [_configuration localizedString:keys[index] defaultValue:@(CUDiagPreviousDescription(_previousSession))];
}

- (void)log:(NSString *)message {
    if (message) CUDiagRecord("%s", message.UTF8String ?: "");
}

- (void)recordEvent:(NSString *)event values:(NSArray<NSNumber *> *)values {
    if (!event.length) return;
    NSUInteger count = values.count;
    int64_t *context = count ? calloc(count, sizeof(int64_t)) : NULL;
    if (count && !context) return;
    for (NSUInteger i = 0; i < count; ++i) context[i] = values[i].longLongValue;
    CUDiagRecordEvent(event.UTF8String, context, count);
    free(context);
}

- (void)markLifecycle:(CUDiagLifecycle)state {
    CUDiagMarkLifecycle(state);
}

- (NSString *)preparedNote:(NSString *)note {
    NSString *text = note ?: @"";
    NSUInteger limit = _configuration.noteCharacterLimit;
    if (limit && text.length > limit)
        text = [text substringToIndex:[text rangeOfComposedCharacterSequenceAtIndex:limit - 1].location];
    if (_configuration.redactsNote) text = [_configuration.redaction redact:text];
    return text;
}

- (NSURL *)exportDirectory {
    return [[NSURL fileURLWithPath:NSTemporaryDirectory() isDirectory:YES]
        URLByAppendingPathComponent:_configuration.exportDirectoryName
                        isDirectory:YES];
}

- (NSURL *)exportReportWithNote:(NSString *)note error:(NSError **)error {
    NSString *text = [self preparedNote:note];
    NSMutableData *report = nil;
    const BOOL lines = _configuration.format == CUDiagnosticsFormatJSONLines;
    NSDictionary *build = [[self class] buildInfoWithConfiguration:_configuration];
    if (lines) {
        NSMutableDictionary *header = [@{@"schema" : @1, @"report" : _configuration.reportTitle, @"build" : build}
            mutableCopy];
        header[_configuration.noteReportKey ?: @"player_description"] = text;
        if (_configuration.previousSessionReportKey.length)
            header[_configuration.previousSessionReportKey] = @(CUDiagPreviousName(_previousSession));
        NSData *line = CUJSONLine(header);
        if (line) {
            report = [line mutableCopy];
            [report appendBytes:"\n" length:1];
        }
    } else {
        NSMutableString *header = [NSMutableString string];
        [header appendFormat:@"%@, %@\n", _configuration.reportTitle,
                             [[NSISO8601DateFormatter new] stringFromDate:NSDate.date]];
        [header appendFormat:@"%@ %@ (%@), source %@, %@ %@, %@\n", _configuration.appName, build[@"version"],
                             build[@"bundle_build"], build[@"source_revision"] ?: @"unknown", build[@"model"],
                             build[@"platform"], build[@"os"]];
        [header appendFormat:@"Previous session: %@\n", @(CUDiagPreviousDescription(_previousSession))];
        if (text.length) [header appendFormat:@"Note: %@\n", text];
        [header appendString:@"\n"];
        report = [[header dataUsingEncoding:NSUTF8StringEncoding] mutableCopy];
    }
    size_t length = 0;
    char *sessions = CUDiagCopySessions(_configuration.exportSegmentByteLimit,
                                        lines ? NULL : kPreviousSectionTitle.UTF8String,
                                        lines ? NULL : kCurrentSectionTitle.UTF8String, &length);
    if (!report || !sessions) {
        free(sessions);
        if (error)
            *error = [NSError errorWithDomain:CUDiagnosticsErrorDomain code:CUDiagnosticsErrorUnavailable
                                     userInfo:@{NSLocalizedDescriptionKey : @"The diagnostics journal is not running."}];
        return nil;
    }
    [report appendBytes:sessions length:length];
    free(sessions);

    NSURL *directory = [self exportDirectory];
    NSError *issue = nil;
    if (![NSFileManager.defaultManager createDirectoryAtURL:directory
                                withIntermediateDirectories:YES
                                                 attributes:@{NSFilePosixPermissions : @0700}
                                                      error:&issue]) {
        if (error) *error = issue;
        return nil;
    }
    NSURL *url = [directory URLByAppendingPathComponent:_configuration.exportFileName isDirectory:NO];
    if (![report writeToURL:url options:NSDataWritingAtomic error:&issue]) {
        if (error)
            *error = [NSError errorWithDomain:CUDiagnosticsErrorDomain code:CUDiagnosticsErrorExportFailed
                                     userInfo:@{NSLocalizedDescriptionKey : @"The report could not be written.",
                                                NSUnderlyingErrorKey : issue ?: [NSNull null]}];
        return nil;
    }
    return url;
}

+ (void)discardExport:(NSURL *)report {
    if (!report) return;
    [NSFileManager.defaultManager removeItemAtURL:report error:nil];
    rmdir(report.URLByDeletingLastPathComponent.fileSystemRepresentation); // only when empty
}

- (void)discardStaleExports {
    [NSFileManager.defaultManager removeItemAtURL:[self exportDirectory] error:nil];
}

- (void)removeObservers {
    for (id observer in _observers) [NSNotificationCenter.defaultCenter removeObserver:observer];
    [_observers removeAllObjects];
    gCleanExitAtExit = NO;
}

- (void)stop {
    [self removeObservers];
    @synchronized([self class]) {
        if (gCurrentSession == self) {
            gCurrentSession = nil;
            CUDiagStop();
        }
    }
}

- (void)observe:(NSNotificationName)name block:(void (^)(void))block {
    id token = [NSNotificationCenter.defaultCenter addObserverForName:name object:nil queue:nil
                                                           usingBlock:^(NSNotification *note) {
                                                               (void)note;
                                                               block();
                                                           }];
    [_observers addObject:token];
}

#if TARGET_OS_IOS
static const char *CUThermalName(NSProcessInfoThermalState state) {
    switch (state) {
    case NSProcessInfoThermalStateNominal: return "nominal";
    case NSProcessInfoThermalStateFair: return "fair";
    case NSProcessInfoThermalStateSerious: return "serious";
    case NSProcessInfoThermalStateCritical: return "critical";
    }
    return "unknown";
}
#endif

- (void)observeIfRequested {
#if TARGET_OS_IOS
    if (!_configuration.observesApplicationLifecycle) return;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ atexit(CUDiagnosticsAtExit); });
    gCleanExitAtExit = YES;
    const BOOL lines = _configuration.format == CUDiagnosticsFormatJSONLines;
    [self observe:UIApplicationDidBecomeActiveNotification block:^{ CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_ACTIVE); }];
    [self observe:UIApplicationWillResignActiveNotification
            block:^{ CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_INACTIVE); }];
    [self observe:UIApplicationDidEnterBackgroundNotification
            block:^{ CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_BACKGROUND); }];
    [self observe:UIApplicationWillTerminateNotification
            block:^{ CUDiagMarkLifecycle(CU_DIAG_LIFECYCLE_CLEAN_EXIT); }];
    [self observe:UIApplicationDidReceiveMemoryWarningNotification block:^{
        double available = os_proc_available_memory() / 1073741824.0;
        if (lines) CUDiagRecordEventMessage("memory-warning", "%.2f GiB still available", available);
        else CUDiagRecord("memory warning (%.2f GiB still available)", available);
    }];
    [self observe:NSProcessInfoThermalStateDidChangeNotification block:^{
        const char *state = CUThermalName(NSProcessInfo.processInfo.thermalState);
        if (lines) CUDiagRecordEventMessage("thermal-state", "%s", state);
        else CUDiagRecord("thermal %s", state);
    }];
    [self observe:NSProcessInfoPowerStateDidChangeNotification block:^{
        const char *state = NSProcessInfo.processInfo.lowPowerModeEnabled ? "on" : "off";
        if (lines) CUDiagRecordEventMessage("low-power-mode", "%s", state);
        else CUDiagRecord("Low Power Mode %s", state);
    }];
#endif
}

#if TARGET_OS_IOS
static UIViewController *CUTopController(UIViewController *presenter) {
    UIViewController *top = presenter;
    while (top.presentedViewController && !top.presentedViewController.isBeingDismissed)
        top = top.presentedViewController;
    return top;
}

+ (void)presentShareSheetForFileURL:(NSURL *)file
                 fromViewController:(UIViewController *)presenter
                         sourceView:(UIView *)sourceView
                      barButtonItem:(UIBarButtonItem *)barButtonItem
                   discardAfterward:(BOOL)discard
                         completion:(void (^)(BOOL))completion {
    NSAssert(NSThread.isMainThread, @"Present the diagnostics share sheet on the main thread");
    UIActivityViewController *share = [[UIActivityViewController alloc] initWithActivityItems:@[file]
                                                                         applicationActivities:nil];
    void (^done)(BOOL) = [completion copy];
    share.completionWithItemsHandler = ^(UIActivityType type, BOOL completed, NSArray *items, NSError *failure) {
        (void)type;
        (void)items;
        (void)failure;
        if (discard) [CUDiagnosticsSession discardExport:file];
        if (done) done(completed);
    };
    UIPopoverPresentationController *popover = share.popoverPresentationController;
    if (barButtonItem) {
        popover.barButtonItem = barButtonItem;
    } else if (sourceView) {
        popover.sourceView = sourceView;
        popover.sourceRect = sourceView.bounds;
    } else {
        UIView *view = CUTopController(presenter).view;
        popover.sourceView = view;
        popover.sourceRect = CGRectMake(CGRectGetMidX(view.bounds), CGRectGetMidY(view.bounds), 0, 0);
        popover.permittedArrowDirections = 0;
    }
    [CUTopController(presenter) presentViewController:share animated:YES completion:nil];
}

- (void)presentShareSheetFromViewController:(UIViewController *)presenter
                                 sourceView:(UIView *)sourceView
                              barButtonItem:(UIBarButtonItem *)barButtonItem
                                       note:(NSString *)note
                                 completion:(void (^)(BOOL))completion {
    NSURL *report = [self exportReportWithNote:note error:nil];
    if (!report) {
        CUDiagnosticsConfiguration *c = _configuration;
        UIAlertController *alert = [UIAlertController
            alertControllerWithTitle:[c localizedString:@"CUDiagnostics.ExportFailedTitle"
                                           defaultValue:@"Could not export diagnostics"]
                             message:[c localizedString:@"CUDiagnostics.ExportFailedMessage"
                                           defaultValue:@"Check available storage, then try Export Diagnostics again."]
                      preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:[c localizedString:@"CUDiagnostics.OK" defaultValue:@"OK"]
                                                  style:UIAlertActionStyleCancel
                                                handler:nil]];
        [CUTopController(presenter) presentViewController:alert animated:YES completion:nil];
        if (completion) completion(NO);
        return;
    }
    [[self class] presentShareSheetForFileURL:report
                           fromViewController:presenter
                                   sourceView:sourceView
                                barButtonItem:barButtonItem
                             discardAfterward:YES
                                   completion:completion];
}
#endif
@end
