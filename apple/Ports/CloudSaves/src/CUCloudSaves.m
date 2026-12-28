// iCloud saves through CloudKit: localization, a configurable container key
// and a provisioning-profile check.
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
        _saveCountFormat = @"Saved games: %lu";
        _freshStartMarkerName = @".CUCloudSavesFreshStart";
        _offersRestore = YES;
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

static BOOL SameChangeTag(CKRecord *a, CKRecord *b) {
    // Records of the simulated store carry no change tag.
    return a && b && (a.recordChangeTag == b.recordChangeTag || [a.recordChangeTag isEqual:b.recordChangeTag]);
}

// "This Device and iCloud" publishes an erased record: its digest carries this prefix, so builds from before
// erased records refuse it ("cannot read the iCloud saves", a 64-character digest only) instead of installing
// the empty copy over a device's saves. The rest of the digest is the snapshot's own.
static NSString *const ErasedDigestPrefix = @"erased-";

static BOOL RecordErased(CKRecord *record) {
    id digest = record[@"digest"];
    return [digest isKindOfClass:NSString.class] && [digest hasPrefix:ErasedDigestPrefix];
}

// When the record's last erase happened ("This Device and iCloud"; every later upload copies it forward), and
// on which device.
static NSDate *RecordErasedAt(CKRecord *record) {
    id date = record[@"erasedAt"];
    return [date isKindOfClass:NSDate.class] ? date : nil;
}

static NSString *RecordErasedBy(CKRecord *record) {
    id device = record[@"erasedBy"];
    return [device isKindOfClass:NSString.class] ? device : nil;
}

// The snapshot digest of a record, erased or not (nil when it has none).
static NSString *RecordDigest(CKRecord *record) {
    id digest = record[@"digest"];
    if (![digest isKindOfClass:NSString.class]) return nil;
    return [digest hasPrefix:ErasedDigestPrefix] ? [digest substringFromIndex:ErasedDigestPrefix.length] : digest;
}

#pragma mark Record stores

typedef void (^CURecordsCompletion)(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error);
typedef void (^CURecordCompletion)(CKRecord *record, NSError *error);

// Where the record lives. Completions may run on any queue. A missing record is
// left out of `records` without an error.
@protocol CURecordStore <NSObject>
- (void)fetchAccount:(void (^)(NSString *account, NSError *error))completion;
- (nullable CKOperation *)fetch:(NSArray<CKRecordID *> *)recordIDs fields:(nullable NSArray<NSString *> *)fields
                  userInitiated:(BOOL)userInitiated completion:(CURecordsCompletion)completion;
// `ifUnchanged`: refuse when the server's record changed since `record` was fetched.
- (nullable CKOperation *)save:(CKRecord *)record ifUnchanged:(BOOL)ifUnchanged userInitiated:(BOOL)userInitiated
                    completion:(CURecordCompletion)completion;
// Deleting a missing record succeeds.
- (nullable CKOperation *)remove:(CKRecordID *)recordID userInitiated:(BOOL)userInitiated
                      completion:(void (^)(NSError *_Nullable error))completion;
@end

@interface CUCloudKitStore : NSObject <CURecordStore>
@property(nonatomic, strong) CKContainer *container;
@end

@implementation CUCloudKitStore
- (void)fetchAccount:(void (^)(NSString *, NSError *))completion {
    [self.container fetchUserRecordIDWithCompletionHandler:^(CKRecordID *user, NSError *error) {
        completion(user.recordName, error);
    }];
}

- (void)run:(CKDatabaseOperation *)operation userInitiated:(BOOL)userInitiated {
    operation.configuration.qualityOfService = userInitiated ? NSQualityOfServiceUserInitiated : NSQualityOfServiceUtility;
    operation.configuration.timeoutIntervalForRequest = 10;
    operation.configuration.timeoutIntervalForResource = 60;
    [self.container.privateCloudDatabase addOperation:operation];
}

- (CKOperation *)fetch:(NSArray<CKRecordID *> *)recordIDs fields:(NSArray<NSString *> *)fields
         userInitiated:(BOOL)userInitiated completion:(CURecordsCompletion)completion {
    CKFetchRecordsOperation *fetch = [[CKFetchRecordsOperation alloc] initWithRecordIDs:recordIDs];
    fetch.desiredKeys = fields;
    fetch.fetchRecordsCompletionBlock = ^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
        // A partial failure of missing records only is a success without them.
        if (IsCloudError(error, CKErrorPartialFailure)) {
            NSDictionary *items = error.userInfo[CKPartialErrorsByItemIDKey];
            NSError *other = nil;
            for (NSError *item in [items allValues])
                if (!IsCloudError(item, CKErrorUnknownItem)) other = item;
            error = other;
        } else if (IsCloudError(error, CKErrorUnknownItem)) {
            error = nil;
        }
        completion(records ?: @{}, error);
    };
    [self run:fetch userInitiated:userInitiated];
    return fetch;
}

- (CKOperation *)save:(CKRecord *)record ifUnchanged:(BOOL)ifUnchanged userInitiated:(BOOL)userInitiated
           completion:(CURecordCompletion)completion {
    CKModifyRecordsOperation *save = [[CKModifyRecordsOperation alloc] initWithRecordsToSave:@[record]
        recordIDsToDelete:nil];
    save.savePolicy = ifUnchanged ? CKRecordSaveIfServerRecordUnchanged : CKRecordSaveAllKeys;
    CKRecordID *recordID = record.recordID;
    save.modifyRecordsCompletionBlock = ^(NSArray<CKRecord *> *saved, NSArray<CKRecordID *> *__unused deleted, NSError *error) {
        completion(saved.firstObject, RecordError(error, recordID));
    };
    [self run:save userInitiated:userInitiated];
    return save;
}

- (CKOperation *)remove:(CKRecordID *)recordID userInitiated:(BOOL)userInitiated completion:(void (^)(NSError *))completion {
    CKModifyRecordsOperation *remove = [[CKModifyRecordsOperation alloc] initWithRecordsToSave:nil
        recordIDsToDelete:@[recordID]];
    remove.modifyRecordsCompletionBlock = ^(NSArray<CKRecord *> *__unused saved, NSArray<CKRecordID *> *__unused deleted,
                                            NSError *error) {
        error = RecordError(error, recordID);
        completion(IsCloudError(error, CKErrorUnknownItem) ? nil : error);
    };
    [self run:remove userInitiated:userInitiated];
    return remove;
}
@end

// Simulator UI tests: each record is "<name>.plist" (type, digest, device,
// savedAt) beside its archive "<name>.archive".
@interface CUFolderStore : NSObject <CURecordStore>
@property(nonatomic, copy) NSURL *directory;
@end

@implementation CUFolderStore
- (void)later:(dispatch_block_t)block {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.3 * NSEC_PER_SEC)),
                   dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), block);
}

- (NSURL *)fileFor:(CKRecordID *)recordID extension:(NSString *)extension {
    return [[self.directory URLByAppendingPathComponent:recordID.recordName] URLByAppendingPathExtension:extension];
}

- (void)fetchAccount:(void (^)(NSString *, NSError *))completion {
    [self later:^{ completion(@"_simulated", nil); }];
}

- (CKOperation *)fetch:(NSArray<CKRecordID *> *)recordIDs fields:(NSArray<NSString *> *)fields
         userInitiated:(BOOL)__unused userInitiated completion:(CURecordsCompletion)completion {
    [self later:^{
        NSMutableDictionary<CKRecordID *, CKRecord *> *records = [NSMutableDictionary dictionary];
        for (CKRecordID *recordID in recordIDs) {
            NSDictionary *stored = [NSDictionary dictionaryWithContentsOfURL:[self fileFor:recordID extension:@"plist"]];
            if (![stored[@"type"] isKindOfClass:NSString.class]) continue;
            CKRecord *record = [[CKRecord alloc] initWithRecordType:stored[@"type"] recordID:recordID];
            for (NSString *key in @[@"digest", @"device", @"savedAt", @"erasedAt", @"erasedBy"])
                if ((!fields || [fields containsObject:key]) && stored[key]) record[key] = stored[key];
            NSURL *archive = [self fileFor:recordID extension:@"archive"];
            if ((!fields || [fields containsObject:@"archive"]) &&
                [NSFileManager.defaultManager fileExistsAtPath:archive.path])
                record[@"archive"] = [[CKAsset alloc] initWithFileURL:archive];
            records[recordID] = record;
        }
        completion(records, nil);
    }];
    return nil;
}

- (CKOperation *)save:(CKRecord *)record ifUnchanged:(BOOL)__unused ifUnchanged userInitiated:(BOOL)__unused userInitiated
           completion:(CURecordCompletion)completion {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSError *error = nil;
    NSURL *archive = [self fileFor:record.recordID extension:@"archive"];
    NSURL *staged = [archive URLByAppendingPathExtension:@"new"];
    CKAsset *asset = record[@"archive"];
    [fm removeItemAtURL:staged error:nil];
    BOOL ok = [fm createDirectoryAtURL:self.directory withIntermediateDirectories:YES attributes:nil error:&error] &&
        (!asset.fileURL || ([fm copyItemAtURL:asset.fileURL toURL:staged error:&error] &&
                            ([fm removeItemAtURL:archive error:nil] || YES) &&
                            [fm moveItemAtURL:staged toURL:archive error:&error]));
    NSMutableDictionary *stored = [NSMutableDictionary dictionaryWithObject:record.recordType forKey:@"type"];
    for (NSString *key in @[@"digest", @"device", @"savedAt", @"erasedAt", @"erasedBy"])
        if (record[key]) stored[key] = record[key];
    if (ok) ok = [stored writeToURL:[self fileFor:record.recordID extension:@"plist"] error:&error];
    [self later:^{ completion(ok ? record : nil, ok ? nil : error); }];
    return nil;
}

- (CKOperation *)remove:(CKRecordID *)recordID userInitiated:(BOOL)__unused userInitiated
             completion:(void (^)(NSError *))completion {
    for (NSString *extension in @[@"plist", @"archive"])
        [NSFileManager.defaultManager removeItemAtURL:[self fileFor:recordID extension:extension] error:nil];
    [self later:^{ completion(nil); }];
    return nil;
}
@end

