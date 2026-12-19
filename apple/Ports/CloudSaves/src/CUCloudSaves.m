// Generalized from NOLF2's iCloud saves (nolf2-ios runtime/kernel/src/sys/ios/
// ios_cloud_saves.mm) with FlatOut 2's localization and container key and
// Portal 2's provisioning-profile check.
#import "CUCloudSaves.h"

#import <CloudKit/CloudKit.h>
#import <QuartzCore/QuartzCore.h>

@implementation CUCloudSavesConfiguration
+ (instancetype)configurationWithSaveRoot:(NSURL *)root layout:(id<CUSaveLayout>)layout {
    CUCloudSavesConfiguration *config = [self new];
    config.saveRoot = root;
    config.layout = layout;
    return config;
}

- (instancetype)init {
    if ((self = [super init])) {
        _containerInfoPlistKey = @"CUCloudSavesContainer";
        _verifiesProvisioningProfile = YES;
        _recordName = @"game-saves-v1";
        _recordType = @"GameSaves";
        _defaultsPrefix = @"CU";
        _saveRoot = [NSURL fileURLWithPath:NSTemporaryDirectory()];
        _layout = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *__unused parts) { return YES; }];
        _codec = [CUPlistSaveArchive new];
        _installOptions = [CUSaveInstallOptions new];
        _maxArchiveBytes = 128 * 1024 * 1024;
        _settingsLocationName = @"Saves & Progression";
        _assetFilePrefix = @"Saves";
        _backgroundTaskName = @"Sync saves";
        _uploadInterval = 10;
        _retryDelay = 30;
    }
    return self;
}
@end

static BOOL ProfileListsContainer(NSString *container, BOOL simulatorAllowed) {
    NSString *path = [NSBundle.mainBundle pathForResource:@"embedded" ofType:@"mobileprovision"];
    // App Store and TestFlight installs carry no profile; their entitlements are the declared ones.
    // A Simulator build carries none either and is not signed for iCloud.
    if (!path) return cu_cloud_saves_signing_allows(TARGET_OS_SIMULATOR, simulatorAllowed, false, false);
    NSData *raw = [NSData dataWithContentsOfFile:path];
    NSData *open = [@"<?xml" dataUsingEncoding:NSASCIIStringEncoding];
    NSData *close = [@"</plist>" dataUsingEncoding:NSASCIIStringEncoding];
    NSRange start = raw ? [raw rangeOfData:open options:0 range:NSMakeRange(0, raw.length)] : NSMakeRange(NSNotFound, 0);
    if (start.location == NSNotFound) return NO;
    NSRange end = [raw rangeOfData:close options:0 range:NSMakeRange(start.location, raw.length - start.location)];
    if (end.location == NSNotFound) return NO;
    NSData *xml = [raw subdataWithRange:NSMakeRange(start.location, NSMaxRange(end) - start.location)];
    NSDictionary *profile = [NSPropertyListSerialization propertyListWithData:xml options:0 format:NULL error:NULL];
    id entitlements = [profile isKindOfClass:NSDictionary.class] ? profile[@"Entitlements"] : nil;
    id containers = [entitlements isKindOfClass:NSDictionary.class] ?
        entitlements[@"com.apple.developer.icloud-container-identifiers"] : nil;
    return cu_cloud_saves_signing_allows(TARGET_OS_SIMULATOR, simulatorAllowed, true,
        [containers isKindOfClass:NSArray.class] && [containers containsObject:container]);
}

static NSError *RecordError(NSError *error, CKRecordID *recordID) {
    return error.userInfo[CKPartialErrorsByItemIDKey][recordID] ?: error;
}

static BOOL IsCloudError(NSError *error, CKErrorCode code) {
    return [error.domain isEqual:CKErrorDomain] && error.code == code;
}

