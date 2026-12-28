// Simulator test for quiet syncs and merging with a base: two devices (two save folders) share one simulated
// iCloud. Each save is one number, a count that both add to and take from.
// Build and run: CloudSaves/tests/run_tests.sh <scratch dir> <booted Simulator's UDID>
#import "CUCloudSaves.h"
#import <CloudKit/CloudKit.h>
#import <objc/runtime.h>

static int failures, checks;
#define CHECK(cond) do { ++checks; if (!(cond)) { ++failures; fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #cond); } } while (0)

typedef enum { AnswerNormal, AnswerLost, AnswerNeverSent } Answer;
static Answer nextSave;
static IMP realSave;

// The simulated iCloud's save, whose next answer can be lost (the record is saved) or which never gets there.
static id FlakySave(id self, SEL command, CKRecord *record, BOOL ifUnchanged, BOOL userInitiated,
                    void (^completion)(CKRecord *, NSError *)) {
    const Answer answer = nextSave;
    nextSave = AnswerNormal;
    if (answer == AnswerNeverSent) {
        completion(nil, [NSError errorWithDomain:CKErrorDomain code:CKErrorNetworkFailure userInfo:nil]);
        return nil;
    }
    void (^lost)(CKRecord *, NSError *) = ^(CKRecord *__unused saved, NSError *__unused error) {
        completion(nil, [NSError errorWithDomain:CKErrorDomain code:CKErrorNetworkFailure userInfo:nil]);
    };
    return ((id(*)(id, SEL, CKRecord *, BOOL, BOOL, id))realSave)(self, command, record, ifUnchanged, userInitiated,
                                                                  answer == AnswerLost ? lost : completion);
}

@interface Device : NSObject
@property(nonatomic, strong) CUCloudSaves *saves;
@property(nonatomic, strong) NSURL *root;
@property(nonatomic) NSInteger installs, merges, merged;
@property(nonatomic) BOOL hadBase;
@property(nonatomic) NSInteger memory;     // added when the sync reads the saves
@end

@implementation Device
- (instancetype)initIn:(NSURL *)folder named:(NSString *)name {
    if ((self = [super init])) {
        _root = [folder URLByAppendingPathComponent:name isDirectory:YES];
        [NSFileManager.defaultManager createDirectoryAtURL:_root withIntermediateDirectories:YES attributes:nil error:nil];
        CUFileTreeSaveLayout *layout = [[CUFileTreeSaveLayout alloc] initWithFilter:^BOOL(NSArray<NSString *> *parts) {
            return [parts isEqual:@[@"count"]];
        }];
        CUCloudSavesConfiguration *config = [CUCloudSavesConfiguration configurationWithSaveRoot:_root layout:layout];
        config.defaultsPrefix = [NSUUID.UUID.UUIDString stringByAppendingString:name];
        config.simulatedCloudDirectory = [folder URLByAppendingPathComponent:@"iCloud" isDirectory:YES];
        config.uploadInterval = config.retryDelay = 0;
        config.log = ^(NSString *__unused message) {};
        __weak Device *device = self;
        config.savesWillBeRead = ^{
            if (!device.memory) return;
            const NSInteger memory = device.memory;
            device.memory = 0;
            device.count += memory;
        };
        config.savesInstalled = ^{ ++device.installs; };
        config.mergeWithBase = ^CUSaveFiles *(CUSaveFiles *local, NSDate *__unused d1, CUSaveFiles *remote, NSDate *__unused d2,
                                              CUSaveFiles *base) {
            const NSInteger mine = [Device read:local[@"count"]], theirs = [Device read:remote[@"count"]];
            ++device.merges;
            device.hadBase = base != nil;
            const NSInteger sum = base ? mine + theirs - [Device read:base[@"count"]] : MAX(mine, theirs);
            return @{@"count": [Device write:sum]};
        };
        [NSUserDefaults.standardUserDefaults setBool:YES forKey:[config.defaultsPrefix stringByAppendingString:@"CloudSavesEnabled"]];
        _saves = [[CUCloudSaves alloc] initWithConfiguration:config];
    }
    return self;
}
+ (NSInteger)read:(NSData *)data { return [[NSString alloc] initWithData:data ?: NSData.data encoding:NSUTF8StringEncoding].integerValue; }
+ (NSData *)write:(NSInteger)count { return [@(count).stringValue dataUsingEncoding:NSUTF8StringEncoding]; }
- (NSURL *)file { return [self.root URLByAppendingPathComponent:@"count"]; }
- (NSInteger)count { return [Device read:[NSData dataWithContentsOfURL:self.file]]; }
- (void)setCount:(NSInteger)count { [[Device write:count] writeToURL:self.file atomically:YES]; }
- (void)start { [self.saves syncQuietlyFrom:nil]; }
- (void)wait {
    NSDate *end = [NSDate dateWithTimeIntervalSinceNow:20];
    while (self.saves.busy && end.timeIntervalSinceNow > 0)
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.02]];
    CHECK(!self.saves.busy);
}
- (void)sync { [self start]; [self wait]; }
@end