// Built-in translations of the restore offer and Erase Saved Games, used when the app's strings
// table has none (English text is the key). The app's own table always wins.
static NSDictionary<NSString *, NSDictionary<NSString *, NSString *> *> *BuiltInStrings(void) {
    static NSDictionary *strings;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        strings = @{
            @"cs": @{
                @"Erase Saved Games": @"Smazat uložené hry",
                @"Checking iCloud for Saves": @"Hledání uložených her na iCloudu",
                @"Saves Found in iCloud": @"Na iCloudu jsou uložené hry",
                @"From %@, %@": @"Zařízení: %@, %@",
                @"Previous sync from %@, %@": @"Předchozí synchronizace – zařízení: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"Obnovit nainstaluje tyto uložené hry a zapne Uložené hry na iCloudu. Začít znovu ponechá kopii na iCloudu a Uložené hry na iCloudu na tomto zařízení nechá vypnuté.",
                @"Restore": @"Obnovit",
                @"Start Fresh": @"Začít znovu",
                @"Play Offline": @"Hrát offline",
                @"another device": @"jiné zařízení",
                @"Date unavailable": @"Datum není k dispozici",
                @"Erase Saved Games?": @"Smazat uložené hry?",
                @"Erase…": @"Smazat…",
                @"Erase": @"Smazat",
                @"Erase the iCloud Copy Too?": @"Smazat i kopii na iCloudu?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"„Jen toto zařízení“ ji ponechá pro vaše další zařízení a vypne zde Uložené hry na iCloudu. Při volbě „Toto zařízení a iCloud“ se vaše další zařízení před smazáním svých uložených her zeptají.",
                @"Cancel": @"Zrušit",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Hra se vrátí do stavu po instalaci: její uložené hry a nastavení budou smazány. Nastavení spouštěče zůstanou.",
                @"This Device Only": @"Jen toto zařízení",
                @"This Device and iCloud": @"Toto zařízení a iCloud",
                @"Erasing Saved Games": @"Mazání uložených her",
                @"Saved Games Erased": @"Uložené hry smazány",
                @"Saved Games Not Erased": @"Uložené hry nebyly smazány",
                @"Use the New Game": @"Použít novou hru",
                @"iCloud now holds a newer game from %@, %@.": @"Na iCloudu je teď novější hra ze zařízení %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"„Použít novou hru“ nahradí uložené hry tohoto zařízení (zůstanou zde jako záloha). „Ponechat uložené hry tohoto zařízení“ je místo toho nahraje na iCloud.",
                @"Restore Erased Saves": @"Obnovit smazané uložené hry",
                @"Restore Erased Saves?": @"Obnovit smazané uložené hry?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Obnovení nahradí uložené hry tohoto zařízení (zůstanou jako záloha na tomto zařízení) a zapne Uložené hry na iCloudu.",
                @"No erased saves were found in iCloud.": @"Na iCloudu nebyly nalezeny žádné smazané uložené hry.",
                @"Erase Saved Games Here Too?": @"Smazat uložené hry i zde?",
                @"Saved games were erased on %@, %@.": @"Uložené hry byly smazány na zařízení %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"„Smazat toto zařízení“ ho vrátí do stavu po instalaci. „Ponechat uložené hry tohoto zařízení“ je místo toho nahraje na iCloud.",
                @"Erase This Device": @"Smazat toto zařízení",
                @"Keep This Device’s Saves": @"Ponechat uložené hry tohoto zařízení",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Uložené hry byly smazány na jiném zařízení. Chcete-li zvolit, zda je smazat i zde, zavřete a znovu otevřete aplikaci.",
                @"Try again when the upload finishes.": @"Zkuste to znovu, až nahrávání skončí.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud si svou kopii ponechá a Uložené hry na iCloudu jsou na tomto zařízení vypnuté. Chcete-li znovu synchronizovat, zapněte je v části %@.",
                @"This device starts fresh.": @"Toto zařízení začíná znovu.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Smazáno zde i na iCloudu. Vaše další zařízení se před smazáním svých uložených her zeptají. Vrátit to můžete volbou Uložené hry na iCloudu → Obnovit smazané uložené hry.",
                @"This device’s saves could not be erased.": @"Uložené hry tohoto zařízení se nepodařilo smazat.",
                @"This device’s saves could not be read.": @"Uložené hry tohoto zařízení se nepodařilo načíst.",
                @"Close and reopen the app to erase saves before the game starts.": @"Chcete-li smazat uložené hry před spuštěním hry, zavřete a znovu otevřete aplikaci.",
                @"Sign in to iCloud to sync saves.": @"Pro synchronizaci uložených her se přihlaste k iCloudu.",
                @"Saved games: %lu": @"Uložené hry: %lu",
            },
            @"de": @{
                @"Erase Saved Games": @"Spielstände löschen",
                @"Checking iCloud for Saves": @"Suche nach Spielständen in iCloud",
                @"Saves Found in iCloud": @"Spielstände in iCloud gefunden",
                @"From %@, %@": @"Gerät: %@, %@",
                @"Previous sync from %@, %@": @"Vorherige Synchronisierung – Gerät: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"„Wiederherstellen“ installiert diese Spielstände und schaltet iCloud-Spielstände ein. „Neu beginnen“ behält die iCloud-Kopie und lässt iCloud-Spielstände auf diesem Gerät aus.",
                @"Restore": @"Wiederherstellen",
                @"Start Fresh": @"Neu beginnen",
                @"Play Offline": @"Offline spielen",
                @"another device": @"anderes Gerät",
                @"Date unavailable": @"Datum nicht verfügbar",
                @"Erase Saved Games?": @"Spielstände löschen?",
                @"Erase…": @"Löschen…",
                @"Erase": @"Löschen",
                @"Erase the iCloud Copy Too?": @"Auch die iCloud-Kopie löschen?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"„Nur dieses Gerät“ behält sie für deine anderen Geräte und schaltet iCloud-Spielstände hier aus. Bei „Dieses Gerät und iCloud“ fragen deine anderen Geräte, bevor sie ihre Spielstände löschen.",
                @"Cancel": @"Abbrechen",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Das Spiel wird auf den Zustand nach der Installation zurückgesetzt: Spielstände und Einstellungen werden gelöscht. Die Einstellungen des Starters bleiben erhalten.",
                @"This Device Only": @"Nur dieses Gerät",
                @"This Device and iCloud": @"Dieses Gerät und iCloud",
                @"Erasing Saved Games": @"Spielstände werden gelöscht",
                @"Saved Games Erased": @"Spielstände gelöscht",
                @"Saved Games Not Erased": @"Spielstände nicht gelöscht",
                @"Use the New Game": @"Neues Spiel verwenden",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud enthält jetzt ein neueres Spiel von %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"„Neues Spiel verwenden“ ersetzt die Spielstände dieses Geräts (sie bleiben hier als Sicherung). „Spielstände dieses Geräts behalten“ lädt sie stattdessen in iCloud hoch.",
                @"Restore Erased Saves": @"Gelöschte Spielstände wiederherstellen",
                @"Restore Erased Saves?": @"Gelöschte Spielstände wiederherstellen?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Die Wiederherstellung ersetzt die Spielstände dieses Geräts (sie bleiben als Sicherung auf diesem Gerät) und schaltet iCloud-Spielstände ein.",
                @"No erased saves were found in iCloud.": @"In iCloud wurden keine gelöschten Spielstände gefunden.",
                @"Erase Saved Games Here Too?": @"Spielstände auch hier löschen?",
                @"Saved games were erased on %@, %@.": @"Die Spielstände wurden auf %@ gelöscht, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"„Dieses Gerät löschen“ setzt es auf den Zustand nach der Installation zurück. „Spielstände dieses Geräts behalten“ lädt sie stattdessen in iCloud hoch.",
                @"Erase This Device": @"Dieses Gerät löschen",
                @"Keep This Device’s Saves": @"Spielstände dieses Geräts behalten",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Die Spielstände wurden auf einem anderen Gerät gelöscht. Schließe die App und öffne sie erneut, um zu wählen, ob sie auch hier gelöscht werden.",
                @"Try again when the upload finishes.": @"Versuche es erneut, wenn der Upload abgeschlossen ist.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud behält seine Kopie, und iCloud-Spielstände sind auf diesem Gerät jetzt aus. Um wieder zu synchronisieren, schalte sie unter %@ wieder ein.",
                @"This device starts fresh.": @"Dieses Gerät beginnt neu.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Hier und in iCloud gelöscht. Deine anderen Geräte fragen, bevor sie ihre Spielstände löschen. Rückgängig machen: iCloud-Spielstände → Gelöschte Spielstände wiederherstellen.",
                @"This device’s saves could not be erased.": @"Die Spielstände dieses Geräts konnten nicht gelöscht werden.",
                @"This device’s saves could not be read.": @"Die Spielstände dieses Geräts konnten nicht gelesen werden.",
                @"Close and reopen the app to erase saves before the game starts.": @"Schließe die App und öffne sie erneut, um Spielstände vor dem Spielstart zu löschen.",
                @"Sign in to iCloud to sync saves.": @"Melde dich bei iCloud an, um Spielstände zu synchronisieren.",
                @"Saved games: %lu": @"Spielstände: %lu",
            },
            @"es": @{
                @"Erase Saved Games": @"Borrar partidas guardadas",
                @"Checking iCloud for Saves": @"Buscando partidas en iCloud",
                @"Saves Found in iCloud": @"Partidas encontradas en iCloud",
                @"From %@, %@": @"Dispositivo: %@, %@",
                @"Previous sync from %@, %@": @"Sincronización anterior. Dispositivo: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"Restaurar instala estas partidas y activa Partidas en iCloud. Empezar de cero conserva la copia de iCloud y deja Partidas en iCloud desactivado en este dispositivo.",
                @"Restore": @"Restaurar",
                @"Start Fresh": @"Empezar de cero",
                @"Play Offline": @"Jugar sin conexión",
                @"another device": @"otro dispositivo",
                @"Date unavailable": @"Fecha no disponible",
                @"Erase Saved Games?": @"¿Borrar partidas guardadas?",
                @"Erase…": @"Borrar…",
                @"Erase": @"Borrar",
                @"Erase the iCloud Copy Too?": @"¿Borrar también la copia de iCloud?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"«Solo este dispositivo» la conserva para tus otros dispositivos y desactiva aquí Partidas en iCloud. Con «Este dispositivo e iCloud», tus otros dispositivos preguntarán antes de borrar sus partidas.",
                @"Cancel": @"Cancelar",
                @"OK": @"Aceptar",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"El juego vuelve al estado de una instalación nueva: se borran sus partidas guardadas y sus ajustes. Los ajustes del lanzador se conservan.",
                @"This Device Only": @"Solo este dispositivo",
                @"This Device and iCloud": @"Este dispositivo e iCloud",
                @"Erasing Saved Games": @"Borrando partidas guardadas",
                @"Saved Games Erased": @"Partidas guardadas borradas",
                @"Saved Games Not Erased": @"No se borraron las partidas guardadas",
                @"Use the New Game": @"Usar la nueva partida",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud tiene ahora una partida más reciente de %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"«Usar la nueva partida» reemplaza las partidas de este dispositivo (se guardan aquí como copia de seguridad). «Conservar las partidas de este dispositivo» las sube a iCloud en su lugar.",
                @"Restore Erased Saves": @"Restaurar partidas borradas",
                @"Restore Erased Saves?": @"¿Restaurar partidas borradas?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Restaurar reemplaza las partidas de este dispositivo (se guardan como copia de seguridad en este dispositivo) y activa Partidas en iCloud.",
                @"No erased saves were found in iCloud.": @"No se encontraron partidas borradas en iCloud.",
                @"Erase Saved Games Here Too?": @"¿Borrar también aquí las partidas guardadas?",
                @"Saved games were erased on %@, %@.": @"Las partidas guardadas se borraron en %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"«Borrar este dispositivo» lo devuelve al estado de una instalación nueva. «Conservar las partidas de este dispositivo» las sube a iCloud en su lugar.",
                @"Erase This Device": @"Borrar este dispositivo",
                @"Keep This Device’s Saves": @"Conservar las partidas de este dispositivo",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Las partidas guardadas se borraron en otro dispositivo. Cierra y vuelve a abrir la app para elegir si borrarlas también aquí.",
                @"Try again when the upload finishes.": @"Inténtalo de nuevo cuando termine la subida.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud conserva su copia y Partidas en iCloud está desactivado en este dispositivo. Para volver a sincronizar, actívalo de nuevo en %@.",
                @"This device starts fresh.": @"Este dispositivo empieza de cero.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Borrado aquí y en iCloud. Tus otros dispositivos preguntarán antes de borrar sus partidas. Para deshacerlo, elige Partidas en iCloud → Restaurar partidas borradas.",
                @"This device’s saves could not be erased.": @"No se pudieron borrar las partidas de este dispositivo.",
                @"This device’s saves could not be read.": @"No se pudieron leer las partidas de este dispositivo.",
                @"Close and reopen the app to erase saves before the game starts.": @"Cierra y vuelve a abrir la app para borrar las partidas antes de que empiece el juego.",
                @"Sign in to iCloud to sync saves.": @"Inicia sesión en iCloud para sincronizar partidas.",
                @"Saved games: %lu": @"Partidas guardadas: %lu",
            },
            @"fr": @{
                @"Erase Saved Games": @"Effacer les sauvegardes",
                @"Checking iCloud for Saves": @"Recherche de sauvegardes sur iCloud",
                @"Saves Found in iCloud": @"Sauvegardes trouvées sur iCloud",
                @"From %@, %@": @"Appareil : %@, %@",
                @"Previous sync from %@, %@": @"Synchronisation précédente – appareil : %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"Restaurer installe ces sauvegardes et active Sauvegardes iCloud. Repartir de zéro conserve la copie iCloud et laisse Sauvegardes iCloud désactivé sur cet appareil.",
                @"Restore": @"Restaurer",
                @"Start Fresh": @"Repartir de zéro",
                @"Play Offline": @"Jouer hors ligne",
                @"another device": @"autre appareil",
                @"Date unavailable": @"Date indisponible",
                @"Erase Saved Games?": @"Effacer les sauvegardes ?",
                @"Erase…": @"Effacer…",
                @"Erase": @"Effacer",
                @"Erase the iCloud Copy Too?": @"Effacer aussi la copie iCloud ?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"« Cet appareil uniquement » la conserve pour vos autres appareils et désactive Sauvegardes iCloud ici. Avec « Cet appareil et iCloud », vos autres appareils demanderont avant d’effacer leurs sauvegardes.",
                @"Cancel": @"Annuler",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Le jeu revient à l’état d’une nouvelle installation : ses sauvegardes et ses réglages sont effacés. Les réglages du lanceur sont conservés.",
                @"This Device Only": @"Cet appareil uniquement",
                @"This Device and iCloud": @"Cet appareil et iCloud",
                @"Erasing Saved Games": @"Effacement des sauvegardes",
                @"Saved Games Erased": @"Sauvegardes effacées",
                @"Saved Games Not Erased": @"Sauvegardes non effacées",
                @"Use the New Game": @"Utiliser la nouvelle partie",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud contient maintenant une partie plus récente de %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"« Utiliser la nouvelle partie » remplace les sauvegardes de cet appareil (elles restent ici en copie de secours). « Conserver les sauvegardes de cet appareil » les envoie plutôt sur iCloud.",
                @"Restore Erased Saves": @"Restaurer les sauvegardes effacées",
                @"Restore Erased Saves?": @"Restaurer les sauvegardes effacées ?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"La restauration remplace les sauvegardes de cet appareil (elles restent en copie de secours sur cet appareil) et active Sauvegardes iCloud.",
                @"No erased saves were found in iCloud.": @"Aucune sauvegarde effacée n’a été trouvée sur iCloud.",
                @"Erase Saved Games Here Too?": @"Effacer aussi les sauvegardes ici ?",
                @"Saved games were erased on %@, %@.": @"Les sauvegardes ont été effacées sur %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"« Effacer cet appareil » le remet à l’état d’une nouvelle installation. « Conserver les sauvegardes de cet appareil » les envoie plutôt sur iCloud.",
                @"Erase This Device": @"Effacer cet appareil",
                @"Keep This Device’s Saves": @"Conserver les sauvegardes de cet appareil",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Les sauvegardes ont été effacées sur un autre appareil. Fermez et rouvrez l’app pour choisir de les effacer ici aussi ou non.",
                @"Try again when the upload finishes.": @"Réessayez une fois l’envoi terminé.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud garde sa copie, et Sauvegardes iCloud est désormais désactivé sur cet appareil. Pour synchroniser à nouveau, réactivez-le dans %@.",
                @"This device starts fresh.": @"Cet appareil repart de zéro.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Effacé ici et sur iCloud. Vos autres appareils demanderont avant d’effacer leurs sauvegardes. Pour annuler, choisissez Sauvegardes iCloud → Restaurer les sauvegardes effacées.",
                @"This device’s saves could not be erased.": @"Les sauvegardes de cet appareil n’ont pas pu être effacées.",
                @"This device’s saves could not be read.": @"Les sauvegardes de cet appareil n’ont pas pu être lues.",
                @"Close and reopen the app to erase saves before the game starts.": @"Fermez et rouvrez l’app pour effacer les sauvegardes avant le début du jeu.",
                @"Sign in to iCloud to sync saves.": @"Connectez-vous à iCloud pour synchroniser les sauvegardes.",
                @"Saved games: %lu": @"Sauvegardes : %lu",
            },
            @"hu": @{
                @"Erase Saved Games": @"Mentések törlése",
                @"Checking iCloud for Saves": @"Mentések keresése az iCloudban",
                @"Saves Found in iCloud": @"Mentések az iCloudban",
                @"From %@, %@": @"Eszköz: %@, %@",
                @"Previous sync from %@, %@": @"Előző szinkronizálás – eszköz: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"A Visszaállítás telepíti ezeket a mentéseket, és bekapcsolja az iCloud-mentéseket. Az Újrakezdés megtartja az iCloud-másolatot, és ezen az eszközön kikapcsolva hagyja az iCloud-mentéseket.",
                @"Restore": @"Visszaállítás",
                @"Start Fresh": @"Újrakezdés",
                @"Play Offline": @"Offline játék",
                @"another device": @"másik eszköz",
                @"Date unavailable": @"A dátum nem érhető el",
                @"Erase Saved Games?": @"Törlöd a mentéseket?",
                @"Erase…": @"Törlés…",
                @"Erase": @"Törlés",
                @"Erase the iCloud Copy Too?": @"Az iCloud-másolatot is törlöd?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"A „Csak ez az eszköz” megtartja a többi eszközöd számára, és itt kikapcsolja az iCloud-mentéseket. Az „Ez az eszköz és az iCloud” választásakor a többi eszközöd rákérdez, mielőtt törli a mentéseit.",
                @"Cancel": @"Mégse",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"A játék visszaáll a friss telepítés állapotára: a mentései és a beállításai törlődnek. Az indító beállításai megmaradnak.",
                @"This Device Only": @"Csak ez az eszköz",
                @"This Device and iCloud": @"Ez az eszköz és az iCloud",
                @"Erasing Saved Games": @"Mentések törlése folyamatban",
                @"Saved Games Erased": @"Mentések törölve",
                @"Saved Games Not Erased": @"A mentések nincsenek törölve",
                @"Use the New Game": @"Az új játék használata",
                @"iCloud now holds a newer game from %@, %@.": @"Az iCloudban most egy újabb játék van innen: %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"„Az új játék használata” lecseréli az eszköz mentéseit (biztonsági másolatként itt maradnak). „Az eszköz mentéseinek megtartása” helyette feltölti őket az iCloudba.",
                @"Restore Erased Saves": @"Törölt mentések visszaállítása",
                @"Restore Erased Saves?": @"Visszaállítod a törölt mentéseket?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"A visszaállítás lecseréli az eszköz mentéseit (biztonsági másolatként megmaradnak ezen az eszközön), és bekapcsolja az iCloud-mentéseket.",
                @"No erased saves were found in iCloud.": @"Az iCloudban nem található törölt mentés.",
                @"Erase Saved Games Here Too?": @"Itt is törlöd a mentéseket?",
                @"Saved games were erased on %@, %@.": @"A mentések törölve lettek ezen: %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"Az „Ez az eszköz törlése” visszaállítja a friss telepítés állapotára. „Az eszköz mentéseinek megtartása” helyette feltölti őket az iCloudba.",
                @"Erase This Device": @"Ez az eszköz törlése",
                @"Keep This Device’s Saves": @"Az eszköz mentéseinek megtartása",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"A mentések egy másik eszközön törölve lettek. Zárd be és nyisd meg újra az appot, hogy eldönthesd, itt is törlöd-e őket.",
                @"Try again when the upload finishes.": @"Próbálja újra, ha a feltöltés befejeződött.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"Az iCloud megtartja a másolatát, és az iCloud-mentések most ki vannak kapcsolva ezen az eszközön. Az újbóli szinkronizáláshoz kapcsold vissza itt: %@.",
                @"This device starts fresh.": @"Ez az eszköz elölről kezd.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Törölve itt és az iCloudban. A többi eszközöd rákérdez, mielőtt törli a mentéseit. Visszavonás: iCloud-mentések → Törölt mentések visszaállítása.",
                @"This device’s saves could not be erased.": @"Az eszköz mentéseit nem sikerült törölni.",
                @"This device’s saves could not be read.": @"Az eszköz mentéseit nem sikerült beolvasni.",
                @"Close and reopen the app to erase saves before the game starts.": @"Zárd be és nyisd meg újra az appot, hogy a játék indulása előtt törölhesd a mentéseket.",
                @"Sign in to iCloud to sync saves.": @"Jelentkezz be az iCloudba a mentések szinkronizálásához.",
                @"Saved games: %lu": @"Mentések: %lu",
            },
            @"it": @{
                @"Erase Saved Games": @"Cancella salvataggi",
                @"Checking iCloud for Saves": @"Ricerca dei salvataggi su iCloud",
                @"Saves Found in iCloud": @"Salvataggi trovati su iCloud",
                @"From %@, %@": @"Dispositivo: %@, %@",
                @"Previous sync from %@, %@": @"Sincronizzazione precedente – dispositivo: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"Ripristina installa questi salvataggi e attiva Salvataggi iCloud. Ricomincia da zero mantiene la copia su iCloud e lascia disattivati i Salvataggi iCloud su questo dispositivo.",
                @"Restore": @"Ripristina",
                @"Start Fresh": @"Ricomincia da zero",
                @"Play Offline": @"Gioca offline",
                @"another device": @"altro dispositivo",
                @"Date unavailable": @"Data non disponibile",
                @"Erase Saved Games?": @"Cancellare i salvataggi?",
                @"Erase…": @"Cancella…",
                @"Erase": @"Cancella",
                @"Erase the iCloud Copy Too?": @"Cancellare anche la copia su iCloud?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"«Solo questo dispositivo» la mantiene per gli altri tuoi dispositivi e qui disattiva Salvataggi iCloud. Con «Questo dispositivo e iCloud», gli altri tuoi dispositivi chiederanno prima di cancellare i loro salvataggi.",
                @"Cancel": @"Annulla",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Il gioco torna come appena installato: i salvataggi e le impostazioni vengono cancellati. Le impostazioni del launcher restano.",
                @"This Device Only": @"Solo questo dispositivo",
                @"This Device and iCloud": @"Questo dispositivo e iCloud",
                @"Erasing Saved Games": @"Cancellazione dei salvataggi",
                @"Saved Games Erased": @"Salvataggi cancellati",
                @"Saved Games Not Erased": @"Salvataggi non cancellati",
                @"Use the New Game": @"Usa la nuova partita",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud ora contiene una partita più recente da %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"«Usa la nuova partita» sostituisce i salvataggi di questo dispositivo (restano qui come backup). «Mantieni i salvataggi di questo dispositivo» li carica invece su iCloud.",
                @"Restore Erased Saves": @"Ripristina salvataggi cancellati",
                @"Restore Erased Saves?": @"Ripristinare i salvataggi cancellati?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Il ripristino sostituisce i salvataggi di questo dispositivo (restano come backup su questo dispositivo) e attiva Salvataggi iCloud.",
                @"No erased saves were found in iCloud.": @"Nessun salvataggio cancellato trovato su iCloud.",
                @"Erase Saved Games Here Too?": @"Cancellare i salvataggi anche qui?",
                @"Saved games were erased on %@, %@.": @"I salvataggi sono stati cancellati su %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"«Cancella questo dispositivo» lo riporta come appena installato. «Mantieni i salvataggi di questo dispositivo» li carica invece su iCloud.",
                @"Erase This Device": @"Cancella questo dispositivo",
                @"Keep This Device’s Saves": @"Mantieni i salvataggi di questo dispositivo",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"I salvataggi sono stati cancellati su un altro dispositivo. Chiudi e riapri l’app per scegliere se cancellarli anche qui.",
                @"Try again when the upload finishes.": @"Riprova al termine del caricamento.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud mantiene la sua copia e Salvataggi iCloud ora è disattivato su questo dispositivo. Per sincronizzare di nuovo, riattivalo in %@.",
                @"This device starts fresh.": @"Questo dispositivo riparte da zero.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Cancellati qui e su iCloud. Gli altri tuoi dispositivi chiederanno prima di cancellare i loro salvataggi. Per annullare, scegli Salvataggi iCloud → Ripristina salvataggi cancellati.",
                @"This device’s saves could not be erased.": @"Impossibile cancellare i salvataggi di questo dispositivo.",
                @"This device’s saves could not be read.": @"Impossibile leggere i salvataggi di questo dispositivo.",
                @"Close and reopen the app to erase saves before the game starts.": @"Chiudi e riapri l’app per cancellare i salvataggi prima che inizi il gioco.",
                @"Sign in to iCloud to sync saves.": @"Accedi a iCloud per sincronizzare i salvataggi.",
                @"Saved games: %lu": @"Salvataggi: %lu",
            },
            @"pl": @{
                @"Erase Saved Games": @"Usuń zapisy gry",
                @"Checking iCloud for Saves": @"Szukanie zapisów w iCloud",
                @"Saves Found in iCloud": @"Znaleziono zapisy w iCloud",
                @"From %@, %@": @"Urządzenie: %@, %@",
                @"Previous sync from %@, %@": @"Poprzednia synchronizacja – urządzenie: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"Przywróć instaluje te zapisy i włącza Zapisy iCloud. Zacznij od nowa zachowuje kopię w iCloud i pozostawia Zapisy iCloud wyłączone na tym urządzeniu.",
                @"Restore": @"Przywróć",
                @"Start Fresh": @"Zacznij od nowa",
                @"Play Offline": @"Graj offline",
                @"another device": @"inne urządzenie",
                @"Date unavailable": @"Data niedostępna",
                @"Erase Saved Games?": @"Usunąć zapisy gry?",
                @"Erase…": @"Usuń…",
                @"Erase": @"Usuń",
                @"Erase the iCloud Copy Too?": @"Usunąć też kopię w iCloud?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"„Tylko to urządzenie” zachowuje ją dla Twoich innych urządzeń i wyłącza tu Zapisy iCloud. Po wybraniu „To urządzenie i iCloud” Twoje inne urządzenia zapytają, zanim usuną swoje zapisy.",
                @"Cancel": @"Anuluj",
                @"OK": @"OK",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Gra wróci do stanu po instalacji: jej zapisy i ustawienia zostaną usunięte. Ustawienia programu uruchamiającego pozostaną.",
                @"This Device Only": @"Tylko to urządzenie",
                @"This Device and iCloud": @"To urządzenie i iCloud",
                @"Erasing Saved Games": @"Usuwanie zapisów gry",
                @"Saved Games Erased": @"Zapisy gry usunięte",
                @"Saved Games Not Erased": @"Nie usunięto zapisów gry",
                @"Use the New Game": @"Użyj nowej gry",
                @"iCloud now holds a newer game from %@, %@.": @"W iCloud jest teraz nowsza gra z urządzenia %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"„Użyj nowej gry” zastępuje zapisy tego urządzenia (zostają tu jako kopia zapasowa). „Zachowaj zapisy tego urządzenia” zamiast tego wysyła je do iCloud.",
                @"Restore Erased Saves": @"Przywróć usunięte zapisy",
                @"Restore Erased Saves?": @"Przywrócić usunięte zapisy?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Przywrócenie zastąpi zapisy tego urządzenia (zostaną jako kopia zapasowa na tym urządzeniu) i włączy Zapisy iCloud.",
                @"No erased saves were found in iCloud.": @"Nie znaleziono usuniętych zapisów w iCloud.",
                @"Erase Saved Games Here Too?": @"Usunąć zapisy gry także tutaj?",
                @"Saved games were erased on %@, %@.": @"Zapisy gry usunięto na urządzeniu %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"„Wyczyść to urządzenie” przywraca je do stanu po instalacji. „Zachowaj zapisy tego urządzenia” zamiast tego wysyła je do iCloud.",
                @"Erase This Device": @"Wyczyść to urządzenie",
                @"Keep This Device’s Saves": @"Zachowaj zapisy tego urządzenia",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Zapisy gry usunięto na innym urządzeniu. Zamknij i ponownie otwórz aplikację, aby zdecydować, czy usunąć je także tutaj.",
                @"Try again when the upload finishes.": @"Spróbuj ponownie po zakończeniu przesyłania.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud zachowuje swoją kopię, a Zapisy iCloud są teraz wyłączone na tym urządzeniu. Aby znów synchronizować, włącz je ponownie w: %@.",
                @"This device starts fresh.": @"To urządzenie zaczyna od nowa.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Usunięto tutaj i w iCloud. Twoje inne urządzenia zapytają, zanim usuną swoje zapisy. Aby cofnąć, wybierz Zapisy iCloud → Przywróć usunięte zapisy.",
                @"This device’s saves could not be erased.": @"Nie udało się usunąć zapisów z tego urządzenia.",
                @"This device’s saves could not be read.": @"Nie udało się odczytać zapisów z tego urządzenia.",
                @"Close and reopen the app to erase saves before the game starts.": @"Zamknij i ponownie otwórz aplikację, aby usunąć zapisy przed uruchomieniem gry.",
                @"Sign in to iCloud to sync saves.": @"Zaloguj się do iCloud, aby synchronizować zapisy.",
                @"Saved games: %lu": @"Zapisy gry: %lu",
            },
            @"ru": @{
                @"Erase Saved Games": @"Стереть сохранения",
                @"Checking iCloud for Saves": @"Поиск сохранений в iCloud",
                @"Saves Found in iCloud": @"В iCloud найдены сохранения",
                @"From %@, %@": @"Устройство: %@, %@",
                @"Previous sync from %@, %@": @"Предыдущая синхронизация — устройство: %@, %@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"«Восстановить» установит эти сохранения и включит «Сохранения iCloud». «Начать заново» оставит копию в iCloud, а «Сохранения iCloud» на этом устройстве останутся выключенными.",
                @"Restore": @"Восстановить",
                @"Start Fresh": @"Начать заново",
                @"Play Offline": @"Играть офлайн",
                @"another device": @"другое устройство",
                @"Date unavailable": @"Дата недоступна",
                @"Erase Saved Games?": @"Стереть сохранения?",
                @"Erase…": @"Стереть…",
                @"Erase": @"Стереть",
                @"Erase the iCloud Copy Too?": @"Стереть и копию в iCloud?",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"«Только это устройство» оставит её для других ваших устройств и выключит здесь «Сохранения iCloud». При выборе «Это устройство и iCloud» другие ваши устройства спросят, прежде чем стереть свои сохранения.",
                @"Cancel": @"Отменить",
                @"OK": @"ОК",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"Игра вернётся к состоянию после установки: её сохранения и настройки будут стёрты. Настройки лаунчера сохранятся.",
                @"This Device Only": @"Только это устройство",
                @"This Device and iCloud": @"Это устройство и iCloud",
                @"Erasing Saved Games": @"Удаление сохранений",
                @"Saved Games Erased": @"Сохранения стёрты",
                @"Saved Games Not Erased": @"Сохранения не стёрты",
                @"Use the New Game": @"Использовать новую игру",
                @"iCloud now holds a newer game from %@, %@.": @"В iCloud теперь более новая игра с устройства %@, %@.",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"«Использовать новую игру» заменит сохранения этого устройства (они останутся здесь резервной копией). «Оставить сохранения этого устройства» вместо этого отправит их в iCloud.",
                @"Restore Erased Saves": @"Восстановить стёртые сохранения",
                @"Restore Erased Saves?": @"Восстановить стёртые сохранения?",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"Восстановление заменит сохранения этого устройства (они останутся резервной копией на этом устройстве) и включит «Сохранения iCloud».",
                @"No erased saves were found in iCloud.": @"Стёртые сохранения в iCloud не найдены.",
                @"Erase Saved Games Here Too?": @"Стереть сохранения и здесь?",
                @"Saved games were erased on %@, %@.": @"Сохранения стёрты на устройстве %@, %@.",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"«Стереть это устройство» вернёт его к состоянию после установки. «Оставить сохранения этого устройства» вместо этого отправит их в iCloud.",
                @"Erase This Device": @"Стереть это устройство",
                @"Keep This Device’s Saves": @"Оставить сохранения этого устройства",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"Сохранения стёрты на другом устройстве. Закройте и снова откройте приложение, чтобы решить, стирать ли их здесь.",
                @"Try again when the upload finishes.": @"Повторите попытку после завершения загрузки.",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud сохраняет свою копию, а «Сохранения iCloud» на этом устройстве теперь выключены. Чтобы снова синхронизировать, включите их в разделе «%@».",
                @"This device starts fresh.": @"Это устройство начинает заново.",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"Стёрто здесь и в iCloud. Другие ваши устройства спросят, прежде чем стереть свои сохранения. Чтобы отменить, выберите «Сохранения iCloud» → «Восстановить стёртые сохранения».",
                @"This device’s saves could not be erased.": @"Не удалось стереть сохранения этого устройства.",
                @"This device’s saves could not be read.": @"Не удалось прочитать сохранения этого устройства.",
                @"Close and reopen the app to erase saves before the game starts.": @"Закройте и снова откройте приложение, чтобы стереть сохранения до запуска игры.",
                @"Sign in to iCloud to sync saves.": @"Войдите в iCloud, чтобы синхронизировать сохранения.",
                @"Saved games: %lu": @"Сохранения: %lu",
            },
            @"zh-Hans": @{
                @"Erase Saved Games": @"抹掉存档",
                @"Checking iCloud for Saves": @"正在检查 iCloud 存档",
                @"Saves Found in iCloud": @"在 iCloud 中找到存档",
                @"From %@, %@": @"设备：%@，%@",
                @"Previous sync from %@, %@": @"先前的同步 — 设备：%@，%@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"“恢复”会安装这些存档并打开 iCloud 存档。“重新开始”会保留 iCloud 副本，并在此设备上保持 iCloud 存档关闭。",
                @"Restore": @"恢复",
                @"Start Fresh": @"重新开始",
                @"Play Offline": @"离线游戏",
                @"another device": @"其他设备",
                @"Date unavailable": @"日期不可用",
                @"Erase Saved Games?": @"抹掉存档？",
                @"Erase…": @"抹掉…",
                @"Erase": @"抹掉",
                @"Erase the iCloud Copy Too?": @"也抹掉 iCloud 副本？",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"“仅此设备”会为你的其他设备保留该副本，并在此设备上关闭“iCloud 存档”。 选择“此设备和 iCloud”时，你的其他设备会先询问，再抹掉其存档。",
                @"Cancel": @"取消",
                @"OK": @"好",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"游戏将恢复为刚安装时的状态：其存档和设置都会被抹掉。启动器的设置会保留。",
                @"This Device Only": @"仅此设备",
                @"This Device and iCloud": @"此设备和 iCloud",
                @"Erasing Saved Games": @"正在抹掉存档",
                @"Saved Games Erased": @"存档已抹掉",
                @"Saved Games Not Erased": @"存档未抹掉",
                @"Use the New Game": @"使用新游戏",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud 中现在有来自 %@ 的较新游戏，%@。",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"“使用新游戏”会替换此设备上的存档（原存档作为备份保留在此设备上）。“保留此设备的存档”则会改为将存档上传到 iCloud。",
                @"Restore Erased Saves": @"恢复已抹掉的存档",
                @"Restore Erased Saves?": @"要恢复已抹掉的存档吗？",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"恢复会替换此设备上的存档（原存档作为备份保留在此设备上），并打开“iCloud 存档”。",
                @"No erased saves were found in iCloud.": @"在 iCloud 中找不到已抹掉的存档。",
                @"Erase Saved Games Here Too?": @"也要抹掉此处的存档吗？",
                @"Saved games were erased on %@, %@.": @"存档已在 %@ 上抹掉，%@。",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"“抹掉此设备”会将其恢复为刚安装时的状态。“保留此设备的存档”则会改为将存档上传到 iCloud。",
                @"Erase This Device": @"抹掉此设备",
                @"Keep This Device’s Saves": @"保留此设备的存档",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"存档已在另一台设备上抹掉。请关闭并重新打开 App，以选择是否也抹掉此处的存档。",
                @"Try again when the upload finishes.": @"上传完成后再试一次。",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud 保留其副本，此设备上的“iCloud 存档”现已关闭。要重新同步，请在“%@”中重新打开。",
                @"This device starts fresh.": @"此设备已重新开始。",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"已在此设备和 iCloud 中抹掉。你的其他设备会先询问，再抹掉其存档。要撤销，请选择“iCloud 存档”→“恢复已抹掉的存档”。",
                @"This device’s saves could not be erased.": @"无法抹掉此设备的存档。",
                @"This device’s saves could not be read.": @"无法读取此设备的存档。",
                @"Close and reopen the app to erase saves before the game starts.": @"请关闭并重新打开 App，以便在游戏开始前抹掉存档。",
                @"Sign in to iCloud to sync saves.": @"请登录 iCloud 以同步存档。",
                @"Saved games: %lu": @"存档：%lu",
            },
            @"zh-Hant": @{
                @"Erase Saved Games": @"清除存檔",
                @"Checking iCloud for Saves": @"正在檢查 iCloud 存檔",
                @"Saves Found in iCloud": @"在 iCloud 中找到存檔",
                @"From %@, %@": @"裝置：%@，%@",
                @"Previous sync from %@, %@": @"先前的同步 — 裝置：%@，%@",
                @"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device.": @"「還原」會安裝這些存檔並開啟 iCloud 存檔。「重新開始」會保留 iCloud 副本，並在此裝置上保持 iCloud 存檔關閉。",
                @"Restore": @"還原",
                @"Start Fresh": @"重新開始",
                @"Play Offline": @"離線遊玩",
                @"another device": @"其他裝置",
                @"Date unavailable": @"無法取得日期",
                @"Erase Saved Games?": @"清除存檔？",
                @"Erase…": @"清除…",
                @"Erase": @"清除",
                @"Erase the iCloud Copy Too?": @"也要清除 iCloud 副本嗎？",
                @"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs.": @"「僅限此裝置」會為你的其他裝置保留該副本，並在此裝置上關閉「iCloud 存檔」。 選擇「此裝置和 iCloud」時，你的其他裝置會先詢問，再清除其存檔。",
                @"Cancel": @"取消",
                @"OK": @"好",
                @"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay.": @"遊戲將回復為剛安裝時的狀態：其存檔和設定都會被清除。啟動器的設定會保留。",
                @"This Device Only": @"僅限此裝置",
                @"This Device and iCloud": @"此裝置和 iCloud",
                @"Erasing Saved Games": @"正在清除存檔",
                @"Saved Games Erased": @"存檔已清除",
                @"Saved Games Not Erased": @"存檔未清除",
                @"Use the New Game": @"使用新遊戲",
                @"iCloud now holds a newer game from %@, %@.": @"iCloud 中現在有來自 %@ 的較新遊戲，%@。",
                @"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead.": @"「使用新遊戲」會取代此裝置上的存檔（原存檔作為備份保留在此裝置上）。「保留此裝置的存檔」則會改為將存檔上傳到 iCloud。",
                @"Restore Erased Saves": @"回復已清除的存檔",
                @"Restore Erased Saves?": @"要回復已清除的存檔嗎？",
                @"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves.": @"回復會取代此裝置上的存檔（原存檔作為備份保留在此裝置上），並開啟「iCloud 存檔」。",
                @"No erased saves were found in iCloud.": @"在 iCloud 中找不到已清除的存檔。",
                @"Erase Saved Games Here Too?": @"也要清除此處的存檔嗎？",
                @"Saved games were erased on %@, %@.": @"存檔已在 %@ 上清除，%@。",
                @"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead.": @"「清除此裝置」會將其回復為剛安裝時的狀態。「保留此裝置的存檔」則會改為將存檔上傳到 iCloud。",
                @"Erase This Device": @"清除此裝置",
                @"Keep This Device’s Saves": @"保留此裝置的存檔",
                @"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here.": @"存檔已在另一部裝置上清除。請關閉並重新開啟 App，以選擇是否也清除此處的存檔。",
                @"Try again when the upload finishes.": @"上傳完成後再試一次。",
                @"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@.": @"iCloud 保留其副本，此裝置上的「iCloud 存檔」現已關閉。若要重新同步，請在「%@」中重新開啟。",
                @"This device starts fresh.": @"此裝置已重新開始。",
                @"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves.": @"已在此裝置和 iCloud 中清除。你的其他裝置會先詢問，再清除其存檔。若要復原，請選擇「iCloud 存檔」→「回復已清除的存檔」。",
                @"This device’s saves could not be erased.": @"無法清除此裝置的存檔。",
                @"This device’s saves could not be read.": @"無法讀取此裝置的存檔。",
                @"Close and reopen the app to erase saves before the game starts.": @"請關閉並重新開啟 App，以便在遊戲開始前清除存檔。",
                @"Sign in to iCloud to sync saves.": @"請登入 iCloud 以同步存檔。",
                @"Saved games: %lu": @"存檔：%lu",
            },
        };
    });
    return strings;
}