static NSString *SaveDateLabel(NSDate *date) {
    return [NSDateFormatter localizedStringFromDate:date dateStyle:NSDateFormatterMediumStyle
        timeStyle:NSDateFormatterShortStyle];
}

static CUCloudSaves *sharedSync;

@interface CUCloudSaves ()
@property(nonatomic, copy, nullable) NSString *container;
@property(nonatomic, strong, nullable) CKContainer *cloud;
@property(nonatomic, strong, nullable) CKOperation *operation;
@property(nonatomic, strong) CKRecordID *recordID;
@property(nonatomic, weak, nullable) UIViewController *presenter;
@property(nonatomic, strong, nullable) UIAlertController *waiting;
@property(nonatomic, copy, nullable) void (^proceed)(void);
@property(nonatomic, copy, nullable) CUSaveVersions *lastVersions;
@property(nonatomic, strong, nullable) NSUUID *request;
@property(nonatomic) BOOL canRestore, needsReview, checkedAvailability, available;
@property(nonatomic) CFTimeInterval nextCheck;
@property(nonatomic) UIBackgroundTaskIdentifier backgroundTask;
@end

@implementation CUCloudSaves
+ (CUCloudSaves *)shared { return sharedSync; }

+ (instancetype)setupWithConfiguration:(CUCloudSavesConfiguration *)configuration {
    sharedSync = [[self alloc] initWithConfiguration:configuration];
    return sharedSync;
}

- (instancetype)initWithConfiguration:(CUCloudSavesConfiguration *)configuration {
    if ((self = [super init])) {
        _configuration = configuration;
        _backgroundTask = UIBackgroundTaskInvalid;
        _recordID = [[CKRecordID alloc] initWithRecordName:configuration.recordName];
    }
    return self;
}

#pragma mark Configuration

- (NSString *)text:(NSString *)english {
    CUCloudSavesConfiguration *config = self.configuration;
    return [config.stringsBundle ?: NSBundle.mainBundle localizedStringForKey:english value:english
        table:config.stringsTable];
}

- (NSString *)enabledKey {
    return self.configuration.enabledDefaultsKey ?:
        [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSavesEnabled"];
}

- (NSString *)baselineKey {
    return self.configuration.baselineDefaultsKey ?:
        [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSavesBaseline"];
}

- (NSError *)syncError:(NSString *)message {
    NSString *domain = self.configuration.errorDomain ?:
        [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSaves"];
    return [NSError errorWithDomain:domain code:1 userInfo:@{NSLocalizedDescriptionKey:message}];
}

- (NSString *)errorLabel:(NSError *)error {
    if (!error) return nil;
    if (IsCloudError(error, CKErrorNotAuthenticated)) return [self text:@"Sign in to iCloud on this device to sync saves."];
    if (IsCloudError(error, CKErrorNetworkUnavailable) || IsCloudError(error, CKErrorNetworkFailure))
        return [self text:@"iCloud is offline. Check your connection and try again."];
    if (IsCloudError(error, CKErrorQuotaExceeded)) return [self text:@"iCloud storage is full. Free up space and try again."];
    return error.localizedDescription;
}

- (void)log:(NSString *)message {
    if (self.configuration.log) self.configuration.log(message);
    else NSLog(@"%@", message);
}

- (BOOL)availableInBuild {
    if (!self.checkedAvailability) {
        self.checkedAvailability = YES;
        CUCloudSavesConfiguration *config = self.configuration;
        NSString *container = config.containerIdentifier;
        if (!container) {
            id value = [NSBundle.mainBundle objectForInfoDictionaryKey:config.containerInfoPlistKey];
            if ([value isKindOfClass:NSString.class] && [value hasPrefix:@"iCloud."]) container = value;
        }
        if (container && config.verifiesProvisioningProfile &&
            !ProfileListsContainer(container, config.availableInSimulator)) {
            [self log:[NSString stringWithFormat:@"iCloud saves unavailable: this build is not signed for %@", container]];
            container = nil;
        }
        self.container = container;
        self.available = container != nil;
    }
    return self.available;
}

- (BOOL)enabled {
    return self.availableInBuild && [NSUserDefaults.standardUserDefaults boolForKey:self.enabledKey];
}

- (BOOL)busy { return self.request != nil; }

#pragma mark CloudKit

- (void)accountChanged:(NSNotification *)notification {
    dispatch_async(dispatch_get_main_queue(), ^{
        self.needsReview = YES;
        if (self.request) {
            [self.operation cancel];
            [self finish:[self syncError:[NSString stringWithFormat:
                [self text:@"Your iCloud account changed. Check iCloud Saves in %@ before syncing again."],
                [self text:self.configuration.settingsLocationName]]]];
        }
    });
}

- (void)prepareCloud {
    if (self.cloud) return;
    self.cloud = [CKContainer containerWithIdentifier:self.container];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(accountChanged:)
        name:CKAccountChangedNotification object:nil];
}

- (void)withOperation:(CKDatabaseOperation *)operation {
    self.operation = operation;
    operation.configuration.qualityOfService = self.presenter ? NSQualityOfServiceUserInitiated : NSQualityOfServiceUtility;
    operation.configuration.timeoutIntervalForRequest = 10;
    operation.configuration.timeoutIntervalForResource = 60;
    [self.cloud.privateCloudDatabase addOperation:operation];
}

- (void)fetchFields:(NSArray<NSString *> *)fields completion:(void (^)(CKRecord *, NSError *))completion {
    NSUUID *request = self.request;
    CKRecordID *recordID = self.recordID;
    CKFetchRecordsOperation *fetch = [[CKFetchRecordsOperation alloc] initWithRecordIDs:@[recordID]];
    fetch.desiredKeys = fields;
    fetch.fetchRecordsCompletionBlock = ^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request == request) completion(records[recordID], RecordError(error, recordID));
        });
    };
    [self withOperation:fetch];
}