int main(void) {
    @autoreleasepool {
        Method save = class_getInstanceMethod(NSClassFromString(@"CUFolderStore"), @selector(save:ifUnchanged:userInitiated:completion:));
        realSave = method_setImplementation(save, (IMP)FlakySave);
        NSURL *folder = [NSFileManager.defaultManager.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
        Device *a = [[Device alloc] initIn:folder named:@"a"], *b = [[Device alloc] initIn:folder named:@"b"];

        // First syncs: a's saves go up; b, with other saves and nothing in common, loses nothing.
        a.count = 10;
        [a sync];
        b.count = 4;
        [b sync];
        CHECK(b.count == 10 && b.merges == 1 && !b.hadBase && b.installs == 1);

        // Both add: both count. One takes on purpose: it stays taken.
        a.count = 13;
        b.count = 15;
        [a sync];
        [b sync];
        CHECK(b.hadBase && b.count == 18);
        [a sync];
        CHECK(a.count == 18 && a.installs == 1);
        a.count = 8;
        b.count = 19;
        [a sync];
        [b sync];
        [a sync];
        CHECK(a.count == 9 && b.count == 9);

        // The upload reached iCloud, but its answer was lost: not counted twice.
        a.count = 12;
        nextSave = AnswerLost;
        [a sync];
        a.count = 13;
        [a sync];
        CHECK(a.count == 13);
        [b sync];
        CHECK(b.count == 13);
        // The same, and the other device synced in between: no telling, so nothing is lost and nothing doubles.
        a.count = 14;
        nextSave = AnswerLost;
        [a sync];
        b.count = 15;
        [b sync];
        CHECK(b.count == 16);
        a.count = 15;
        [a sync];
        CHECK(!a.hadBase && a.count == 16);
        // An upload that never arrived, after combining: what came from iCloud isn't added again.
        [b sync];
        a.count = 17;
        b.count = 18;
        [a sync];
        nextSave = AnswerNeverSent;
        [b sync];
        CHECK(b.count == 19);
        [b sync];
        [a sync];
        CHECK(a.count == 19 && b.count == 19);

        // The game goes on during a sync that downloads: what was done meanwhile counts too, in memory included.
        a.count = 25;
        [a sync];
        [b start];
        b.count = 20;
        b.memory = 1;
        [b wait];
        CHECK(b.count == 27);
        [a sync];
        CHECK(a.count == 27);

        // While playing, an upload that finds a newer copy combines them.
        a.count = 28;
        [a sync];
        b.count = 29;
        [b.saves uploadChangesInBackground:NO];
        [b wait];
        CHECK(b.count == 30 && !b.saves.needsReview);

        // An emptied device takes nothing away from iCloud (without a presenter, the offer waits).
        [a sync];
        [NSFileManager.defaultManager removeItemAtURL:b.file error:nil];
        [b sync];
        a.count = 31;
        [a sync];
        CHECK(a.count == 31);

        [NSFileManager.defaultManager removeItemAtURL:folder error:nil];
    }
    printf("cloud saves quiet sync: %d checks, %d failures\n", checks, failures);
    return failures != 0;
}