static NSString *SaveDateLabel(NSDate *date) {
    return [NSDateFormatter localizedStringFromDate:date dateStyle:NSDateFormatterMediumStyle
        timeStyle:NSDateFormatterShortStyle];
}

static CUCloudSaves *sharedSync;

@interface CUCloudSaves ()
@property(nonatomic, copy, nullable) NSString *container;
@property(nonatomic, strong, nullable) id<CURecordStore> store;
@property(nonatomic, strong, nullable) CKOperation *operation;
@property(nonatomic, strong) CKRecordID *recordID, *previousRecordID;
@property(nonatomic, weak, nullable) UIViewController *presenter;
@property(nonatomic, strong, nullable) UIAlertController *waiting;
@property(nonatomic, copy, nullable) void (^proceed)(void);
// Runs once a sync is acknowledged, before it finishes (an erase's local step).
@property(nonatomic, copy, nullable) BOOL (^afterSync)(NSError **error);
@property(nonatomic, copy, nullable) CUSaveVersions *lastVersions;
@property(nonatomic, strong, nullable) NSUUID *request;
// A sync the player didn't ask for (-syncQuietlyFrom:), and whether it had to ask them something.
@property(nonatomic) BOOL quietly, asked;
// This device's saves when the sync read them, and the copy it last synced (mergeWithBase).
@property(nonatomic, copy, nullable) NSString *localDigest;
@property(nonatomic, copy, nullable) CUSaveFiles *baseFiles;
@property(nonatomic, readwrite) BOOL needsReview;
@property(nonatomic) BOOL canRestore, checkedAvailability, available, simulated;
@property(nonatomic, readwrite) BOOL playStarted;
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
        _previousRecordID = [[CKRecordID alloc] initWithRecordName:configuration.previousRecordName ?:
            [configuration.recordName stringByAppendingString:@"-previous"]];
    }
    return self;
}