- (void)afterWaiting:(void (^)(UIViewController *))action {
    UIAlertController *waiting = self.waiting;
    self.waiting = nil;
    __weak UIViewController *presenter = self.presenter;
    void (^show)(void) = ^{ action(presenter.viewIfLoaded.window ? presenter : nil); };
    if (waiting.presentingViewController) [waiting dismissViewControllerAnimated:YES completion:show];
    else show();
}

- (void)endBackgroundTask {
    UIBackgroundTaskIdentifier task = self.backgroundTask;
    self.backgroundTask = UIBackgroundTaskInvalid;
    if (task != UIBackgroundTaskInvalid) [UIApplication.sharedApplication endBackgroundTask:task];
}

- (void)finish:(NSError *)error {
    self.request = nil;
    self.operation = nil;
    [self endBackgroundTask];
    if (error) [self log:[NSString stringWithFormat:@"iCloud save sync failed: %@", error.localizedDescription]];
    if (!self.presenter) {
        if (error) self.nextCheck = CACurrentMediaTime() + self.configuration.retryDelay;
        self.waiting = nil;
        self.proceed = nil;
        return;
    }

    void (^proceed)(void) = self.proceed;
    self.proceed = nil;
    [self afterWaiting:^(UIViewController *presenter) {
        if (!presenter) return;
        if (!error && proceed) {
            proceed();
            return;
        }
        UIAlertController *alert = [UIAlertController
            alertControllerWithTitle:(error ? [self text:@"iCloud Saves"] : [self text:@"Saves synced"])
            message:([self errorLabel:error] ?: [self text:@"This device and iCloud are up to date."])
            preferredStyle:UIAlertControllerStyleAlert];
        if (error && proceed) {
            [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Play Offline"] style:UIAlertActionStyleDefault
                handler:^(UIAlertAction *__unused action) {
                    self.needsReview = YES;
                    proceed();
                }]];
        }
        [alert addAction:[UIAlertAction actionWithTitle:(error && proceed ? [self text:@"Cancel"] : [self text:@"OK"])
            style:UIAlertActionStyleCancel handler:nil]];
        if (!presenter.presentedViewController) [presenter presentViewController:alert animated:YES completion:nil];
    }];
    self.presenter = nil;
}

- (void)acknowledge:(NSString *)digest account:(NSString *)account versions:(CUSaveVersions *)versions {
    [NSUserDefaults.standardUserDefaults setObject:@{@"account":account, @"digest":digest} forKey:self.baselineKey];
    self.lastVersions = versions;
    self.needsReview = NO;
    [self finish:nil];
}

- (void)upload:(CUSaveFiles *)files digest:(NSString *)digest versions:(CUSaveVersions *)versions
       account:(NSString *)account replacing:(CKRecord *)remote {
    CUCloudSavesConfiguration *config = self.configuration;
    NSError *error = nil;
    NSURL *assetURL = [NSFileManager.defaultManager.temporaryDirectory URLByAppendingPathComponent:
        [NSString stringWithFormat:@"%@-%@.plist", config.assetFilePrefix, NSUUID.UUID.UUIDString]];
    id<CUSaveArchiveCodec> codec = config.codec;
    BOOL written = [codec respondsToSelector:@selector(writeFiles:dates:toURL:limit:error:)] ?
        [codec writeFiles:files dates:CUSaveVersionDates(versions) toURL:assetURL limit:config.maxArchiveBytes error:&error] :
        [codec writeFiles:files toURL:assetURL limit:config.maxArchiveBytes error:&error];
    if (!written) {
        [self finish:error ?: [self syncError:[self text:@"The local save snapshot could not be prepared."]]];
        return;
    }

    CKRecord *record = remote ?: [[CKRecord alloc] initWithRecordType:config.recordType recordID:self.recordID];
    record[@"archive"] = [[CKAsset alloc] initWithFileURL:assetURL];
    record[@"digest"] = digest;
    record[@"device"] = UIDevice.currentDevice.model;
    record[@"savedAt"] = CUSaveLatestDate(versions) ?: NSDate.date;
    CKModifyRecordsOperation *save = [[CKModifyRecordsOperation alloc] initWithRecordsToSave:@[record]
        recordIDsToDelete:nil];
    // Another device may publish between the fetch, the choice and this upload.
    save.savePolicy = CKRecordSaveIfServerRecordUnchanged;
    NSUUID *request = self.request;
    save.completionBlock = ^{ [NSFileManager.defaultManager removeItemAtURL:assetURL error:nil]; };
    save.modifyRecordsCompletionBlock = ^(NSArray<CKRecord *> *saved, NSArray<CKRecordID *> *__unused deleted, NSError *failure) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request != request) return;
            NSError *error = RecordError(failure, self.recordID);
            if (IsCloudError(error, CKErrorServerRecordChanged)) {
                self.needsReview = YES;
                [self finish:[self syncError:[self text:
                    @"The iCloud copy changed during sync. Check iCloud Saves again to review the latest copy."]]];
            } else if (error || !saved.count) {
                [self finish:error ?: [self syncError:[self text:@"iCloud could not confirm the upload."]]];
            } else {
                [self log:[NSString stringWithFormat:@"iCloud saves uploaded (%lu files)", (unsigned long)files.count]];
                [self acknowledge:digest account:account versions:versions];
            }
        });
    };
    [self withOperation:save];
}