#pragma mark Configuration

- (NSString *)text:(NSString *)english {
    CUCloudSavesConfiguration *config = self.configuration;
    NSBundle *bundle = config.stringsBundle ?: NSBundle.mainBundle;
    NSString *text = [bundle localizedStringForKey:english value:english table:config.stringsTable];
    if (![text isEqualToString:english]) return text;
    // The app's language (what its own text is shown in), not the device's.
    NSString *language = bundle.preferredLocalizations.firstObject ?: @"en";
    NSDictionary<NSString *, NSString *> *table = BuiltInStrings()[language];
    if (!table) table = BuiltInStrings()[[language componentsSeparatedByString:@"-"].firstObject];
    return table[english] ?: english;
}

- (NSString *)eraseSavedGamesTitle { return [self text:@"Erase Saved Games"]; }

- (NSString *)enabledKey {
    return self.configuration.enabledDefaultsKey ?:
        [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSavesEnabled"];
}

- (NSString *)baselineKey {
    return self.configuration.baselineDefaultsKey ?:
        [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSavesBaseline"];
}

// The copy "This Device and iCloud" kept in iCloud (`previousRecordID`), as last seen: {device, savedAt}. The
// iCloud Saves menu offers it back while it is there.
- (NSString *)erasedCopyKey {
    return [self.configuration.defaultsPrefix stringByAppendingString:@"CloudSavesErasedCopy"];
}

- (void)rememberErasedCopy:(nullable CKRecord *)previous {
    NSUserDefaults *defaults = NSUserDefaults.standardUserDefaults;
    if (!previous) {
        [defaults removeObjectForKey:self.erasedCopyKey];
        return;
    }
    NSMutableDictionary *seen = [NSMutableDictionary dictionary];
    if ([previous[@"device"] isKindOfClass:NSString.class]) seen[@"device"] = previous[@"device"];
    if ([previous[@"savedAt"] isKindOfClass:NSDate.class]) seen[@"savedAt"] = previous[@"savedAt"];
    [defaults setObject:seen forKey:self.erasedCopyKey];
}

- (BOOL)hasErasedCopy {
    return [NSUserDefaults.standardUserDefaults dictionaryForKey:self.erasedCopyKey] != nil;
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
#if TARGET_OS_SIMULATOR
        if (config.simulatedCloudDirectory) {
            [self log:[NSString stringWithFormat:@"iCloud saves simulated in %@", config.simulatedCloudDirectory.path]];
            self.simulated = YES;
            self.available = YES;
            return YES;
        }
#endif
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

- (void)setEnabled:(BOOL)enabled keepingBaseline:(BOOL)keepBaseline {
    [NSUserDefaults.standardUserDefaults setBool:enabled forKey:self.enabledKey];
    // Without a baseline, turning sync on again compares the saves as a first sync (a difference asks).
    if (!keepBaseline) [NSUserDefaults.standardUserDefaults removeObjectForKey:self.baselineKey];
}

#pragma mark This device

- (BOOL)freshStartChosen {
    CUCloudSavesConfiguration *config = self.configuration;
    return CUSaveFreshStartMarked(config.saveRoot, config.freshStartMarkerName);
}

- (CUSaveFiles *)captureLocal:(CUSaveVersions **)versionsOut error:(NSError **)error {
    CUCloudSavesConfiguration *config = self.configuration;
    if (config.savesWillBeRead) config.savesWillBeRead();
    CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:error];
    CUSaveFiles *files = versions ? [config.layout captureAtRoot:config.saveRoot versions:versions
        limit:config.maxArchiveBytes error:error] : nil;
    if (versionsOut) *versionsOut = versions;
    return files;
}

- (BOOL)filesHoldSaves:(CUSaveFiles *)files {
    id<CUSaveLayout> layout = self.configuration.layout;
    return [layout respondsToSelector:@selector(hasSavesInFiles:)] ? [layout hasSavesInFiles:files] : files.count != 0;
}

- (BOOL)deviceHasNoSaves {
    CUCloudSavesConfiguration *config = self.configuration;
    CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:nil];
    if (!versions) return NO;   // unreadable: never offer to replace it
    if (!versions.count) return YES;
    if (![config.layout respondsToSelector:@selector(hasSavesInFiles:)]) return NO;
    CUSaveFiles *files = [self captureLocal:NULL error:nil];
    return files && ![self filesHoldSaves:files];
}

#pragma mark The last synced copy

- (NSURL *)syncedCopyNamed:(NSString *)name {
    CUCloudSavesConfiguration *config = self.configuration;
    NSURL *root = config.saveRoot.URLByStandardizingPath;
    NSURL *folder = config.installOptions.backupsDirectory ?: [root.URLByDeletingLastPathComponent
        URLByAppendingPathComponent:[root.lastPathComponent stringByAppendingString:@" Backups"] isDirectory:YES];
    return [folder URLByAppendingPathComponent:name];
}

- (NSURL *)lastSyncURL { return [self syncedCopyNamed:@"Last sync.plist"]; }
- (NSURL *)uploadingURL { return [self syncedCopyNamed:@"Uploading.plist"]; }
- (NSString *)uploadingKey { return [self.baselineKey stringByAppendingString:@"Uploading"]; }

- (void)keepCopy:(CUSaveFiles *)files at:(NSURL *)url {
    CUCloudSavesConfiguration *config = self.configuration;
    NSFileManager *manager = NSFileManager.defaultManager;
    NSError *error = nil;
    [manager createDirectoryAtURL:url.URLByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
    [manager removeItemAtURL:url error:nil];
    if (![config.codec writeFiles:files toURL:url limit:config.maxArchiveBytes error:&error])
        [self log:[NSString stringWithFormat:@"iCloud saves: synced copy not kept: %@", error.localizedDescription]];
}

// The copy at `url`, only if it is the one with `digest`: an interrupted write can leave another.
- (CUSaveFiles *)copyAt:(NSURL *)url digest:(NSString *)digest {
    CUCloudSavesConfiguration *config = self.configuration;
    if (!digest || ![NSFileManager.defaultManager fileExistsAtPath:url.path]) return nil;
    CUSaveFiles *files = [config.codec readURL:url limit:config.maxArchiveBytes error:nil];
    return files && [[config.codec digestOfFiles:files] isEqual:digest] ? files : nil;
}

// What this device now has in common with iCloud.
- (void)rememberSync:(CUSaveFiles *)files digest:(NSString *)digest account:(NSString *)account
            erasedAt:(nullable NSDate *)erasedAt {
    if (self.configuration.mergeWithBase) [self keepCopy:files at:self.lastSyncURL];
    NSMutableDictionary *baseline = [NSMutableDictionary dictionaryWithDictionary:@{@"account":account, @"digest":digest}];
    if (erasedAt) baseline[@"erasedAt"] = erasedAt;
    [NSUserDefaults.standardUserDefaults setObject:baseline forKey:self.baselineKey];
    [self forgetUpload];
}

- (void)forgetUpload {
    if (!self.configuration.mergeWithBase) return;
    [NSUserDefaults.standardUserDefaults removeObjectForKey:self.uploadingKey];
    [NSFileManager.defaultManager removeItemAtURL:self.uploadingURL error:nil];
}

// Finds the copy to compare both sides with. An upload whose answer was lost may have reached iCloud: its changes
// must then not count as this device's again. Returns the base's digest.
- (NSString *)findBase:(NSString *)base account:(NSString *)account remote:(CKRecord *)remote {
    self.baseFiles = nil;
    if (!self.configuration.mergeWithBase) return base;
    NSDictionary *upload = [NSUserDefaults.standardUserDefaults dictionaryForKey:self.uploadingKey];
    NSString *uploading = [upload[@"account"] isEqual:account] && [upload[@"digest"] isKindOfClass:NSString.class] ?
        upload[@"digest"] : nil;
    switch (cu_save_base(RecordDigest(remote).UTF8String, base.UTF8String, uploading.UTF8String)) {
        case CU_SAVE_BASE_LAST_SYNC:
            [self forgetUpload];
            self.baseFiles = [self copyAt:self.lastSyncURL digest:base];
            return base;
        case CU_SAVE_BASE_UPLOAD: {
            CUSaveFiles *files = [self copyAt:self.uploadingURL digest:uploading];
            if (!files) return base;
            [self log:@"iCloud saves: the last upload had arrived"];
            [self rememberSync:files digest:uploading account:account erasedAt:RecordErasedAt(remote)];
            self.baseFiles = files;
            return uploading;
        }
        case CU_SAVE_BASE_UNKNOWN:
            return base;
    }
}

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
    if (self.store) return;
    if (self.simulated) {
        CUFolderStore *folder = [CUFolderStore new];
        folder.directory = self.configuration.simulatedCloudDirectory;
        self.store = folder;
        return;
    }
    CUCloudKitStore *cloud = [CUCloudKitStore new];
    cloud.container = [CKContainer containerWithIdentifier:self.container];
    self.store = cloud;
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(accountChanged:)
        name:CKAccountChangedNotification object:nil];
}