- (void)readArchiveFor:(CKRecord *)remote completion:(void (^)(CUSaveFiles *, CUSaveDates *, NSError *))completion {
    CUCloudSavesConfiguration *config = self.configuration;
    [self fetchFields:@[@"archive", @"digest"] completion:^(CKRecord *record, NSError *error) {
        if (error || ![record.recordChangeTag isEqual:remote.recordChangeTag]) {
            completion(nil, nil, error ?: [self syncError:[self text:@"The iCloud copy changed during sync. Check iCloud Saves again."]]);
            return;
        }
        CKAsset *asset = record[@"archive"];
        NSError *failure = nil;
        CUSaveDates *dates = nil;
        id<CUSaveArchiveCodec> codec = config.codec;
        CUSaveFiles *files = !asset.fileURL ? nil :
            [codec respondsToSelector:@selector(readURL:limit:dates:error:)] ?
            [codec readURL:asset.fileURL limit:config.maxArchiveBytes dates:&dates error:&failure] :
            [codec readURL:asset.fileURL limit:config.maxArchiveBytes error:&failure];
        if (files && ![config.layout acceptsFiles:files]) {
            files = nil;
            CUSaveInvalidSnapshot(&failure);
        }
        if (!files || ![[config.codec digestOfFiles:files] isEqual:remote[@"digest"]]) {
            completion(nil, nil, failure ?: [self syncError:[self text:@"The iCloud save snapshot could not be verified."]]);
            return;
        }
        completion(files, dates, nil);
    }];
}

- (void)download:(CKRecord *)remote account:(NSString *)account keepingBackup:(BOOL)keepBackup {
    if (!self.canRestore) {
        self.needsReview = YES;
        [self finish:[self syncError:[self text:@"Close and reopen the app to load the iCloud saves before the game starts."]]];
        return;
    }
    CUCloudSavesConfiguration *config = self.configuration;
    [self readArchiveFor:remote completion:^(CUSaveFiles *files, CUSaveDates *dates, NSError *error) {
        NSError *failure = error;
        CUSaveInstall action = keepBackup ? CUSaveInstallReplaceWithBackup : CUSaveInstallReplace;
        if (!files || !CUSaveInstallFilesWithDates(config.saveRoot, files, dates, action, config.layout,
                                                   config.installOptions, &failure)) {
            [self finish:failure ?: [self syncError:[self text:@"The iCloud saves could not be installed."]]];
            return;
        }
        [self log:[NSString stringWithFormat:@"iCloud saves downloaded (%lu files)", (unsigned long)files.count]];
        [self acknowledge:remote[@"digest"] account:account
                 versions:[config.layout versionsAtRoot:config.saveRoot error:nil] ?: @{}];
    }];
}

- (void)chooseBetween:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
               remote:(CKRecord *)remote account:(NSString *)account {
    if (self.configuration.merge && self.canRestore) {
        [self merge:local versions:versions digest:digest remote:remote account:account];
    } else {
        [self askBetween:local versions:versions digest:digest remote:remote account:account];
    }
}

// Both changed and the game combines them: install the combined copy here, then publish it.
- (void)merge:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
       remote:(CKRecord *)remote account:(NSString *)account {
    CUCloudSavesConfiguration *config = self.configuration;
    NSUUID *request = self.request;
    [self readArchiveFor:remote completion:^(CUSaveFiles *remoteFiles, CUSaveDates *__unused dates, NSError *error) {
        if (self.request != request) return;
        if (!remoteFiles) {
            [self finish:error ?: [self syncError:[self text:@"The iCloud saves could not be read."]]];
            return;
        }
        NSDate *remoteDate = remote[@"savedAt"] ?: remote.modificationDate;
        CUSaveFiles *merged = config.merge(local, CUSaveLatestDate(versions), remoteFiles, remoteDate);
        if (!merged) {
            [self askBetween:local versions:versions digest:digest remote:remote account:account];
            return;
        }
        NSError *failure = nil;
        if (![config.layout acceptsFiles:merged]) {
            CUSaveInvalidSnapshot(&failure);
            [self finish:failure];
            return;
        }
        NSString *mergedDigest = [config.codec digestOfFiles:merged];
        if (![mergedDigest isEqual:digest] &&
            !CUSaveInstallFiles(config.saveRoot, merged, CUSaveInstallReplace, config.layout, config.installOptions,
                                &failure)) {
            [self finish:failure ?: [self syncError:[self text:@"The combined saves could not be installed."]]];
            return;
        }
        CUSaveVersions *mergedVersions = [config.layout versionsAtRoot:config.saveRoot error:nil] ?: @{};
        [self log:[NSString stringWithFormat:@"iCloud saves combined with this device's (%lu files)",
                   (unsigned long)merged.count]];
        if ([mergedDigest isEqual:remote[@"digest"]]) {
            [self acknowledge:mergedDigest account:account versions:mergedVersions];
        } else {
            [self upload:merged digest:mergedDigest versions:mergedVersions account:account replacing:remote];
        }
    }];
}