- (void)fetch:(NSArray<CKRecordID *> *)recordIDs fields:(NSArray<NSString *> *)fields
   completion:(void (^)(NSDictionary<CKRecordID *, CKRecord *> *, NSError *))completion {
    NSUUID *request = self.request;
    self.operation = [self.store fetch:recordIDs fields:fields userInitiated:self.presenter != nil && !self.quietly
        completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
            dispatch_async(dispatch_get_main_queue(), ^{
                if (self.request == request) completion(records, error);
            });
        }];
}

- (void)fetchFields:(NSArray<NSString *> *)fields completion:(void (^)(CKRecord *, NSError *))completion {
    CKRecordID *recordID = self.recordID;
    [self fetch:@[recordID] fields:fields completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
        completion(records[recordID], error);
    }];
}

- (void)save:(CKRecord *)record ifUnchanged:(BOOL)ifUnchanged completion:(void (^)(CKRecord *, NSError *))completion {
    NSUUID *request = self.request;
    self.operation = [self.store save:record ifUnchanged:ifUnchanged userInitiated:self.presenter != nil && !self.quietly
        completion:^(CKRecord *saved, NSError *error) {
            dispatch_async(dispatch_get_main_queue(), ^{
                if (self.request == request) completion(saved, error);
            });
        }];
}

- (void)afterWaiting:(void (^)(UIViewController *))action {
    UIAlertController *waiting = self.waiting;
    self.waiting = nil;
    __weak UIViewController *presenter = self.presenter;
    void (^show)(void) = ^{ action(presenter.viewIfLoaded.window ? presenter : nil); };
    if (!waiting.presentingViewController) {
        show();
        return;
    }
    // A quick answer can come while the progress alert is still appearing: dismiss it once it is up.
    void (^dismiss)(void) = ^{ [waiting dismissViewControllerAnimated:YES completion:show]; };
    id<UIViewControllerTransitionCoordinator> transition = waiting.isBeingPresented ? waiting.transitionCoordinator : nil;
    if (!transition || ![transition animateAlongsideTransition:nil completion:^(
            id<UIViewControllerTransitionCoordinatorContext> __unused context) { dismiss(); }]) dismiss();
}

- (void)showWaiting:(NSString *)title cancel:(NSString *)cancel from:(UIViewController *)presenter
            handler:(void (^)(void))handler {
    NSUUID *request = self.request;
    self.waiting = [UIAlertController alertControllerWithTitle:title message:nil
        preferredStyle:UIAlertControllerStyleAlert];
    [self.waiting addAction:[UIAlertAction actionWithTitle:cancel style:UIAlertActionStyleCancel
        handler:^(UIAlertAction *__unused action) {
            if (self.request != request) return;
            self.presenter = nil;
            [self.operation cancel];
            [self finish:nil];
            if (handler) handler();
        }]];
    [presenter presentViewController:self.waiting animated:YES completion:nil];
}

- (void)endBackgroundTask {
    UIBackgroundTaskIdentifier task = self.backgroundTask;
    self.backgroundTask = UIBackgroundTaskInvalid;
    if (task != UIBackgroundTaskInvalid) [UIApplication.sharedApplication endBackgroundTask:task];
}

- (void)finish:(NSError *)error {
    self.request = nil;
    self.operation = nil;
    self.afterSync = nil;
    [self endBackgroundTask];
    if (error) [self log:[NSString stringWithFormat:@"iCloud save sync failed: %@", error.localizedDescription]];
    // A quiet sync says nothing, except when what the player just answered failed.
    if (self.quietly && !(error && self.asked)) self.presenter = nil;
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

// No restore offer (no account, offline, nothing in iCloud): play on without a message. The next
// launch checks again.
- (void)passOn:(NSError *)error {
    if (error) [self log:[NSString stringWithFormat:@"iCloud saves not checked: %@", error.localizedDescription]];
    void (^proceed)(void) = self.proceed;
    self.proceed = nil;
    self.request = nil;
    self.operation = nil;
    self.afterSync = nil;
    [self afterWaiting:^(UIViewController *__unused presenter) {
        if (proceed) proceed();
    }];
    self.presenter = nil;
}

// `erasedAt`: the erase of the record this sync ended with; remembered, so it is asked about only once.
- (void)acknowledge:(CUSaveFiles *)files digest:(NSString *)digest account:(NSString *)account versions:(CUSaveVersions *)versions
           erasedAt:(nullable NSDate *)erasedAt {
    [self rememberSync:files digest:digest account:account erasedAt:erasedAt];
    self.lastVersions = versions;
    self.needsReview = NO;
    BOOL (^after)(NSError **) = self.afterSync;
    self.afterSync = nil;
    NSError *error = nil;
    if (after && !after(&error)) {
        [self finish:error ?: [self syncError:[self text:@"This device’s saves could not be erased."]]];
        return;
    }
    [self finish:nil];
}

- (void)upload:(CUSaveFiles *)files digest:(NSString *)digest versions:(CUSaveVersions *)versions
       account:(NSString *)account replacing:(CKRecord *)remote {
    [self upload:files digest:digest versions:versions account:account replacing:remote erased:NO];
}

// `erased`: publish an erase ("This Device and iCloud"); other devices ask before following it.
- (void)upload:(CUSaveFiles *)files digest:(NSString *)digest versions:(CUSaveVersions *)versions
       account:(NSString *)account replacing:(CKRecord *)remote erased:(BOOL)erased {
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
    // Republishing over an erase keeps who erased and when.
    const BOOL republish = erased && RecordErased(remote);
    record[@"digest"] = erased ? [ErasedDigestPrefix stringByAppendingString:digest] : digest;
    if (!republish) {
        record[@"device"] = UIDevice.currentDevice.model;
        record[@"savedAt"] = erased ? NSDate.date : CUSaveLatestDate(versions) ?: NSDate.date;   // erased: when
    }
    if (config.mergeWithBase) {
        [self keepCopy:files at:self.uploadingURL];
        [NSUserDefaults.standardUserDefaults setObject:@{@"account":account, @"digest":RecordDigest(record)} forKey:self.uploadingKey];
    }
    // Another device may publish between the fetch, the choice and this upload.
    [self save:record ifUnchanged:YES completion:^(CKRecord *saved, NSError *error) {
        [NSFileManager.defaultManager removeItemAtURL:assetURL error:nil];
        // These never reached iCloud; after any other failure it may have the upload all the same.
        if (IsCloudError(error, CKErrorServerRecordChanged) || IsCloudError(error, CKErrorNetworkUnavailable) ||
            IsCloudError(error, CKErrorNotAuthenticated) || IsCloudError(error, CKErrorQuotaExceeded)) [self forgetUpload];
        if (IsCloudError(error, CKErrorServerRecordChanged)) {
            self.needsReview = !config.savesInstalled;   // a game that can take it now just syncs again
            [self finish:[self syncError:[self text:
                @"The iCloud copy changed during sync. Check iCloud Saves again to review the latest copy."]]];
        } else if (error || !saved) {
            [self finish:error ?: [self syncError:[self text:@"iCloud could not confirm the upload."]]];
        } else {
            [self log:[NSString stringWithFormat:@"iCloud saves uploaded (%lu files)", (unsigned long)files.count]];
            [self acknowledge:files digest:digest account:account versions:versions erasedAt:RecordErasedAt(record)];
        }
    }];
}

// A fetched record's archive, decoded and checked against its digest.
- (CUSaveFiles *)filesOf:(CKRecord *)record dates:(CUSaveDates **)dates error:(NSError **)error {
    CUCloudSavesConfiguration *config = self.configuration;
    CKAsset *asset = record[@"archive"];
    NSError *failure = nil;
    id<CUSaveArchiveCodec> codec = config.codec;
    CUSaveFiles *files = !asset.fileURL ? nil :
        [codec respondsToSelector:@selector(readURL:limit:dates:error:)] ?
        [codec readURL:asset.fileURL limit:config.maxArchiveBytes dates:dates error:&failure] :
        [codec readURL:asset.fileURL limit:config.maxArchiveBytes error:&failure];
    if (files && ![config.layout acceptsFiles:files]) {
        files = nil;
        CUSaveInvalidSnapshot(&failure);
    }
    if (!files || ![[codec digestOfFiles:files] isEqual:RecordDigest(record)]) {
        if (error) *error = failure ?: [self syncError:[self text:@"The iCloud save snapshot could not be verified."]];
        return nil;
    }
    return files;
}

- (void)readArchiveFor:(CKRecord *)remote completion:(void (^)(CUSaveFiles *, CUSaveDates *, NSError *))completion {
    [self fetchFields:@[@"archive", @"digest"] completion:^(CKRecord *record, NSError *error) {
        if (error || !SameChangeTag(record, remote) || ![record[@"digest"] isEqual:remote[@"digest"]]) {
            completion(nil, nil, error ?: [self syncError:[self text:@"The iCloud copy changed during sync. Check iCloud Saves again."]]);
            return;
        }
        NSError *failure = nil;
        CUSaveDates *dates = nil;
        CUSaveFiles *files = [self filesOf:record dates:&dates error:&failure];
        completion(files, dates, failure);
    }];
}

- (void)installDownloaded:(CUSaveFiles *)files dates:(CUSaveDates *)dates action:(CUSaveInstall)action
                     from:(CKRecord *)record account:(NSString *)account {
    CUCloudSavesConfiguration *config = self.configuration;
    NSError *failure = nil;
    // The game went on during the sync: what the player did since is combined, not replaced.
    if (config.savesInstalled && action == CUSaveInstallReplace) {
        CUSaveVersions *versions = nil;
        CUSaveFiles *local = [self captureLocal:&versions error:&failure];
        NSString *digest = local ? [config.codec digestOfFiles:local] : nil;
        if (!local) {
            [self finish:failure ?: [self syncError:[self text:@"This device’s saves could not be read."]]];
            return;
        }
        if (![digest isEqual:self.localDigest] && [self filesHoldSaves:local]) {
            if (RecordErased(record)) [self finish:nil];   // the next sync asks about the erase
            else [self combine:local versions:versions digest:digest with:files remote:record account:account];
            return;
        }
    }
    if (!CUSaveInstallFilesWithDates(config.saveRoot, files, dates, action, config.layout, config.installOptions,
                                     &failure)) {
        [self finish:failure ?: [self syncError:[self text:@"The iCloud saves could not be installed."]]];
        return;
    }
    // A copy without saves was erased on another device on purpose: start fresh here too.
    if (![self filesHoldSaves:files]) CUSaveMarkFreshStart(config.saveRoot, config.freshStartMarkerName, nil);
    else CUSaveClearFreshStart(config.saveRoot, config.freshStartMarkerName);
    [self log:[NSString stringWithFormat:@"iCloud saves downloaded (%lu files)", (unsigned long)files.count]];
    CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:nil] ?: @{};
    if (config.savesInstalled) config.savesInstalled();
    [self acknowledge:files digest:RecordDigest(record) account:account versions:versions erasedAt:RecordErasedAt(record)];
}

- (void)download:(CKRecord *)remote account:(NSString *)account keepingBackup:(BOOL)keepBackup {
    if (!self.canRestore) {
        self.needsReview = YES;
        [self finish:[self syncError:[self text:@"Close and reopen the app to load the iCloud saves before the game starts."]]];
        return;
    }
    [self readArchiveFor:remote completion:^(CUSaveFiles *files, CUSaveDates *dates, NSError *error) {
        if (!files) {
            [self finish:error ?: [self syncError:[self text:@"The iCloud saves could not be installed."]]];
            return;
        }
        [self installDownloaded:files dates:dates
                         action:(keepBackup ? CUSaveInstallReplaceWithBackup : CUSaveInstallReplace)
                           from:remote account:account];
    }];
}


// Both changed and the game combines them: install the combined copy here, then publish it.
- (void)merge:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
       remote:(CKRecord *)remote account:(NSString *)account {
    NSUUID *request = self.request;
    [self readArchiveFor:remote completion:^(CUSaveFiles *remoteFiles, CUSaveDates *__unused dates, NSError *error) {
        if (self.request != request) return;
        if (!remoteFiles) {
            [self finish:error ?: [self syncError:[self text:@"The iCloud saves could not be read."]]];
            return;
        }
        if (!self.configuration.savesInstalled) {
            [self combine:local versions:versions digest:digest with:remoteFiles remote:remote account:account];
            return;
        }
        // The game went on during the sync: combine what this device has now.
        NSError *failure = nil;
        CUSaveVersions *newest = nil;
        CUSaveFiles *current = [self captureLocal:&newest error:&failure];
        if (!current) {
            [self finish:failure ?: [self syncError:[self text:@"This device’s saves could not be read."]]];
            return;
        }
        [self combine:current versions:newest digest:[self.configuration.codec digestOfFiles:current] with:remoteFiles
               remote:remote account:account];
    }];
}

- (void)combine:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
           with:(CUSaveFiles *)remoteFiles remote:(CKRecord *)remote account:(NSString *)account {
    CUCloudSavesConfiguration *config = self.configuration;
    NSDate *localDate = CUSaveLatestDate(versions), *remoteDate = remote[@"savedAt"] ?: remote.modificationDate;
    CUSaveFiles *merged = nil;
    if (config.mergeWithBase) {
        // Without saves on one side there is no telling "removed" from "lost": nothing is taken away then.
        CUSaveFiles *base = [self filesHoldSaves:local] && [self filesHoldSaves:remoteFiles] ? self.baseFiles : nil;
        merged = config.mergeWithBase(local, localDate, remoteFiles, remoteDate, base);
    } else if (config.merge) {
        merged = config.merge(local, localDate, remoteFiles, remoteDate);
    }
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
    const BOOL changed = ![mergedDigest isEqual:digest];
    if (changed && !CUSaveInstallFiles(config.saveRoot, merged, CUSaveInstallReplace, config.layout,
                                       config.installOptions, &failure)) {
        [self finish:failure ?: [self syncError:[self text:@"The combined saves could not be installed."]]];
        return;
    }
    // This device now has all of iCloud's copy, whether or not the upload below succeeds: from here on only what
    // comes on top of it is this device's own.
    if (config.mergeWithBase) [self rememberSync:remoteFiles digest:RecordDigest(remote) account:account
                                        erasedAt:RecordErasedAt(remote)];
    CUSaveVersions *mergedVersions = [config.layout versionsAtRoot:config.saveRoot error:nil] ?: @{};
    if (changed && config.savesInstalled) config.savesInstalled();
    [self log:[NSString stringWithFormat:@"iCloud saves combined with this device's (%lu files)",
               (unsigned long)merged.count]];
    if ([mergedDigest isEqual:RecordDigest(remote)]) {
        [self acknowledge:merged digest:mergedDigest account:account versions:mergedVersions erasedAt:RecordErasedAt(remote)];
    } else {
        [self upload:merged digest:mergedDigest versions:mergedVersions account:account replacing:remote];
    }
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
        if (!presenter || (self.quietly && presenter.presentedViewController)) {
            [self finish:nil];
            return;
        }
        self.asked = YES;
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

// Some device erased its saves and iCloud's ("This Device and iCloud") since this one last synced, and this one
// still has saves. Never follow silently: erase here too (the same reset, then the erased copy), or, when a new
// game was published after the erase, use that game; or keep this device's saves and publish them over it
// (the erase date stays on the record, so other devices are still asked). Either answer remembers the erase.
- (void)askErase:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
          remote:(CKRecord *)remote account:(NSString *)account {
    self.needsReview = YES;
    if (!self.presenter) {
        [self finish:nil];
        return;
    }
    if (!self.canRestore) {
        [self finish:[self syncError:[self text:@"Saved games were erased on another device. Close and reopen the app to choose whether to erase them here."]]];
        return;
    }
    CUCloudSavesConfiguration *config = self.configuration;
    const BOOL newGame = !RecordErased(remote);
    NSDate *savedAt = remote[@"savedAt"] ?: remote.modificationDate;
    NSString *device = [remote[@"device"] isKindOfClass:NSString.class] ? remote[@"device"] : [self text:@"another device"];
    NSDate *erasedAt = RecordErasedAt(remote) ?: savedAt;
    NSString *erasedBy = RecordErasedBy(remote) ?: device;
    NSMutableString *message = [NSMutableString stringWithFormat:[self text:@"Saved games were erased on %@, %@."],
        erasedBy, erasedAt ? SaveDateLabel(erasedAt) : [self text:@"Date unavailable"]];
    if (newGame) [message appendFormat:@"\n%@", [NSString stringWithFormat:[self text:@"iCloud now holds a newer game from %@, %@."],
        device, savedAt ? SaveDateLabel(savedAt) : [self text:@"Date unavailable"]]];
    [message appendFormat:@"\n\n%@", newGame ?
        [self text:@"Use the New Game replaces this device’s saves, keeping them as a backup here. Keep This Device’s Saves uploads them to iCloud instead."] :
        [self text:@"Erase This Device resets it to a fresh install. Keep This Device’s Saves uploads them to iCloud instead."]];
    NSUUID *request = self.request;
    [self afterWaiting:^(UIViewController *presenter) {
        if (self.request != request) return;
        if (!presenter || (self.quietly && presenter.presentedViewController)) {
            [self finish:nil];
            return;
        }
        self.asked = YES;
        UIAlertController *alert = [UIAlertController alertControllerWithTitle:[self text:@"Erase Saved Games Here Too?"]
            message:message preferredStyle:UIAlertControllerStyleAlert];
        __weak UIAlertController *prompt = alert;
        UIAlertAction *keep = [UIAlertAction actionWithTitle:[self text:@"Keep This Device’s Saves"]
            style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                [self after:prompt from:presenter run:^(UIViewController *controller) {
                    if (self.request != request) return;
                    self.presenter = controller;
                    [self upload:local digest:digest versions:versions account:account replacing:remote];
                }];
            }];
        [alert addAction:keep];
        if (newGame) {
            [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Use the New Game"] style:UIAlertActionStyleDefault
                handler:^(UIAlertAction *__unused action) {
                    if (self.request != request) return;
                    [self after:prompt from:presenter run:^(UIViewController *controller) {
                        if (self.request != request) return;
                        self.presenter = controller;
                        [self download:remote account:account keepingBackup:YES];
                    }];
                }]];
        } else [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Erase This Device"] style:UIAlertActionStyleDestructive
            handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                [self after:prompt from:presenter run:^(UIViewController *controller) {
                    if (self.request != request) return;
                    self.presenter = controller;
                    NSError *failure = nil;
                    if (!CUSaveEraseGameData(config.saveRoot, config.keepsOnErase, config.alsoErases,
                                             config.installOptions, config.freshStartMarkerName, &failure)) {
                        [self finish:failure ?: [self syncError:[self text:@"This device’s saves could not be erased."]]];
                        return;
                    }
                    [self log:@"iCloud saves: erased here too, as on another device"];
                    [self download:remote account:account keepingBackup:NO];
                }];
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
        alert.preferredAction = keep;
        [presenter presentViewController:alert animated:YES completion:nil];
    }];
}

#pragma mark Restore offer

// This device is empty and iCloud holds saves: Restore installs them and turns sync on; Start Fresh
// leaves the marker and turns sync off here, keeping the iCloud copy for other devices. `source` is
// the record offered: the sync record (`remote`) or the one an iCloud erase replaced.
- (void)offer:(CUSaveFiles *)files dates:(CUSaveDates *)dates source:(CKRecord *)source previous:(BOOL)previous
       remote:(CKRecord *)remote account:(NSString *)account {
    CUCloudSavesConfiguration *config = self.configuration;
    NSDate *date = source[@"savedAt"] ?: source.modificationDate;
    NSString *device = [source[@"device"] isKindOfClass:NSString.class] ? source[@"device"] : [self text:@"another device"];
    NSString *from = [NSString stringWithFormat:[self text:(previous ? @"Previous sync from %@, %@" : @"From %@, %@")],
        device, date ? SaveDateLabel(date) : [self text:@"Date unavailable"]];
    NSString *count = [NSString localizedStringWithFormat:[self text:config.saveCountFormat],
        (unsigned long)CUSaveCount(files, config.layout)];
    NSString *message = [NSString stringWithFormat:@"%@\n%@\n\n%@", from, count, previous ?
        [self text:@"Restoring replaces this device’s saves, keeping them as a backup on this device, and turns on iCloud Saves."] :
        [self text:@"Restore installs these saves and turns on iCloud Saves. Start Fresh keeps the iCloud copy and leaves iCloud Saves off on this device."]];
    NSUUID *request = self.request;
    [self afterWaiting:^(UIViewController *presenter) {
        if (self.request != request) return;
        if (!presenter || (self.quietly && presenter.presentedViewController)) {
            [self finish:nil];
            return;
        }
        self.asked = YES;
        UIAlertController *alert = [UIAlertController alertControllerWithTitle:
            (previous ? [self text:@"Restore Erased Saves?"] : [self text:@"Saves Found in iCloud"])
            message:message preferredStyle:UIAlertControllerStyleAlert];
        __weak UIAlertController *prompt = alert;
        UIAlertAction *restore = [UIAlertAction actionWithTitle:[self text:@"Restore"] style:UIAlertActionStyleDefault
            handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                // Once the offer has closed, so progress and any failure can be shown.
                [self after:prompt from:presenter run:^(UIViewController *controller) {
                    if (self.request != request) return;
                    self.presenter = controller;
                    [self restore:files dates:dates source:source previous:previous remote:remote account:account];
                }];
            }];
        [alert addAction:restore];
        void (^proceed)(void) = self.proceed;
        if (previous) {
            [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Cancel"] style:UIAlertActionStyleCancel
                handler:^(UIAlertAction *__unused action) {
                    if (self.request != request) return;
                    self.request = nil;
                    self.operation = nil;
                    self.presenter = nil;
                    self.proceed = nil;
                }]];
            alert.preferredAction = restore;
            [presenter presentViewController:alert animated:YES completion:nil];
            return;
        }
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Start Fresh"] style:UIAlertActionStyleDefault
            handler:^(UIAlertAction *__unused action) {
                if (self.request != request) return;
                NSError *error = nil;
                if (!CUSaveMarkFreshStart(config.saveRoot, config.freshStartMarkerName, &error))
                    [self log:[NSString stringWithFormat:@"iCloud saves: fresh start not recorded: %@", error.localizedDescription]];
                [self setEnabled:NO keepingBaseline:NO];
                [self log:@"iCloud saves: starting fresh on this device"];
                self.request = nil;
                self.operation = nil;
                self.presenter = nil;
                self.proceed = nil;
                if (proceed) proceed();
            }]];
        alert.preferredAction = restore;
        [presenter presentViewController:alert animated:YES completion:nil];
    }];
}