- (void)askBetween:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
            remote:(CKRecord *)remote account:(NSString *)account {
    self.needsReview = YES;
    if (!self.presenter) {
        [self finish:nil];
        return;
    }
    if (!self.canRestore) {
        [self finish:[self syncError:[self text:@"This device and iCloud have different saves. Close and reopen the app to choose a copy."]]];
        return;
    }
    CUCloudSavesConfiguration *config = self.configuration;
    NSDate *localDate = CUSaveLatestDate(versions);
    NSDate *remoteDate = remote[@"savedAt"] ?: remote.modificationDate;
    NSString *device = remote[@"device"] ?: [self text:@"another device"];
    NSString *message = [NSString stringWithFormat:
        [self text:@"This device · %@\niCloud (%@) · %@\n\nThe copy you choose will sync to your other devices."],
        localDate ? SaveDateLabel(localDate) : [self text:@"No saves"], device,
        remoteDate ? SaveDateLabel(remoteDate) : [self text:@"Date unavailable"]];
    NSUUID *request = self.request;
    [self afterWaiting:^(UIViewController *presenter) {
        if (self.request != request) return;
        if (!presenter) {
            [self finish:nil];
            return;
        }
        UIAlertController *alert = [UIAlertController alertControllerWithTitle:[self text:@"Which saves should iCloud use?"]
            message:message preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Keep This Device"] style:UIAlertActionStyleDefault
            handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                // Keep the iCloud copy the player chose not to use.
                [self readArchiveFor:remote completion:^(CUSaveFiles *files, CUSaveDates *dates, NSError *error) {
                    NSError *failure = error;
                    if (!files || !CUSaveInstallFilesWithDates(config.saveRoot, files, dates, CUSaveInstallBackup,
                                                               config.layout, config.installOptions, &failure)) {
                        [self finish:failure ?: [self syncError:[self text:@"The previous iCloud saves could not be backed up."]]];
                        return;
                    }
                    [self upload:local digest:digest versions:versions account:account replacing:remote];
                }];
            }]];
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Use iCloud Copy"] style:UIAlertActionStyleDefault
            handler:^(UIAlertAction *__unused action) {
                if (self.request == request) [self download:remote account:account keepingBackup:YES];
            }]];
        void (^proceed)(void) = self.proceed;
        [alert addAction:[UIAlertAction actionWithTitle:(proceed ? [self text:@"Play Offline"] : [self text:@"Cancel"])
            style:UIAlertActionStyleCancel handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                self.request = nil;
                self.operation = nil;
                self.presenter = nil;
                self.proceed = nil;
                if (proceed) proceed();
            }]];
        [presenter presentViewController:alert animated:YES completion:nil];
    }];
}