- (void)restore:(CUSaveFiles *)files dates:(CUSaveDates *)dates source:(CKRecord *)source previous:(BOOL)previous
         remote:(CKRecord *)remote account:(NSString *)account {
    CUCloudSavesConfiguration *config = self.configuration;
    [self setEnabled:YES keepingBaseline:YES];
    if (!previous) {
        [self installDownloaded:files dates:dates action:CUSaveInstallReplace from:source account:account];
        return;
    }
    // The erased copy comes back here (this device's saves become a dated backup), then becomes the sync
    // record again, and iCloud drops it.
    NSError *failure = nil;
    if (!CUSaveInstallFilesWithDates(config.saveRoot, files, dates, CUSaveInstallReplaceWithBackup, config.layout,
                                     config.installOptions, &failure)) {
        [self finish:failure ?: [self syncError:[self text:@"The iCloud saves could not be installed."]]];
        return;
    }
    CUSaveClearFreshStart(config.saveRoot, config.freshStartMarkerName);
    [self log:[NSString stringWithFormat:@"iCloud erased saves restored (%lu files)", (unsigned long)files.count]];
    if (config.savesInstalled) config.savesInstalled();
    void (^proceed)(void) = self.proceed;
    if (self.presenter) {
        [self showWaiting:[self text:@"Syncing iCloud Saves"]
                   cancel:(proceed ? [self text:@"Play Offline"] : [self text:@"Cancel"]) from:self.presenter handler:^{
            if (proceed) {
                self.needsReview = YES;
                proceed();
            }
        }];
    }
    CUSaveVersions *versions = [config.layout versionsAtRoot:config.saveRoot error:nil] ?: @{};
    id<CURecordStore> store = self.store;
    CKRecordID *previousID = self.previousRecordID;
    // Once the copy is the sync record again, iCloud drops it (acknowledge clears this block).
    BOOL (^dropCopy)(NSError **) = ^BOOL(NSError **__unused error) {
        [self rememberErasedCopy:nil];
        [store remove:previousID userInitiated:NO completion:^(NSError *failure) {
            if (failure) [self log:[NSString stringWithFormat:@"iCloud erased copy not removed: %@", failure.localizedDescription]];
        }];
        return YES;
    };
    self.afterSync = dropCopy;
    // Undoing the erase: the record is as before it, so devices still on those saves have nothing to ask.
    remote[@"erasedAt"] = RecordErasedAt(source);
    remote[@"erasedBy"] = RecordErasedBy(source);
    [self upload:files digest:[config.codec digestOfFiles:files] versions:versions account:account replacing:remote];
}

// Fetches the sync record in full (and the erased copy, to remember it), and offers the record when it holds
// saves and is not an erase; with nothing to offer, syncs as usual (`syncs`) or plays on.
- (void)lookForOfferWith:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
                    base:(NSString *)base seen:(NSDate *)seen account:(NSString *)account syncs:(BOOL)syncs {
    CUCloudSavesConfiguration *config = self.configuration;
    CKRecordID *recordID = self.recordID, *previousID = self.previousRecordID;
    [self fetch:@[recordID, previousID] fields:nil completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
        if (error) {
            if (syncs) [self finish:error];
            else [self passOn:error];
            return;
        }
        CKRecord *remote = records[recordID];
        [self rememberErasedCopy:records[previousID]];
        CUSaveDates *remoteDates = nil;
        NSError *unreadable = nil;
        CUSaveFiles *remoteFiles = remote ? [self filesOf:remote dates:&remoteDates error:&unreadable] : nil;
        if (unreadable) [self log:[NSString stringWithFormat:@"iCloud saves: record unreadable: %@", unreadable.localizedDescription]];
        switch (cu_save_offer(false, false, true, remoteFiles && CUSaveCount(remoteFiles, config.layout),
                              RecordErased(remote))) {
            case CU_SAVE_OFFER_RECORD:
                [self offer:remoteFiles dates:remoteDates source:remote previous:NO remote:remote account:account];
                break;
            case CU_SAVE_OFFER_NONE:
                if (syncs) [self decide:local versions:versions digest:digest base:base seen:seen account:account remote:remote];
                else [self passOn:nil];
                break;
        }
    }];
}

#pragma mark Sync

// `seen`: the erase this device last synced with (from its baseline).
- (void)decide:(CUSaveFiles *)local versions:(CUSaveVersions *)versions digest:(NSString *)digest
          base:(NSString *)base seen:(nullable NSDate *)seen account:(NSString *)account remote:(CKRecord *)remote {
    NSString *cloudDigest = RecordDigest(remote);
    if (remote && (![cloudDigest isKindOfClass:NSString.class] || cloudDigest.length != 64)) {
        [self finish:[self syncError:[self text:@"This version of the game cannot read the iCloud saves."]]];
        return;
    }
    NSDate *erasedAt = RecordErasedAt(remote);
    base = [self findBase:base account:account remote:remote];
    const CUSaveSyncState state = {
        digest.UTF8String, cloudDigest.UTF8String, base.UTF8String, [self filesHoldSaves:local], RecordErased(remote),
        erasedAt.timeIntervalSince1970, seen.timeIntervalSince1970,
        (self.configuration.merge || self.configuration.mergeWithBase) && self.canRestore};
    switch (cu_save_step(state)) {
        case CU_SAVE_STEP_CURRENT:
            [self acknowledge:local digest:digest account:account versions:versions erasedAt:erasedAt];
            break;
        case CU_SAVE_STEP_UPLOAD:
            [self upload:local digest:digest versions:versions account:account replacing:remote];
            break;
        case CU_SAVE_STEP_DOWNLOAD:
        case CU_SAVE_STEP_TAKE_ERASE:
            [self download:remote account:account keepingBackup:NO];
            break;
        case CU_SAVE_STEP_CHOOSE:
            [self askBetween:local versions:versions digest:digest remote:remote account:account];
            break;
        case CU_SAVE_STEP_MERGE:
            [self merge:local versions:versions digest:digest remote:remote account:account];
            break;
        case CU_SAVE_STEP_ASK_ERASE:
            [self askErase:local versions:versions digest:digest remote:remote account:account];
            break;
        case CU_SAVE_STEP_REPUBLISH_ERASE:
            [self upload:local digest:digest versions:versions account:account replacing:remote erased:YES];
            break;
    }
}

// `syncs`: sync as usual (sync is on). `offers`: before Play, an empty device first looks for saves
// to offer (with `syncs` NO, that is all it does, and any failure plays on quietly).
- (void)startFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore allowAccountChange:(BOOL)allowAccountChange
           offers:(BOOL)offers syncs:(BOOL)syncs quietly:(BOOL)quietly proceed:(void (^)(void))proceed {
    if (self.request || !self.availableInBuild || (syncs && !self.enabled) || (!syncs && !offers)) return;
    [self prepareCloud];
    CUCloudSavesConfiguration *config = self.configuration;
    self.request = [NSUUID UUID];
    self.canRestore = canRestore;
    self.presenter = presenter;
    self.proceed = proceed;
    self.quietly = quietly;
    self.asked = NO;
    self.baseFiles = nil;
    NSError *error = nil;
    CUSaveVersions *versions = nil;
    CUSaveFiles *local = [self captureLocal:&versions error:&error];
    if (!local) {
        if (syncs) [self finish:error ?: [self syncError:[self text:@"This device’s saves could not be read."]]];
        else [self passOn:error];
        return;
    }
    const BOOL offer = offers && presenter && canRestore && ![self filesHoldSaves:local] && !self.freshStartChosen;
    if (!syncs && !offer) {
        [self passOn:nil];
        return;
    }

    NSString *digest = [config.codec digestOfFiles:local];
    self.localDigest = digest;
    NSDictionary *baseline = [NSUserDefaults.standardUserDefaults dictionaryForKey:self.baselineKey];
    NSUUID *request = self.request;
    if (presenter && !quietly) {
        [self showWaiting:(syncs ? [self text:@"Syncing iCloud Saves"] : [self text:@"Checking iCloud for Saves"])
                   cancel:(proceed ? [self text:@"Play Offline"] : [self text:@"Cancel"]) from:presenter handler:^{
            if (proceed) {
                self.needsReview = YES;
                proceed();
            }
        }];
    }
    [self.store fetchAccount:^(NSString *account, NSError *failure) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request != request) return;
            if (!account || failure) {
                NSError *error = failure ?: [self syncError:[self text:@"Sign in to iCloud to sync saves."]];
                if (syncs) [self finish:error];
                else [self passOn:error];
                return;
            }
            id previous = [baseline[@"account"] isKindOfClass:NSString.class] ? baseline[@"account"] : nil;
            BOOL accountChanged = previous && ![previous isEqual:account];
            if (syncs && accountChanged && !allowAccountChange && !config.followsAccountChanges) {
                self.needsReview = YES;
                [self finish:[self syncError:[NSString stringWithFormat:
                    [self text:@"Your iCloud account changed. To switch accounts, open %@, then turn iCloud Saves off and back on."],
                    [self text:config.settingsLocationName]]]];
                return;
            }
            id stored = accountChanged ? nil : baseline[@"digest"];
            NSString *base = [stored isKindOfClass:NSString.class] ? stored : nil;
            id seenErase = accountChanged ? nil : baseline[@"erasedAt"];
            NSDate *seen = [seenErase isKindOfClass:NSDate.class] ? seenErase : nil;
            if (offer) {
                [self lookForOfferWith:local versions:versions digest:digest base:base seen:seen account:account
                                 syncs:syncs];
                return;
            }
            CKRecordID *recordID = self.recordID, *previousID = self.previousRecordID;
            [self fetch:@[recordID, previousID] fields:@[@"digest", @"device", @"savedAt", @"erasedAt", @"erasedBy"]
             completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
                if (error) {
                    [self finish:error];
                    return;
                }
                [self rememberErasedCopy:records[previousID]];
                [self decide:local versions:versions digest:digest base:base seen:seen account:account
                      remote:records[recordID]];
            }];
        });
    }];
}

#pragma mark Erasing

- (void)eraseFrom:(UIViewController *)presenter includingCloud:(BOOL)includeCloud {
    CUCloudSavesConfiguration *config = self.configuration;
    __weak UIViewController *owner = presenter;
    void (^erased)(NSString *) = ^(NSString *message) {
        UIViewController *controller = owner;
        if (controller.viewIfLoaded.window && !controller.presentedViewController)
            [self presentNotice:[self text:@"Saved Games Erased"] message:message from:controller];
    };
    BOOL (^eraseHere)(NSError **) = ^BOOL(NSError **error) {
        if (!CUSaveEraseGameData(config.saveRoot, config.keepsOnErase, config.alsoErases, config.installOptions,
                                 config.freshStartMarkerName, error)) return NO;
        self.lastVersions = [config.layout versionsAtRoot:config.saveRoot error:nil];
        [self log:@"iCloud saves: this device's game data erased"];
        if (config.savesInstalled) config.savesInstalled();
        return YES;
    };
    if (!includeCloud) {
        NSError *error = nil;
        if (!eraseHere(&error)) {
            [self presentNotice:[self text:@"Saved Games Not Erased"] message:[self errorLabel:error] ?:
                [self text:@"This device’s saves could not be erased."] from:presenter];
            return;
        }
        [self setEnabled:NO keepingBaseline:NO];
        // Sync is off now: say so, and where to turn it back on (a Settings-bundle switch names the Settings app
        // in settingsLocationName, for example "Settings > <Game>").
        erased(self.availableInBuild ? [NSString stringWithFormat:[self text:@"iCloud keeps its copy, and iCloud Saves is now off on this device. To sync again, turn it back on in %@."],
            [self text:config.settingsLocationName]] : [self text:@"This device starts fresh."]);
        return;
    }

    // iCloud first: the record is replaced by this device's erased state (the files an erase keeps),
    // keeping the replaced one as the previous sync when it holds saves; then this device erases.
    [self prepareCloud];
    NSError *error = nil;
    CUSaveVersions *versions = nil;
    CUSaveFiles *local = [self captureLocal:&versions error:&error];
    if (!local) {
        [self presentNotice:[self text:@"Saved Games Not Erased"] message:[self errorLabel:error] ?:
            [self text:@"This device’s saves could not be read."] from:presenter];
        return;
    }
    // The synced files the erase keeps (usually none) become the iCloud copy.
    NSMutableDictionary<NSString *, NSData *> *keptFiles = [NSMutableDictionary dictionary];
    if (config.keepsOnErase) for (NSString *path in local) if (config.keepsOnErase(path)) keptFiles[path] = local[path];
    CUSaveFiles *kept = keptFiles;
    NSMutableDictionary<NSString *, NSArray<NSNumber *> *> *keptVersions = [NSMutableDictionary dictionary];
    for (NSString *path in kept) if (versions[path]) keptVersions[path] = versions[path];
    NSString *keptDigest = [config.codec digestOfFiles:kept];
    self.request = [NSUUID UUID];
    self.canRestore = NO;
    self.quietly = NO;
    self.presenter = presenter;
    NSString *done = [self text:@"Erased here and in iCloud. Your other devices ask before erasing theirs. To undo, choose iCloud Saves → Restore Erased Saves."];
    self.proceed = ^{ erased(done); };
    NSUUID *request = self.request;
    [self showWaiting:[self text:@"Erasing Saved Games"] cancel:[self text:@"Cancel"] from:presenter handler:nil];
    [self.store fetchAccount:^(NSString *account, NSError *failure) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request != request) return;
            if (!account || failure) {
                [self finish:failure ?: [self syncError:[self text:@"Sign in to iCloud to sync saves."]]];
                return;
            }
            [self fetch:@[self.recordID] fields:nil completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
                if (error) {
                    [self finish:error];
                    return;
                }
                CKRecord *remote = records[self.recordID];
                // A new erase, even over an earlier one: this device, now. Later uploads carry it forward.
                CKRecord *target = remote ?: [[CKRecord alloc] initWithRecordType:config.recordType recordID:self.recordID];
                void (^publish)(void) = ^{
                    self.afterSync = eraseHere;
                    NSDate *now = NSDate.date;
                    NSString *device = UIDevice.currentDevice.model;
                    target[@"device"] = device;
                    target[@"savedAt"] = now;
                    target[@"erasedAt"] = now;
                    target[@"erasedBy"] = device;
                    [self upload:kept digest:keptDigest versions:keptVersions account:account replacing:target erased:YES];
                };
                CUSaveFiles *remoteFiles = remote ? [self filesOf:remote dates:NULL error:nil] : nil;
                CKAsset *asset = remote[@"archive"];
                if (!remoteFiles || !CUSaveCount(remoteFiles, config.layout) || !asset.fileURL) {
                    publish();   // nothing worth keeping (an earlier previous sync stays)
                    return;
                }
                NSURL *copyURL = [NSFileManager.defaultManager.temporaryDirectory URLByAppendingPathComponent:
                    [NSString stringWithFormat:@"%@-%@.plist", config.assetFilePrefix, NSUUID.UUID.UUIDString]];
                NSError *copyError = nil;
                if (![NSFileManager.defaultManager copyItemAtURL:asset.fileURL toURL:copyURL error:&copyError]) {
                    [self finish:copyError];
                    return;
                }
                CKRecord *kept = [[CKRecord alloc] initWithRecordType:config.recordType recordID:self.previousRecordID];
                kept[@"archive"] = [[CKAsset alloc] initWithFileURL:copyURL];
                for (NSString *key in @[@"digest", @"device", @"savedAt", @"erasedAt", @"erasedBy"]) kept[key] = remote[key];
                [self save:kept ifUnchanged:NO completion:^(CKRecord *saved, NSError *error) {
                    [NSFileManager.defaultManager removeItemAtURL:copyURL error:nil];
                    if (error || !saved) {
                        [self finish:error ?: [self syncError:[self text:@"iCloud could not confirm the upload."]]];
                        return;
                    }
                    [self log:@"iCloud saves: replaced record kept as the erased copy"];
                    [self rememberErasedCopy:saved];
                    publish();
                }];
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

// Runs `action` once `prompt` has finished dismissing, so it can present; with nil when `presenter` has
// left its window.
- (void)after:(UIAlertController *)prompt from:(UIViewController *)presenter
          run:(void (^)(UIViewController *_Nullable))action {
    __weak UIViewController *owner = presenter;
    __weak UIAlertController *weakPrompt = prompt;
    dispatch_async(dispatch_get_main_queue(), ^{
        id<UIViewControllerTransitionCoordinator> transition = weakPrompt.transitionCoordinator;
        void (^start)(void) = ^{
            UIViewController *controller = owner;
            action(controller.viewIfLoaded.window ? controller : nil);
        };
        if (!transition || ![transition animateAlongsideTransition:nil completion:^(
                id<UIViewControllerTransitionCoordinatorContext> __unused context) { start(); }]) start();
    });
}

- (void)beforePlayFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore proceed:(void (^)(void))proceed {
    const BOOL enabled = self.enabled;
    void (^play)(void) = [proceed copy];
    proceed = ^{
        self.playStarted = YES;   // the game reads its saves now: erasing waits for the next launch
        play();
    };
    // Sync off: only an empty device that may still restore looks in iCloud.
    if (!self.availableInBuild ||
        (!enabled && (!self.configuration.offersRestore || !canRestore || self.freshStartChosen ||
                      ![self deviceHasNoSaves]))) {
        proceed();
        return;
    }
    if (presenter.presentedViewController) return;
    if (!self.request) {
        [self startFrom:presenter canRestore:canRestore allowAccountChange:NO offers:self.configuration.offersRestore
                  syncs:enabled quietly:NO proceed:proceed];
    } else if (!self.presenter) {
        [self presentNotice:[self text:@"iCloud upload in progress"]
                    message:[self text:@"Try Play again when the upload finishes."] from:presenter];
    }
}

- (void)syncQuietlyFrom:(UIViewController *)presenter {
    CUCloudSavesConfiguration *config = self.configuration;
    if (!config.savesInstalled || self.request || !self.availableInBuild) return;
    const BOOL enabled = self.enabled;
    // Sync off: only an empty device that may still restore looks in iCloud.
    if (!enabled && (!config.offersRestore || self.freshStartChosen || ![self deviceHasNoSaves])) return;
    [self startFrom:presenter canRestore:YES allowAccountChange:NO offers:config.offersRestore syncs:enabled quietly:YES
            proceed:nil];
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
    __weak UIAlertController *prompt = alert;
    NSString *enabledKey = self.enabledKey;
    [alert addAction:[UIAlertAction actionWithTitle:(enabled ? [self text:@"Sync Now"] : [self text:@"Turn On"])
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
            [NSUserDefaults.standardUserDefaults setBool:YES forKey:enabledKey];
            // Let UIKit finish dismissing this prompt before showing sync progress.
            [self after:prompt from:presenter run:^(UIViewController *controller) {
                if (controller) [self startFrom:controller canRestore:canRestore allowAccountChange:!enabled offers:NO syncs:YES quietly:NO proceed:nil];
            }];
        }]];
    if (enabled) {
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Turn Off on This Device"]
            style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
                [NSUserDefaults.standardUserDefaults setBool:NO forKey:enabledKey];
            }]];
    }
    // The copy "This Device and iCloud" kept: never offered on its own, only here.
    if (self.hasErasedCopy) {
        [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Restore Erased Saves"]
            style:UIAlertActionStyleDefault handler:^(UIAlertAction *__unused action) {
                [self after:prompt from:presenter run:^(UIViewController *controller) {
                    if (controller) [self restoreErasedFrom:controller canRestore:canRestore];
                }];
            }]];
    }
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Cancel"] style:UIAlertActionStyleCancel handler:nil]];
    [presenter presentViewController:alert animated:YES completion:nil];
}

- (void)eraseSavesFrom:(UIViewController *)presenter {
    [self eraseSavesFrom:presenter canErase:!self.playStarted];
}

- (void)eraseSavesFrom:(UIViewController *)presenter canErase:(BOOL)canErase {
    if (presenter.presentedViewController) return;
    if (self.request) {
        if (!self.presenter) [self presentNotice:[self text:@"iCloud upload in progress"]
                                         message:[self text:@"Try again when the upload finishes."] from:presenter];
        return;
    }
    if (!canErase) {
        [self presentNotice:[self text:@"Erase Saved Games"]
                    message:[self text:@"Close and reopen the app to erase saves before the game starts."] from:presenter];
        return;
    }
    // Two short steps, so each fits an iPhone in landscape: what an erase does, then whether iCloud's copy goes too.
    const BOOL cloud = self.availableInBuild;
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:[self text:@"Erase Saved Games?"]
        message:[self text:@"This resets the game to a fresh install: its saves and settings are erased. The launcher’s settings stay."]
        preferredStyle:UIAlertControllerStyleAlert];
    __weak UIAlertController *prompt = alert;
    [alert addAction:[UIAlertAction actionWithTitle:(cloud ? [self text:@"Erase…"] : [self text:@"Erase"])
        style:UIAlertActionStyleDestructive handler:^(UIAlertAction *__unused action) {
            [self after:prompt from:presenter run:^(UIViewController *controller) {
                if (!controller) return;
                if (cloud) [self chooseEraseScopeFrom:controller];
                else [self eraseFrom:controller includingCloud:NO];
            }];
        }]];
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Cancel"] style:UIAlertActionStyleCancel handler:nil]];
    [presenter presentViewController:alert animated:YES completion:nil];
}

- (void)chooseEraseScopeFrom:(UIViewController *)presenter {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:[self text:@"Erase the iCloud Copy Too?"]
        message:[self text:@"This Device Only keeps it for your other devices and turns iCloud Saves off here. With This Device and iCloud, they ask before erasing theirs."]
        preferredStyle:UIAlertControllerStyleAlert];
    __weak UIAlertController *prompt = alert;
    // The safe choice first: iCloud keeps its copy.
    UIAlertAction *only = [UIAlertAction actionWithTitle:[self text:@"This Device Only"] style:UIAlertActionStyleDestructive
        handler:^(UIAlertAction *__unused action) {
            [self after:prompt from:presenter run:^(UIViewController *controller) {
                if (controller) [self eraseFrom:controller includingCloud:NO];
            }];
        }];
    [alert addAction:only];
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"This Device and iCloud"]
        style:UIAlertActionStyleDestructive handler:^(UIAlertAction *__unused action) {
            [self after:prompt from:presenter run:^(UIViewController *controller) {
                if (controller && !self.request) [self eraseFrom:controller includingCloud:YES];
            }];
        }]];
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"Cancel"] style:UIAlertActionStyleCancel handler:nil]];
    alert.preferredAction = only;
    [presenter presentViewController:alert animated:YES completion:nil];
}

- (BOOL)seedSimulatedRecordWithFiles:(CUSaveFiles *)files device:(NSString *)device savedAt:(NSDate *)savedAt {
#if TARGET_OS_SIMULATOR
    CUCloudSavesConfiguration *config = self.configuration;
    NSURL *directory = config.simulatedCloudDirectory;
    if (!directory) return NO;
    NSURL *base = [directory URLByAppendingPathComponent:config.recordName];
    NSURL *plist = [base URLByAppendingPathExtension:@"plist"];
    if ([NSFileManager.defaultManager fileExistsAtPath:plist.path]) return NO;
    if (![NSFileManager.defaultManager createDirectoryAtURL:directory withIntermediateDirectories:YES attributes:nil
                                                     error:nil] ||
        ![config.codec writeFiles:files toURL:[base URLByAppendingPathExtension:@"archive"]
                            limit:config.maxArchiveBytes error:nil]) return NO;
    return [@{@"type":config.recordType, @"digest":[config.codec digestOfFiles:files], @"device":device,
              @"savedAt":savedAt} writeToURL:plist error:nil];
#else
    (void)files; (void)device; (void)savedAt;
    return NO;
#endif
}

// Restore Erased Saves (the iCloud Saves menu): fetches the erased copy and the sync record, confirms, then
// installs the copy, turns sync on and publishes it again.
- (void)restoreErasedFrom:(UIViewController *)presenter canRestore:(BOOL)canRestore {
    if (self.request || presenter.presentedViewController || !self.availableInBuild) return;
    if (!canRestore) {
        [self presentNotice:[self text:@"Restore Erased Saves"]
                    message:[self text:@"Close and reopen the app to load the iCloud saves before the game starts."]
                       from:presenter];
        return;
    }
    [self prepareCloud];
    self.request = [NSUUID UUID];
    self.canRestore = YES;
    self.quietly = NO;
    self.presenter = presenter;
    self.proceed = nil;
    NSUUID *request = self.request;
    [self showWaiting:[self text:@"Syncing iCloud Saves"] cancel:[self text:@"Cancel"] from:presenter handler:nil];
    [self.store fetchAccount:^(NSString *account, NSError *failure) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.request != request) return;
            if (!account || failure) {
                [self finish:failure ?: [self syncError:[self text:@"Sign in to iCloud to sync saves."]]];
                return;
            }
            CKRecordID *recordID = self.recordID, *previousID = self.previousRecordID;
            [self fetch:@[recordID, previousID] fields:nil
             completion:^(NSDictionary<CKRecordID *, CKRecord *> *records, NSError *error) {
                if (error) {
                    [self finish:error];
                    return;
                }
                CKRecord *previous = records[previousID];
                [self rememberErasedCopy:previous];
                NSError *unreadable = nil;
                CUSaveDates *dates = nil;
                CUSaveFiles *files = previous ? [self filesOf:previous dates:&dates error:&unreadable] : nil;
                if (!files) {
                    [self finish:unreadable ?: [self syncError:[self text:@"No erased saves were found in iCloud."]]];
                    return;
                }
                [self offer:files dates:dates source:previous previous:YES remote:records[recordID] account:account];
            }];
        });
    }];
}

- (BOOL)seedSimulatedErasedRecordFromDevice:(NSString *)device newGame:(CUSaveFiles *)newGame {
#if TARGET_OS_SIMULATOR
    CUCloudSavesConfiguration *config = self.configuration;
    NSURL *directory = config.simulatedCloudDirectory;
    if (!directory) return NO;
    NSURL *base = [directory URLByAppendingPathComponent:config.recordName];
    CUSaveFiles *files = newGame ?: @{};
    if (![NSFileManager.defaultManager createDirectoryAtURL:directory withIntermediateDirectories:YES attributes:nil
                                                     error:nil] ||
        ![config.codec writeFiles:files toURL:[base URLByAppendingPathExtension:@"archive"]
                            limit:config.maxArchiveBytes error:nil]) return NO;
    NSString *digest = [config.codec digestOfFiles:files];
    if (!newGame) digest = [ErasedDigestPrefix stringByAppendingString:digest];
    NSDate *erasedAt = NSDate.date;
    return [@{@"type":config.recordType, @"digest":digest, @"device":device,
              @"savedAt":(newGame ? [erasedAt dateByAddingTimeInterval:60] : erasedAt),
              @"erasedAt":erasedAt, @"erasedBy":device} writeToURL:[base URLByAppendingPathExtension:@"plist"] error:nil];
#else
    (void)device; (void)newGame;
    return NO;
#endif
}

- (void)uploadChangesInBackground:(BOOL)background {
    if (!self.enabled || self.needsReview || (self.presenter && (!self.quietly || self.asked))) return;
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
    // A game that reads its saves again can take what another device did meanwhile.
    if (!self.request) [self startFrom:nil canRestore:config.savesInstalled != nil allowAccountChange:NO offers:NO syncs:YES
                               quietly:NO proceed:nil];
}
@end

bool CUCloudSavesAvailable(void) { return sharedSync.availableInBuild; }

void CUCloudSavesUploadChanges(bool background) { [sharedSync uploadChangesInBackground:background]; }