- (void)startFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore
     allowAccountChange:(BOOL)allowAccountChange proceed:(void (^)(void))proceed {
    if (self.request || !self.enabled) return;
    [self prepareCloud];
    CUCloudSavesConfiguration *config = self.configuration;
    self.request = [NSUUID UUID];
    self.canRestore = canRestore;
    self.presenter = presenter;
    self.proceed = proceed;
    NSError *error = nil;
    CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:&error];
    CUSaveFiles *local = versions ? [config.layout captureAtRoot:config.saveRoot versions:versions
        limit:config.maxArchiveBytes error:&error] : nil;
    if (!local) {
        [self finish:error ?: [self syncError:[self text:@"This device’s saves could not be read."]]];
        return;
    }

    NSString *digest = [config.codec digestOfFiles:local];
    NSDictionary *baseline = [NSUserDefaults.standardUserDefaults dictionaryForKey:self.baselineKey];
    NSUUID *request = self.request;
    if (presenter) {
        self.waiting = [UIAlertController alertControllerWithTitle:[self text:@"Syncing iCloud Saves"] message:nil
            preferredStyle:UIAlertControllerStyleAlert];
        [self.waiting addAction:[UIAlertAction actionWithTitle:(proceed ? [self text:@"Play Offline"] : [self text:@"Cancel"])
            style:UIAlertActionStyleCancel handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                self.presenter = nil;
                [self.operation cancel];
                [self finish:nil];
                if (proceed) {
                    self.needsReview = YES;
                    proceed();
                }
            }]];
        [presenter presentViewController:self.waiting animated:YES completion:nil];
    }
    [self.cloud fetchUserRecordIDWithCompletionHandler:^(CKRecordID *user, NSError *failure) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request != request) return;
            if (!user || failure) {
                [self finish:failure ?: [self syncError:[self text:@"Sign in to iCloud to sync saves."]]];
                return;
            }
            NSString *account = user.recordName;
            id previous = [baseline[@"account"] isKindOfClass:NSString.class] ? baseline[@"account"] : nil;
            BOOL accountChanged = previous && ![previous isEqual:account];
            if (accountChanged && !allowAccountChange && !config.followsAccountChanges) {
                self.needsReview = YES;
                [self finish:[self syncError:[NSString stringWithFormat:
                    [self text:@"Your iCloud account changed. To switch accounts, open %@, then turn iCloud Saves off and back on."],
                    [self text:config.settingsLocationName]]]];
                return;
            }
            id stored = accountChanged ? nil : baseline[@"digest"];
            NSString *base = [stored isKindOfClass:NSString.class] ? stored : nil;
            [self fetchFields:@[@"digest", @"device", @"savedAt"] completion:^(CKRecord *remote, NSError *error) {
                if (error && !IsCloudError(error, CKErrorUnknownItem)) {
                    [self finish:error];
                    return;
                }
                NSString *cloudDigest = remote[@"digest"];
                if (remote && (![cloudDigest isKindOfClass:NSString.class] || cloudDigest.length != 64)) {
                    [self finish:[self syncError:[self text:@"This version of the game cannot read the iCloud saves."]]];
                    return;
                }
                const BOOL hasLocal = [config.layout respondsToSelector:@selector(hasSavesInFiles:)] ?
                    [config.layout hasSavesInFiles:local] : local.count != 0;
                switch (cu_save_choose(digest.UTF8String, hasLocal, cloudDigest.UTF8String, base.UTF8String)) {
                    case CU_SAVE_ACTION_CURRENT:
                        [self acknowledge:digest account:account versions:versions];
                        break;
                    case CU_SAVE_ACTION_UPLOAD:
                        [self upload:local digest:digest versions:versions account:account replacing:remote];
                        break;
                    case CU_SAVE_ACTION_DOWNLOAD:
                        [self download:remote account:account keepingBackup:NO];
                        break;
                    case CU_SAVE_ACTION_CHOOSE:
                        [self chooseBetween:local versions:versions digest:digest remote:remote account:account];
                        break;
                }
            }];
        });
    }];
}

#pragma mark Entry points

- (void)presentNotice:(NSString *)title message:(NSString *)message from:(UIViewController *)presenter {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:message
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"OK"] style:UIAlertActionStyleCancel handler:nil]];
    [presenter presentViewController:alert animated:YES completion:nil];
}

- (void)beforePlayFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore proceed:(void (^)(void))proceed {
    if (!self.enabled) {
        proceed();
        return;
    }
    if (presenter.presentedViewController) return;
    if (!self.request) {
        [self startFrom:presenter canRestore:canRestore allowAccountChange:NO proceed:proceed];
    } else if (!self.presenter) {
        [self presentNotice:[self text:@"iCloud upload in progress"]
                    message:[self text:@"Try Play again when the upload finishes."] from:presenter];
    }
}

- (void)manageFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore {
    if (self.request || presenter.presentedViewController) return;
    if (!self.availableInBuild) {
        [self presentNotice:[self text:@"iCloud Saves unavailable"]
                    message:[self text:@"Install a build signed with the iCloud capability to sync saves."] from:presenter];
        return;
    }
    BOOL enabled = self.enabled;
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:[self text:@"iCloud Saves"]
        message:enabled ? [self text:@"Sync is on for this device."] :
            [self text:self.configuration.enableDescription ?:
                @"Sync saved games across devices signed in to the same iCloud account."]
        preferredStyle:UIAlertControllerStyleAlert];
    __weak UIViewController *owner = presenter;
    __weak UIAlertController *prompt = alert;
    NSString *enabledKey = self.enabledKey;
    [alert addAction:[UIAlertAction actionWithTitle:(enabled ? [self text:@"Sync Now"] : [self text:@"Turn On"])
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
            [NSUserDefaults.standardUserDefaults setBool:YES forKey:enabledKey];
            // Let UIKit finish dismissing this prompt before showing sync progress.
            dispatch_async(dispatch_get_main_queue(), ^{
                UIViewController *controller = owner;
                id<UIViewControllerTransitionCoordinator> transition = prompt.transitionCoordinator;
                void (^start)(void) = ^{
                    if (controller.viewIfLoaded.window)
                        [self startFrom:controller canRestore:canRestore allowAccountChange:!enabled proceed:nil];
                };
                if (!transition || ![transition animateAlongsideTransition:nil completion:^(
                        id<UIViewControllerTransitionCoordinatorContext> __unused context) { start(); }]) start();
            });
        }]];
    if (enabled) {
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Turn Off on This Device"]
            style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
                [NSUserDefaults.standardUserDefaults setBool:NO forKey:enabledKey];
            }]];
    }
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Cancel"] style:UIAlertActionStyleCancel handler:nil]];
    [presenter presentViewController:alert animated:YES completion:nil];
}

- (void)uploadChangesInBackground:(BOOL)background {
    if (!self.enabled || self.needsReview || self.presenter) return;
    CUCloudSavesConfiguration *config = self.configuration;
    const CFTimeInterval now = CACurrentMediaTime();
    if (!background && now < self.nextCheck) return;
    self.nextCheck = now + config.uploadInterval;
    if (!self.request) {
        CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:nil];
        if (!versions || [versions isEqual:self.lastVersions]) return;
        NSDate *latest = config.settleInterval > 0 ? CUSaveLatestDate(versions) : nil;
        if (latest && -latest.timeIntervalSinceNow < config.settleInterval) {
            self.nextCheck = now + config.settleInterval + 1;
            return;
        }
    }
    if (background && self.backgroundTask == UIBackgroundTaskInvalid) {
        self.backgroundTask = [UIApplication.sharedApplication beginBackgroundTaskWithName:config.backgroundTaskName
            expirationHandler:^{
                [self.operation cancel];
                [self finish:[self syncError:[self text:@"The app was suspended before iCloud finished syncing."]]];
            }];
    }
    if (!self.request) [self startFrom:nil canRestore:NO allowAccountChange:NO proceed:nil];
}
@end

bool CUCloudSavesAvailable(void) { return sharedSync.availableInBuild; }

void CUCloudSavesUploadChanges(bool background) { [sharedSync uploadChangesInBackground:background]; }
