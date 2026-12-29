// Pre-launch settings menu: page building, focus, rail/detail layout, fold and
// occlusion handling, navigation by touch, pointer, keyboard and controller.
// The game's option set, palette and custom pages stay in the app.
#import "CULauncher.h"
#import "CUAudioSession.h"
#import "CUPowerSaving.h"
#import "CUSpatialAudio.h"
#import "CUInputDevices.h"
#import "CUInputIcons.h"
#import "CUMenuNavigation.h"

#import <GameController/GameController.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

NSString *CUSettingsCategoryTitle(CUSettingsCategory category) {
    switch (category) {
        case CUSettingsCategoryTouch: return @"Touch";
        case CUSettingsCategoryController: return @"Controller";
        case CUSettingsCategoryKeyboard: return @"Keyboard & mouse";
        case CUSettingsCategoryDisplay: return @"Display & Sound";
        case CUSettingsCategoryAccessibility: return @"Accessibility";
        case CUSettingsCategoryProgression: return @"Saves & Progression";
    }
    return @"";
}

NSArray<NSNumber *> *CUSettingsAllCategories(void) {
    return @[@(CUSettingsCategoryTouch), @(CUSettingsCategoryController), @(CUSettingsCategoryKeyboard),
             @(CUSettingsCategoryDisplay), @(CUSettingsCategoryAccessibility), @(CUSettingsCategoryProgression)];
}

static NSString *DefaultSummary(CUSettingsCategory category) {
    switch (category) {
        case CUSettingsCategoryTouch: return @"Layout, movement and aim";
        case CUSettingsCategoryController: return @"Sticks, vibration and bindings";
        case CUSettingsCategoryKeyboard: return @"Key bindings and mouse sensitivity";
        case CUSettingsCategoryDisplay: return @"Picture and performance";
        case CUSettingsCategoryAccessibility: return @"Text, subtitles and motion";
        case CUSettingsCategoryProgression: return @"Saves and progress";
    }
    return nil;
}

static NSString *CategoryIcon(CUSettingsCategory category) {
    switch (category) {
        case CUSettingsCategoryTouch: return @"hand.tap";
        case CUSettingsCategoryController: return @"gamecontroller";
        case CUSettingsCategoryKeyboard: return @"keyboard";
        case CUSettingsCategoryDisplay: return @"display";
        case CUSettingsCategoryAccessibility: return @"accessibility";
        case CUSettingsCategoryProgression: return @"icloud";
    }
    return nil;
}

#pragma mark - Settings store

@implementation CUSettingsStore
- (instancetype)initWithKeyPrefix:(NSString *)prefix defaults:(NSDictionary<NSString *, id> *)defaults {
    if ((self = [super init])) {
        _keyPrefix = [prefix copy];
        _defaults = [defaults copy];
        _userDefaults = NSUserDefaults.standardUserDefaults;
    }
    return self;
}

- (NSString *)keyForName:(NSString *)name { return [self.keyPrefix stringByAppendingString:name]; }

- (id)valueForKey:(NSString *)key invalid:(BOOL *)invalid {
    id fallback = self.defaults[key];
    id value = [self.userDefaults objectForKey:key];
    if (!value) return fallback;
    Class type = [fallback isKindOfClass:NSNumber.class] ? NSNumber.class :
        [fallback isKindOfClass:NSString.class] ? NSString.class :
        [fallback isKindOfClass:NSDictionary.class] ? NSDictionary.class :
        [fallback isKindOfClass:NSArray.class] ? NSArray.class : NSObject.class;
    BOOL valid = [value isKindOfClass:type] && (!self.validator || self.validator(key, value));
    if (!valid && invalid) *invalid = YES;
    return valid ? value : fallback;
}

- (BOOL)hasInvalidValues {
    BOOL invalid = NO;
    for (NSString *key in self.defaults) [self valueForKey:key invalid:&invalid];
    return invalid;
}

- (BOOL)saveDraft:(NSDictionary<NSString *, id> *)draft comparedWith:(NSDictionary<NSString *, id> *)saved {
    BOOL changed = NO;
    for (NSString *key in self.defaults) {
        id value = draft[key];
        if (value && ![value isEqual:saved[key]]) {
            [self.userDefaults setObject:value forKey:key];
            changed = YES;
        }
    }
    return changed;
}
@end

#pragma mark - Style

@implementation CULauncherPalette
- (instancetype)init {
    if ((self = [super init])) {
        _background = UIColor.systemBackgroundColor;
        _interfaceStyle = UIUserInterfaceStyleUnspecified;
        _ink = UIColor.labelColor;
        _secondaryInk = UIColor.secondaryLabelColor;
        _surface = UIColor.secondarySystemBackgroundColor;
        _surfaceIsLight = YES;
        _primaryFill = UIColor.tintColor;
        _primaryInk = UIColor.whiteColor;
        _selectedFill = UIColor.tintColor;
        _selectedInk = UIColor.whiteColor;
        _outline = UIColor.separatorColor;
        _focusOnLight = UIColor.labelColor;
        _focusOnDark = UIColor.whiteColor;
        _sectionHeading = UIColor.labelColor;
    }
    return self;
}
@end

@implementation CULauncherStyle
+ (instancetype)systemStyle { return [self new]; }
- (instancetype)init {
    if ((self = [super init])) {
        _home = [CULauncherPalette new];
        _pause = [CULauncherPalette new];
        _pause.interfaceStyle = UIUserInterfaceStyleDark;
        _pause.surfaceIsLight = NO;
        _maximumContentWidth = 780;
    }
    return self;
}
@end

#pragma mark - Views

@interface CULauncherScrollView : UIScrollView
@end
@implementation CULauncherScrollView
- (BOOL)touchesShouldCancelInContentView:(UIView *)view {
    return [view isKindOfClass:UIControl.class] || [super touchesShouldCancelInContentView:view];
}
@end

@interface CULauncherInputView : UIView
@end
@implementation CULauncherInputView
- (BOOL)canBecomeFirstResponder { return YES; }
@end

@interface CULauncherPage : NSObject
@property(nonatomic, copy) NSString *title;
@property(nonatomic, copy, nullable) NSString *returnFocus, *backTitle;
@property(nonatomic, copy) void (^build)(CULauncherBuilder *);
@property(nonatomic, copy, nullable) BOOL (^presses)(NSSet<UIPress *> *, BOOL);
@end
@implementation CULauncherPage
@end

// The navigation display link's target: the link retains it, not the launcher.
@interface CULauncherFrameTarget : NSObject
@property(nonatomic, weak) CULauncher *launcher;
@end

@interface CULauncher () <UIDocumentPickerDelegate>
@property(nonatomic, readwrite) BOOL fromPause, settingsVisible;
@property(nonatomic, readwrite) CUSettingsCategory category;
@property(nonatomic, readwrite) BOOL showingCategoryIndex;
@property(nonatomic) BOOL settingsConsole, hingeRefreshPending, invalidOptions;
@property(nonatomic, readwrite, nullable) NSMutableDictionary<NSString *, id> *draft;
@property(nonatomic, copy, nullable) NSDictionary<NSString *, id> *savedOptions;
@property(nonatomic, readwrite, nullable) NSProgress *importProgress;
@property(nonatomic, weak, nullable) UILabel *importLabel;
@property(nonatomic, strong) CULauncherScrollView *scroll;
@property(nonatomic, strong) UIImageView *backdrop;
@property(nonatomic, copy, nullable) NSURL *backdropURL;
@property(nonatomic, strong) UIStackView *chrome, *columns;
@property(nonatomic, strong, nullable) UIStackView *pageStack, *stack, *settingsHeader, *railPane;
@property(nonatomic, copy, nullable) NSArray<NSLayoutConstraint *> *pageConstraints;
@property(nonatomic, weak, nullable) UILabel *railHeading;
@property(nonatomic, strong, nullable) NSLayoutConstraint *columnHeadingHeight;
@property(nonatomic, strong) NSLayoutConstraint *chromeLeft, *chromeRight, *chromeTop, *chromeBottom;
@property(nonatomic, strong, nullable) NSLayoutConstraint *railExtent;
@property(nonatomic, strong, nullable) UIScrollView *settingsRail;
@property(nonatomic, weak, nullable) UIStackView *homeLayout;
@property(nonatomic, weak, nullable) UIView *homeCover;
@property(nonatomic, strong, nullable) NSLayoutConstraint *homeCoverHeight;
@property(nonatomic, weak, nullable) UIImageView *homeArt;
@property(nonatomic, weak, nullable) UIButton *selectedCategoryButton;
@property(nonatomic, readwrite, weak, nullable) UIButton *focusedButton;
@property(nonatomic, strong) NSMutableArray<UIButton *> *focusable;
@property(nonatomic, copy, nullable) NSString *settingsEntry;
@property(nonatomic) CGRect lastFoldPane;
@property(nonatomic) CGSize lastViewportSize;
@property(nonatomic, copy, nullable) UIContentSizeCategory laidOutContentSizeCategory;
@property(nonatomic, strong) NSMutableArray<CULauncherPage *> *pages;
@property(nonatomic, strong) NSMutableArray<UILabel *> *statusLabels;
@property(nonatomic, strong) CUMenuNavigation *navigation;
@property(nonatomic, strong, nullable) CADisplayLink *navigationLink;
@property(nonatomic, strong) CUMenuKeyboard *keyboard;
@property(nonatomic, strong) CULauncherBuilder *builder;
- (UIButton *)buttonTitled:(NSString *)title icon:(NSString *)icon primary:(BOOL)primary
                    action:(void (^)(CULauncher *, UIButton *))action;
- (void)showInputStatusOn:(UILabel *)label;
- (void)styleRow:(UIButton *)button selected:(BOOL)selected;
- (void)styleActionRow:(UIButton *)button;
- (void)beginSection:(NSString *)title;
- (void)navigationFrame;
- (void)menuEvent:(CUMenuEvent)event;
- (void)showSettingsAt:(nullable NSString *)focus;
@end

#pragma mark - Builder

@interface CULauncherBuilder ()
- (instancetype)initWithLauncher:(CULauncher *)launcher;
@property(nonatomic) BOOL placedEraseSavedGames;
@end

// The CloudSaves module (CUCloudSaves), found at run time so LaunchMenu links without it.
@protocol CULauncherSavesEraser <NSObject>
+ (nullable id)shared;
- (NSString *)eraseSavedGamesTitle;
- (void)eraseSavesFrom:(UIViewController *)presenter;
@end

static id<CULauncherSavesEraser> CULauncherSavesEraser(void) {
    Class saves = NSClassFromString(@"CUCloudSaves");
    if (![saves respondsToSelector:@selector(shared)]) return nil;
    id shared = [(id)saves shared];
    return [shared respondsToSelector:@selector(eraseSavesFrom:)] &&
        [shared respondsToSelector:@selector(eraseSavedGamesTitle)] ? shared : nil;
}

@implementation CULauncherBuilder
- (instancetype)initWithLauncher:(CULauncher *)launcher {
    if ((self = [super init])) _launcher = launcher;
    return self;
}
- (NSMutableDictionary<NSString *, id> *)draft { return self.launcher.draft ?: [NSMutableDictionary dictionary]; }
- (BOOL)pause { return self.launcher.fromPause; }
- (BOOL)console { return self.launcher.settingsConsole; }
- (UIStackView *)stack { return self.launcher.stack; }

- (void)section:(NSString *)title { [self.launcher beginSection:[self.launcher text:title]]; }

- (UIButton *)eraseSavedGames {
    id<CULauncherSavesEraser> saves = CULauncherSavesEraser();
    if (!saves || self.pause || self.placedEraseSavedGames) return nil;
    self.placedEraseSavedGames = YES;
    return [self button:saves.eraseSavedGamesTitle icon:@"trash" action:^(CULauncher *launcher, UIButton *__unused button) {
        [CULauncherSavesEraser() eraseSavesFrom:launcher];
    }];
}

- (UIButton *)choice:(NSString *)label key:(NSString *)key values:(NSArray *)values titles:(NSArray<NSString *> *)titles {
    CULauncher *launcher = self.launcher;
    label = [launcher text:label];
    NSMutableArray<NSString *> *shown = [NSMutableArray array];
    for (NSString *title in titles) [shown addObject:[launcher text:title]];
    NSUInteger index = [values indexOfObject:self.draft[key] ?: values.firstObject];
    if (index == NSNotFound) index = 0;
    UIButton *button = [launcher buttonTitled:[NSString stringWithFormat:@"%@  ·  %@", label, shown[index]]
        icon:nil primary:NO action:^(CULauncher *owner, UIButton *__unused sender) {
            NSUInteger next = (index + 1) % values.count;
            owner.draft[key] = values[next];
            [owner refreshAt:[NSString stringWithFormat:@"%@  ·  %@", label, shown[next]]];
        }];
    button.accessibilityLabel = label;
    button.accessibilityValue = shown[index];
    [self.stack addArrangedSubview:button];
    if (!launcher.draft) return button;
    [launcher styleActionRow:button];
    UIButtonConfiguration *config = button.configuration;
    if (launcher.settingsVisible && launcher.settingsConsole &&
        !UIContentSizeCategoryIsAccessibilityCategory(launcher.traitCollection.preferredContentSizeCategory)) {
        // Label and value on one line, the value right-aligned.
        config.title = nil;
        button.configuration = config;
        UILabel *name = [launcher label:label style:UIFontTextStyleBody];
        UILabel *value = [launcher label:shown[index] style:UIFontTextStyleSubheadline];
        value.textColor = launcher.palette.secondaryInk;
        value.textAlignment = button.effectiveUserInterfaceLayoutDirection == UIUserInterfaceLayoutDirectionRightToLeft ?
            NSTextAlignmentLeft : NSTextAlignmentRight;
        name.isAccessibilityElement = value.isAccessibilityElement = NO;
        [name setContentHuggingPriority:UILayoutPriorityDefaultLow - 1 forAxis:UILayoutConstraintAxisHorizontal];
        UIStackView *line = [[UIStackView alloc] initWithArrangedSubviews:@[name, value]];
        line.alignment = UIStackViewAlignmentCenter;
        line.spacing = 12;
        line.userInteractionEnabled = NO;
        line.translatesAutoresizingMaskIntoConstraints = NO;
        [button addSubview:line];
        [NSLayoutConstraint activateConstraints:@[
            [line.leadingAnchor constraintEqualToAnchor:button.leadingAnchor constant:12],
            [line.trailingAnchor constraintEqualToAnchor:button.trailingAnchor constant:-12],
            [line.topAnchor constraintEqualToAnchor:button.topAnchor constant:8],
            [line.bottomAnchor constraintEqualToAnchor:button.bottomAnchor constant:-8],
            [value.widthAnchor constraintLessThanOrEqualToAnchor:line.widthAnchor multiplier:.46]]];
        return button;
    }
    config.title = label;
    config.subtitle = shown[index];
    config.subtitleLineBreakMode = NSLineBreakByWordWrapping;
    UIColor *valueInk = launcher.palette.secondaryInk;
    config.subtitleTextAttributesTransformer = ^NSDictionary *(NSDictionary *incoming) {
        NSMutableDictionary *attributes = incoming.mutableCopy;
        attributes[NSForegroundColorAttributeName] = valueInk;
        return attributes;
    };
    button.configuration = config;
    return button;
}

- (UIButton *)toggle:(NSString *)label key:(NSString *)key {
    return [self choice:label key:key values:@[@NO, @YES] titles:@[@"Off", @"On"]];
}

- (void)stepper:(NSString *)label value:(double)value step:(double)amount minimum:(double)minimum
        maximum:(double)maximum suffix:(NSString *)suffix change:(void (^)(CULauncher *, double))change {
    CULauncher *launcher = self.launcher;
    label = [launcher text:label];
    UIStackView *row = [UIStackView new];
    row.spacing = 8;
    row.alignment = UIStackViewAlignmentCenter;
    UILabel *name = [launcher label:[NSString stringWithFormat:@"%@  ·  %.0f%@", label, value, suffix]
                              style:UIFontTextStyleBody];
    [name setContentCompressionResistancePriority:UILayoutPriorityDefaultLow forAxis:UILayoutConstraintAxisHorizontal];
    [row addArrangedSubview:name];
    for (NSNumber *direction in @[@(-1), @1]) {
        BOOL increase = direction.integerValue > 0;
        UIButton *button = [launcher buttonTitled:increase ? @"+" : @"−" icon:nil primary:NO
            action:^(CULauncher *owner, UIButton *__unused sender) {
                change(owner, MIN(maximum, MAX(minimum, value + amount * direction.doubleValue)));
            }];
        button.accessibilityLabel = [NSString stringWithFormat:@"%@ %@",
            increase ? [launcher text:@"Increase"] : [launcher text:@"Decrease"], label];
        button.accessibilityIdentifier = button.accessibilityLabel;
        button.enabled = increase ? value < maximum : value > minimum;
        [button.widthAnchor constraintEqualToConstant:48].active = YES;
        button.contentHorizontalAlignment = UIControlContentHorizontalAlignmentCenter;
        [row addArrangedSubview:button];
    }
    [self.stack addArrangedSubview:row];
}

- (void)sensitivity:(NSString *)label key:(NSString *)key {
    [self sensitivity:label key:key minimum:25 maximum:250 step:10];
}

- (void)sensitivity:(NSString *)label key:(NSString *)key minimum:(double)minimum maximum:(double)maximum
               step:(double)step {
    NSString *shown = [self.launcher text:label];
    [self stepper:label value:[self.draft[key] doubleValue] * 100 step:step minimum:minimum maximum:maximum suffix:@"%"
           change:^(CULauncher *launcher, double value) {
        double previous = [launcher.draft[key] doubleValue] * 100;
        launcher.draft[key] = @(value / 100);
        [launcher refreshAt:[NSString stringWithFormat:@"%@ %@",
            value > previous ? [launcher text:@"Increase"] : [launcher text:@"Decrease"], shown]];
    }];
}

- (UIButton *)button:(NSString *)title icon:(NSString *)icon action:(void (^)(CULauncher *, UIButton *))action {
    UIButton *button = [self.launcher buttonTitled:[self.launcher text:title] icon:icon primary:NO action:action];
    [self.launcher styleActionRow:button];
    [self.stack addArrangedSubview:button];
    return button;
}

- (UIButton *)capsule:(NSString *)title icon:(NSString *)icon primary:(BOOL)primary
               action:(void (^)(CULauncher *, UIButton *))action {
    return [self.launcher buttonTitled:[self.launcher text:title] icon:icon primary:primary action:action];
}

- (void)addFocusable:(UIButton *)button {
    [self.launcher.focusable addObject:button];
}

- (UIButton *)page:(NSString *)title icon:(NSString *)icon build:(void (^)(CULauncherBuilder *))build {
    NSString *shown = [self.launcher text:title];
    return [self button:title icon:icon action:^(CULauncher *launcher, UIButton *__unused sender) {
        [launcher pushPage:shown returnFocus:shown build:build];
    }];
}

- (UILabel *)note:(NSString *)text { return [self text:text style:UIFontTextStyleFootnote]; }

- (UILabel *)text:(NSString *)text style:(UIFontTextStyle)style {
    UILabel *label = [self.launcher label:[self.launcher text:text] style:style];
    [self.stack addArrangedSubview:label];
    return label;
}

- (UILabel *)heading:(NSString *)text {
    UILabel *label = [self text:text style:UIFontTextStyleLargeTitle];
    label.accessibilityTraits |= UIAccessibilityTraitHeader;
    return label;
}

- (void)addView:(UIView *)view { [self.stack addArrangedSubview:view]; }

- (UILabel *)inputStatus {
    UILabel *label = [self.launcher label:@"" style:UIFontTextStyleFootnote];
    [self.launcher showInputStatusOn:label];
    [self.launcher.statusLabels addObject:label];
    [self.stack addArrangedSubview:label];
    return label;
}
@end

#pragma mark - Launcher

@implementation CULauncher {
    CUSettingsStore *_store;
    CULauncherStyle *_style;
}

- (instancetype)initWithStore:(CUSettingsStore *)store style:(CULauncherStyle *)style {
    if ((self = [super initWithNibName:nil bundle:nil])) {
        _store = store;
        _style = style;
        _consoleRule = CULauncherConsoleRuleDefault();
        _gameTitle = NSBundle.mainBundle.infoDictionary[@"CFBundleName"] ?: @"";
        _playReady = YES;
        _backgroundImage = [NSBundle.mainBundle URLForResource:@"LauncherBackground" withExtension:@"webp"];
        _portraitBackgroundImage = [NSBundle.mainBundle URLForResource:@"LauncherBackgroundPortrait" withExtension:@"webp"];
        _homeNotices = @[];
        _homeShortcuts = @[@(CUSettingsCategoryProgression)];
        _offersEraseSavedGames = YES;
        _shortcutIcons = @{@(CUSettingsCategoryProgression):@"icloud"};
        _launchOnlyKeys = [NSSet set];
        _pages = [NSMutableArray array];
        _focusable = [NSMutableArray array];
        _statusLabels = [NSMutableArray array];
        _navigation = [CUMenuNavigation new];
        _keyboard = [CUMenuKeyboard new];
        _builder = [[CULauncherBuilder alloc] initWithLauncher:self];
        __weak CULauncher *owner = self;
        _navigation.shouldDispatch = ^BOOL { return !owner.presentedViewController; };
        _navigation.deviceChanged = ^(GCExtendedGamepad *gamepad) {
            CULauncher *launcher = owner;
            if ([launcher.delegate respondsToSelector:@selector(launcher:gamepadChanged:)])
                [launcher.delegate launcher:launcher gamepadChanged:gamepad];
        };
        _navigation.handler = ^(CUMenuEvent event) { [owner menuEvent:event]; };
    }
    return self;
}

- (CUSettingsStore *)store { return _store; }
- (CULauncherStyle *)style { return _style; }
- (UIScrollView *)scrollView { return self.scroll; }
- (GCExtendedGamepad *)navigationGamepad { return self.navigation.gamepad; }
- (NSUInteger)pageDepth { return self.pages.count; }
- (CULauncherPalette *)palette { return self.fromPause ? self.style.pause : self.style.home; }

- (NSString *)text:(NSString *)english {
    return [self.stringsBundle ?: NSBundle.mainBundle localizedStringForKey:english value:english table:self.stringsTable];
}

- (void)loadView {
    self.view = [CULauncherInputView new];
    self.view.accessibilityViewIsModal = YES;
    self.scroll = [CULauncherScrollView new];
    self.scroll.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
    [self.scroll.contentLayoutGuide.widthAnchor constraintEqualToAnchor:self.scroll.frameLayoutGuide.widthAnchor].active = YES;
    self.columns = [[UIStackView alloc] initWithArrangedSubviews:@[self.scroll]];
    self.chrome = [[UIStackView alloc] initWithArrangedSubviews:@[self.columns]];
    self.chrome.axis = UILayoutConstraintAxisVertical;
    self.chrome.translatesAutoresizingMaskIntoConstraints = NO;
    self.backdrop = [UIImageView new];
    self.backdrop.contentMode = UIViewContentModeScaleAspectFill;
    self.backdrop.clipsToBounds = YES;
    [self.view addSubview:self.backdrop];
    [self.view addSubview:self.chrome];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(updateBackdrop)
        name:UIAccessibilityReduceTransparencyStatusDidChangeNotification object:nil];
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    self.chromeLeft = [self.chrome.leftAnchor constraintEqualToAnchor:safe.leftAnchor];
    self.chromeRight = [self.chrome.rightAnchor constraintEqualToAnchor:safe.rightAnchor];
    self.chromeTop = [self.chrome.topAnchor constraintEqualToAnchor:safe.topAnchor];
    self.chromeBottom = [self.chrome.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor];
    [NSLayoutConstraint activateConstraints:@[self.chromeLeft, self.chromeRight, self.chromeTop, self.chromeBottom]];
#if CU_HAS_IOS27_1_SDK && __has_include(<UIKit/UIHingeInteraction.h>)
    if (@available(iOS 27.1, *)) {
        __weak CULauncher *owner = self;
        [self.view addInteraction:[[UIHingeInteraction alloc] initWithUpdateHandler:^(
            UIHingeInteraction *__unused interaction, UIHingeInteractionUpdate *__unused update) {
            CULauncher *launcher = owner;
            if (!launcher || launcher.hingeRefreshPending) return;
            launcher.hingeRefreshPending = YES;
            // A posture change can move a reserved region without resizing the window.
            dispatch_async(dispatch_get_main_queue(), ^{
                CULauncher *current = owner;
                current.hingeRefreshPending = NO;
                [current.viewIfLoaded setNeedsLayout];
            });
        }]];
    }
#endif
}

- (void)didMoveToParentViewController:(UIViewController *)parent {
    [super didMoveToParentViewController:parent];
    [self setNavigationActive:parent && self.view.window.windowScene.activationState == UISceneActivationStateForegroundActive];
}

- (void)setNavigationActive:(BOOL)active {
    if ([self.delegate respondsToSelector:@selector(launcher:navigationActive:)])
        [self.delegate launcher:self navigationActive:active];
    if (!active) {
        [self.navigationLink invalidate];
        self.navigationLink = nil;
        [self.navigation reset];
        [self.keyboard pressesCancelled];
        return;
    }
    [self.view becomeFirstResponder];
    if (!self.navigationLink) {
        CULauncherFrameTarget *target = [CULauncherFrameTarget new];
        target.launcher = self;
        self.navigationLink = [CADisplayLink displayLinkWithTarget:target selector:@selector(frame:)];
        self.navigationLink.preferredFramesPerSecond = 30;
        [self.navigationLink addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
    }
}

- (void)dealloc {
    [_navigationLink invalidate];
}

#pragma mark Building blocks

- (UILabel *)label:(NSString *)text style:(UIFontTextStyle)style {
    UILabel *label = [UILabel new];
    label.text = text;
    label.textColor = self.palette.ink;
    label.font = [UIFont preferredFontForTextStyle:style];
    label.adjustsFontForContentSizeCategory = YES;
    label.numberOfLines = 0;
    return label;
}

// The art for the window's shape, as strong as the page leaves it room: the home page's text stands on
// panels, the other pages' headings stand on the art.
- (void)updateBackdrop {
    CGRect bounds = self.view.bounds;
    self.backdrop.frame = bounds;
    NSURL *wide = self.backgroundImage, *tall = self.portraitBackgroundImage;
    NSURL *art = CGRectGetHeight(bounds) > CGRectGetWidth(bounds) ? tall ?: wide : wide ?: tall;
    self.backdrop.hidden = !art || self.fromPause || UIAccessibilityIsReduceTransparencyEnabled();
    self.backdrop.alpha = self.homeLayout ? .7 : .2;
    // Decoded only while it shows, one shape at a time.
    if (self.backdrop.hidden) art = nil;
    if (CGRectIsEmpty(bounds) || art == self.backdropURL || [art isEqual:self.backdropURL]) return;
    self.backdropURL = art;
    self.backdrop.image = art ? [UIImage imageWithContentsOfFile:art.path] : nil;
}

// Text of the home page outside its cards: a glow in the background's color keeps it apart from the art.
- (void)liftHomeText:(UIStackView *)actions {
    for (UIView *view in actions.arrangedSubviews) {
        if (![view isKindOfClass:UILabel.class]) continue;
        view.layer.shadowColor = self.palette.background.CGColor;
        view.layer.shadowOffset = CGSizeZero;
        view.layer.shadowRadius = 4;
        view.layer.shadowOpacity = 1;
    }
}

- (void)setBackgroundImage:(NSURL *)image {
    _backgroundImage = [image copy];
    if (self.viewIfLoaded) [self updateBackdrop];
}

- (void)setPortraitBackgroundImage:(NSURL *)image {
    _portraitBackgroundImage = [image copy];
    if (self.viewIfLoaded) [self updateBackdrop];
}

- (void)beginPageCentered:(BOOL)centered {
    [self loadViewIfNeeded];
    if ([self.delegate respondsToSelector:@selector(launcherWillRebuild:)]) [self.delegate launcherWillRebuild:self];
    CULauncherPalette *palette = self.palette;
    self.view.backgroundColor = palette.background;
    self.view.overrideUserInterfaceStyle = palette.interfaceStyle;
    if (self.pageConstraints) [NSLayoutConstraint deactivateConstraints:self.pageConstraints];
    [self.pageStack removeFromSuperview];
    [self.settingsHeader removeFromSuperview];
    self.settingsHeader = nil;
    self.columnHeadingHeight.active = NO;
    self.columnHeadingHeight = nil;
    self.railHeading = nil;
    self.railExtent.active = NO;
    self.railExtent = nil;
    [self.railPane removeFromSuperview];
    self.railPane = nil;
    self.settingsRail = nil;
    self.selectedCategoryButton = nil;
    self.homeLayout = nil;
    self.scroll.clipsToBounds = YES;
    self.homeCover = nil;
    self.homeCoverHeight = nil;
    self.homeArt = nil;
    self.importLabel = nil;
    self.settingsVisible = NO;
    self.focusedButton = nil;
    self.focusable = [NSMutableArray array];
    [self.statusLabels removeAllObjects];
    self.pageStack = [UIStackView new];
    self.stack = self.pageStack;
    self.stack.axis = UILayoutConstraintAxisVertical;
    self.stack.spacing = 12;
    self.stack.translatesAutoresizingMaskIntoConstraints = NO;
    [self.scroll addSubview:self.stack];
    UILayoutGuide *content = self.scroll.contentLayoutGuide;
    UILayoutGuide *frame = self.scroll.frameLayoutGuide;
    NSLayoutConstraint *width = [self.stack.widthAnchor constraintEqualToAnchor:frame.widthAnchor constant:-32];
    // The viewport sets the column width; button compression priorities must
    // not collapse it when a focused page is rebuilt.
    width.priority = UILayoutPriorityRequired - 1;
    NSMutableArray<NSLayoutConstraint *> *constraints = [NSMutableArray arrayWithArray:@[
        [self.stack.centerXAnchor constraintEqualToAnchor:frame.centerXAnchor],
        [self.stack.widthAnchor constraintLessThanOrEqualToAnchor:frame.widthAnchor constant:-32],
        [self.stack.widthAnchor constraintLessThanOrEqualToConstant:self.style.maximumContentWidth], width]];
    if (centered) {
        // Fill the viewport when the content fits. A taller stack sets the
        // scroll height instead, with equal padding at the start and end.
        NSLayoutConstraint *fit = [content.heightAnchor constraintEqualToAnchor:frame.heightAnchor];
        fit.priority = UILayoutPriorityFittingSizeLevel;
        [constraints addObjectsFromArray:@[
            [content.heightAnchor constraintGreaterThanOrEqualToAnchor:frame.heightAnchor], fit,
            [self.stack.centerYAnchor constraintEqualToAnchor:content.centerYAnchor],
            [self.stack.topAnchor constraintGreaterThanOrEqualToAnchor:content.topAnchor constant:20]]];
    } else {
        [constraints addObjectsFromArray:@[
            [self.stack.topAnchor constraintEqualToAnchor:content.topAnchor constant:20],
            [self.stack.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-24]]];
    }
    self.pageConstraints = constraints;
    [NSLayoutConstraint activateConstraints:self.pageConstraints];
    [self.scroll setContentOffset:CGPointZero];
    [self.view setNeedsLayout];   // the backdrop follows the page
}

- (UIButton *)buttonTitled:(NSString *)title icon:(NSString *)icon primary:(BOOL)primary
                    action:(void (^)(CULauncher *, UIButton *))action {
    __weak CULauncher *owner = self;
    CULauncherPalette *palette = self.palette;
    UIButton *button = [UIButton buttonWithType:UIButtonTypeSystem];
    [button addAction:[UIAction actionWithHandler:^(__kindof UIAction *event) {
        CULauncher *launcher = owner;
        UIButton *sender = (UIButton *)event.sender;
        [launcher focusButton:sender scroll:NO];
        if (launcher) action(launcher, sender);
    }] forControlEvents:UIControlEventPrimaryActionTriggered];
    UIButtonConfiguration *config = UIButtonConfiguration.filledButtonConfiguration;
    config.title = title;
    config.titleLineBreakMode = NSLineBreakByWordWrapping;
    config.image = icon ? [UIImage systemImageNamed:icon] : nil;
    config.imagePadding = 10;
    config.baseBackgroundColor = primary ? palette.primaryFill : palette.surface;
    config.baseForegroundColor = primary ? palette.primaryInk : palette.ink;
    config.contentInsets = NSDirectionalEdgeInsetsMake(12, 16, 12, 16);
    config.cornerStyle = UIButtonConfigurationCornerStyleCapsule;
    button.configuration = config;
    button.pointerInteractionEnabled = YES;
    button.contentHorizontalAlignment = UIControlContentHorizontalAlignmentLeading;
    button.accessibilityIdentifier = title;
    [button.heightAnchor constraintGreaterThanOrEqualToConstant:48].active = YES;
    button.configurationUpdateHandler = ^(UIButton *current) {
        UIButtonConfiguration *updated = current.configuration;
        UIFont *font = [[UIFontMetrics metricsForTextStyle:UIFontTextStyleBody]
            scaledFontForFont:[UIFont systemFontOfSize:17 weight:primary ? UIFontWeightBold : UIFontWeightSemibold]
            compatibleWithTraitCollection:current.traitCollection];
        updated.titleTextAttributesTransformer = ^NSDictionary *(NSDictionary *incoming) {
            NSMutableDictionary *result = [incoming mutableCopy];
            result[NSFontAttributeName] = font;
            return result;
        };
        updated.preferredSymbolConfigurationForImage = [UIImageSymbolConfiguration
            configurationWithPointSize:MIN(24, font.pointSize) weight:UIImageSymbolWeightRegular];
        BOOL focused = current == owner.focusedButton || current.focused;
        BOOL selected = (current.accessibilityTraits & UIAccessibilityTraitSelected) != 0;
        BOOL lightFill = primary ? palette.primaryFillIsLight : (palette.surfaceIsLight && !selected);
        updated.background.strokeColor = focused ? (lightFill ? palette.focusOnLight : palette.focusOnDark) :
            [palette.outline colorWithAlphaComponent:.46];
        updated.background.strokeWidth = focused ? 3 : 0;
        current.configuration = updated;
    };
    [self.focusable addObject:button];
    return button;
}

- (UIButton *)addButton:(NSString *)title icon:(NSString *)icon primary:(BOOL)primary
                 action:(void (^)(CULauncher *, UIButton *))action {
    UIButton *button = [self buttonTitled:title icon:icon primary:primary action:action];
    [self.stack addArrangedSubview:button];
    return button;
}

- (void)styleRow:(UIButton *)button selected:(BOOL)selected {
    CULauncherPalette *palette = self.palette;
    UIButtonConfiguration *config = button.configuration;
    config.cornerStyle = UIButtonConfigurationCornerStyleMedium;
    config.titleAlignment = UIButtonConfigurationTitleAlignmentLeading;
    config.baseBackgroundColor = selected ? palette.selectedFill : UIColor.clearColor;
    config.baseForegroundColor = selected ? palette.selectedInk : palette.ink;
    config.contentInsets = NSDirectionalEdgeInsetsMake(8, 12, 8, 12);
    button.configuration = config;
    if (selected) button.accessibilityTraits |= UIAccessibilityTraitSelected;
}

- (void)styleActionRow:(UIButton *)button {
    [self styleRow:button selected:NO];
    if (self.stack != self.pageStack && !self.homeLayout) return;
    UIButtonConfiguration *config = button.configuration;
    config.baseBackgroundColor = self.palette.surface;
    button.configuration = config;
}

- (void)beginSection:(NSString *)title {
    UIStackView *section = [UIStackView new];
    section.axis = UILayoutConstraintAxisVertical;
    section.spacing = 4;
    section.layoutMarginsRelativeArrangement = YES;
    section.directionalLayoutMargins = NSDirectionalEdgeInsetsMake(14, 12, 10, 12);
    section.backgroundColor = self.palette.surface;
    section.layer.cornerRadius = 16;
    section.layer.cornerCurve = kCACornerCurveContinuous;
    UILabel *heading = [self label:title style:UIFontTextStyleHeadline];
    heading.textColor = self.palette.sectionHeading;
    heading.accessibilityTraits |= UIAccessibilityTraitHeader;
    [section addArrangedSubview:heading];
    [section setCustomSpacing:8 afterView:heading];
    [self.pageStack addArrangedSubview:section];
    self.stack = section;
}

#pragma mark Layout

- (CULauncherPanes)panesInSafeArea:(CGRect)safe {
#if CU_HAS_IOS27_1_SDK
    if (@available(iOS 27.1, *)) {
        CGRect bounds = self.view.bounds;
        for (UIViewReservedRegion *region in [self.view reservedRegionsOfKind:UIViewReservedRegionKind.occlusionRegionKind]) {
            if (!region.active) continue;
            CGRect available = CULauncherAvoidOcclusion(bounds, safe, region.frame);
            if (!CGRectIsEmpty(available)) safe = available;
        }
        for (UIViewReservedRegion *region in [self.view reservedRegionsOfKind:UIViewReservedRegionKind.divisionRegionKind]) {
            if (!region.active) continue;
            CULauncherPanes split = CULauncherFoldPanes(bounds, safe, region.frame);
            if (!CGRectIsEmpty(split.second)) return split;
        }
    }
#endif
    return (CULauncherPanes){safe, CGRectZero, false};
}

- (BOOL)usesConsoleForPanes:(CULauncherPanes)panes {
    CGRect bounds = self.view.bounds;
    UIScreen *screen = self.view.window.windowScene.screen;
    BOOL openDuoLandscape = CUDeviceIsDuo() && screen && !CUDuoCoverDisplay(screen.nativeBounds.size) &&
        CGRectGetWidth(bounds) > CGRectGetHeight(bounds);
    return CULauncherUsesConsole(self.consoleRule, panes, CGRectGetWidth(self.parentViewController.view.bounds),
        UIContentSizeCategoryIsAccessibilityCategory(self.traitCollection.preferredContentSizeCategory), openDuoLandscape);
}

- (BOOL)usesConsole {
    CGRect safe = UIEdgeInsetsInsetRect(self.view.bounds, self.view.safeAreaInsets);
    return [self usesConsoleForPanes:[self panesInSafeArea:safe]];
}

- (void)layoutChromeInSafeArea:(CGRect)safe panes:(CULauncherPanes)panes {
    const BOOL folded = !CGRectIsEmpty(panes.second);
    const BOOL split = folded && self.railPane && [self usesConsoleForPanes:panes];
    CGRect area = panes.first;
    if (split) area = CGRectUnion(panes.first, panes.second);
    else if (folded && (panes.sideBySide ? CGRectGetWidth(panes.second) >= CGRectGetWidth(panes.first) :
                                           CGRectGetHeight(panes.second) >= 128)) area = panes.second;
    if (!split) {
        BOOL accessibilityText = UIContentSizeCategoryIsAccessibilityCategory(self.traitCollection.preferredContentSizeCategory);
        BOOL wideHome = self.homeLayout && !accessibilityText && (CGRectGetWidth(area) >= 620 ||
            (CGRectGetWidth(area) >= 540 && CGRectGetHeight(area) < 440));
        if (self.homeLayout) {
            self.homeLayout.axis = wideHome ? UILayoutConstraintAxisHorizontal : UILayoutConstraintAxisVertical;
            self.homeLayout.distribution = wideHome ? UIStackViewDistributionFillEqually : UIStackViewDistributionFill;
            self.homeLayout.alignment = wideHome ? UIStackViewAlignmentCenter : UIStackViewAlignmentFill;
            self.homeCoverHeight.constant = wideHome ? 232 : 104;
            self.homeCover.directionalLayoutMargins = wideHome ? NSDirectionalEdgeInsetsMake(26, 26, 26, 26) :
                NSDirectionalEdgeInsetsMake(16, 20, 16, 20);
            self.homeArt.hidden = accessibilityText;
        }
        CGFloat contentLimit = self.style.maximumContentWidth;
        if (self.railPane) contentLimit += 208;
        else if (!wideHome) contentLimit = MIN(contentLimit, accessibilityText ? 660 : 520);
        CGFloat excess = MAX(0, CGRectGetWidth(area) - contentLimit - 32);
        area = CGRectInset(area, excess / 2, 0);
    }
    self.chromeLeft.constant = CGRectGetMinX(area) - CGRectGetMinX(safe);
    self.chromeRight.constant = CGRectGetMaxX(area) - CGRectGetMaxX(safe);
    self.chromeTop.constant = CGRectGetMinY(area) - CGRectGetMinY(safe);
    self.chromeBottom.constant = CGRectGetMaxY(area) - CGRectGetMaxY(safe);

    const BOOL stacked = split && !panes.sideBySide;
    UILayoutConstraintAxis axis = stacked ? UILayoutConstraintAxisVertical : UILayoutConstraintAxisHorizontal;
    if (axis != self.columns.axis) {
        self.railExtent.active = NO;
        self.railExtent = nil;
        self.columns.axis = axis;
    }
    self.columns.spacing = !split ? 0 : stacked ? CGRectGetMinY(panes.second) - CGRectGetMaxY(panes.first) :
        CGRectGetMinX(panes.second) - CGRectGetMaxX(panes.first);
    self.columns.semanticContentAttribute = split && !stacked ? UISemanticContentAttributeForceLeftToRight :
        UISemanticContentAttributeUnspecified;
    if (self.railPane) {
        const CGFloat extent = stacked ? CGRectGetHeight(panes.first) : split ? CGRectGetWidth(panes.first) : 208;
        if (!self.railExtent) {
            NSLayoutDimension *dimension = stacked ? self.railPane.heightAnchor : self.railPane.widthAnchor;
            self.railExtent = [dimension constraintEqualToConstant:extent];
            self.railExtent.active = YES;
        } else self.railExtent.constant = extent;
    }
    UIStackView *headerHost = split ? self.railPane : self.chrome;
    if (self.settingsHeader && self.settingsHeader.superview != headerHost) {
        [self.settingsHeader removeFromSuperview];
        [headerHost insertArrangedSubview:self.settingsHeader atIndex:0];
    }
    self.columnHeadingHeight.active = !split;
}

- (void)viewWillLayoutSubviews {
    [super viewWillLayoutSubviews];
    [self updateBackdrop];
    CGRect safe = UIEdgeInsetsInsetRect(self.view.bounds, self.view.safeAreaInsets);
    [self layoutChromeInSafeArea:safe panes:[self panesInSafeArea:safe]];
}

- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    CGRect safe = UIEdgeInsetsInsetRect(self.view.bounds, self.view.safeAreaInsets);
    CULauncherPanes panes = [self panesInSafeArea:safe];
    BOOL console = [self usesConsoleForPanes:panes];
    if ([self.delegate respondsToSelector:@selector(launcherDidLayoutSubviews:)]) [self.delegate launcherDidLayoutSubviews:self];
    UIContentSizeCategory category = self.traitCollection.preferredContentSizeCategory;
    BOOL resizedText = self.laidOutContentSizeCategory && ![self.laidOutContentSizeCategory isEqual:category];
    self.laidOutContentSizeCategory = category;
    BOOL foldChanged = !CGRectEqualToRect(self.lastFoldPane, panes.second);
    self.lastFoldPane = panes.second;
    CGSize viewport = self.scroll.bounds.size;
    BOOL viewportChanged = !CGSizeEqualToSize(self.lastViewportSize, viewport);
    self.lastViewportSize = viewport;
    if (resizedText || foldChanged || viewportChanged || (self.settingsVisible && console != self.settingsConsole)) {
        // Reflow can put the focused row below the viewport. Wait until the
        // stack and its buttons have adopted their new intrinsic sizes.
        __weak CULauncher *owner = self;
        dispatch_async(dispatch_get_main_queue(), ^{
            CULauncher *launcher = owner;
            UIButton *button = launcher.focusedButton;
            if (!launcher.viewIfLoaded.window) return;
            if (launcher.settingsVisible && [launcher usesConsole] != launcher.settingsConsole) {
                NSString *focus = button.accessibilityIdentifier;
                for (NSNumber *category in [launcher visibleCategories])
                    if (launcher.showingCategoryIndex && [focus isEqual:[launcher text:CUSettingsCategoryTitle(category.integerValue)]]) {
                        launcher.category = category.integerValue;
                        launcher.showingCategoryIndex = NO;
                    }
                [launcher showSettingsAt:focus];
            } else if (button.window) [launcher focusButton:button scroll:YES];
        });
    }
}

#pragma mark Focus

- (void)focusButton:(UIButton *)button scroll:(BOOL)scroll {
    UIButton *previous = self.focusedButton;
    self.focusedButton = button;
    [previous setNeedsUpdateConfiguration];
    [button setNeedsUpdateConfiguration];
    if ([self.delegate respondsToSelector:@selector(launcher:didFocus:)]) [self.delegate launcher:self didFocus:button];
    if (!button || !scroll) return;
    [self.view layoutIfNeeded];
    UIScrollView *viewport = [button isDescendantOfView:self.scroll] ? self.scroll : self.settingsRail;
    if (!viewport || ![button isDescendantOfView:viewport]) return;
    CGRect visible = [viewport convertRect:button.bounds fromView:button];
    UILabel *status = self.importLabel;
    if (status && status.superview == button.superview) {
        CGRect both = CGRectUnion(visible, [viewport convertRect:status.bounds fromView:status]);
        CGRect viewportBounds = UIEdgeInsetsInsetRect(viewport.bounds, viewport.adjustedContentInset);
        if (CGRectGetHeight(both) + 12 <= CGRectGetHeight(viewportBounds)) visible = both;
    }
    [viewport scrollRectToVisible:CGRectInset(visible, 0, -6) animated:NO];
}

- (void)stepFocus:(NSInteger)direction {
    NSArray<UIButton *> *available = [self.focusable filteredArrayUsingPredicate:
        [NSPredicate predicateWithBlock:^BOOL(UIButton *button, NSDictionary *__unused bindings) {
            return button.enabled && !button.hidden && button.window != nil;
        }]];
    if (!available.count) return;
    NSUInteger current = [available indexOfObjectIdenticalTo:self.focusedButton];
    NSInteger next = current == NSNotFound ? 0 : (NSInteger)current + direction;
    [self focusButton:available[MAX(0, MIN((NSInteger)available.count - 1, next))] scroll:YES];
}

- (void)stepHorizontal:(NSInteger)direction {
    if (self.settingsRail && direction < 0 && [self.focusedButton isDescendantOfView:self.scroll]) {
        [self focusButton:self.selectedCategoryButton scroll:YES];
        return;
    }
    if (self.settingsRail && direction > 0 && [self.focusedButton isDescendantOfView:self.settingsRail]) {
        for (UIButton *button in self.focusable) {
            if (button.enabled && [button isDescendantOfView:self.scroll]) {
                [self focusButton:button scroll:YES];
                return;
            }
        }
    }
    [self stepFocus:direction];
}

- (void)activateFocused {
    if (self.focusedButton.enabled) [self.focusedButton sendActionsForControlEvents:UIControlEventPrimaryActionTriggered];
}

- (void)menuEvent:(CUMenuEvent)event {
    if (event & CU_MENU_BACK) [self goBack];
    else if (event & CU_MENU_ACTIVATE) [self activateFocused];
    else if (event & CU_MENU_UP) [self stepFocus:-1];
    else if (event & CU_MENU_DOWN) [self stepFocus:1];
    else if (event & CU_MENU_LEFT) [self stepHorizontal:-1];
    else if (event & CU_MENU_RIGHT) [self stepHorizontal:1];
}

// One frame: status lines, the delegate's previews, then controller input
// from the same gamepad. Nothing is sampled while the scene is not active.
- (void)navigationFrame {
    if (self.view.window.windowScene.activationState != UISceneActivationStateForegroundActive) return;
    NSProgress *progress = self.importProgress;
    UILabel *statusLabel = self.importLabel;
    if (progress && statusLabel) {
        NSString *text = progress.cancelled ? [self text:@"Cancelling import…"] : [NSString stringWithFormat:@"%@ · %.0f%%",
            progress.localizedAdditionalDescription ?: @"", 100 * progress.fractionCompleted];
        if (![statusLabel.text isEqual:text]) {
            statusLabel.text = text;
            statusLabel.accessibilityValue = text;
        }
    }
    if (self.statusLabels.count) {
        for (UILabel *label in self.statusLabels) [self showInputStatusOn:label];
    }
    GCExtendedGamepad *gamepad = [CUMenuNavigation currentGamepad];
    if ([self.delegate respondsToSelector:@selector(launcher:navigationTick:)])
        [self.delegate launcher:self navigationTick:gamepad];
    [self.navigation sampleGamepad:gamepad];
}

// Icons on screen, words for VoiceOver. Drawn again when a device comes or goes, or the text size changes.
- (void)showInputStatusOn:(UILabel *)label {
    const BOOL found[] = {GCKeyboard.coalescedKeyboard != nil, GCMouse.current || GCMouse.mice.count, [CUMenuNavigation currentGamepad] != nil};
    const CGFloat height = round([[UIFontMetrics metricsForTextStyle:UIFontTextStyleFootnote] scaledValueForValue:22]);
    NSString *words = [CUInputDevices statusStringWithStrings:[CUInputStatusStrings stringsFromTable:self.stringsTable bundle:self.stringsBundle]];
    if (![label.accessibilityLabel isEqual:words]) label.accessibilityLabel = words;
    const NSInteger state = found[0] | found[1] << 1 | found[2] << 2 | (NSInteger)height << 3;
    if (label.tag == state) return;
    label.tag = state;
    NSMutableAttributedString *line = [NSMutableAttributedString new];
    for (int device = 0; device < 3; device++) {
        UIColor *color = found[device] ? self.palette.ink : [self.palette.secondaryInk colorWithAlphaComponent:.65];
        NSTextAttachment *icon = [NSTextAttachment new];
        icon.image = CUInputIcon(device, found[device], height, color);
        if (device) [line appendAttributedString:[[NSAttributedString alloc] initWithString:@"   "]];
        [line appendAttributedString:[NSAttributedString attributedStringWithAttachment:icon]];
    }
    label.attributedText = line;
}

- (void)focusNamed:(NSString *)identifier {
    // Settle the replacement stack before querying scroll coordinates.
    [self.view setNeedsLayout];
    [self.scroll setNeedsLayout];
    [self.view layoutIfNeeded];
    [self.scroll layoutIfNeeded];
    [self.stack layoutIfNeeded];
    UIButton *target = self.focusable.firstObject;
    BOOL scroll = NO;
    for (UIButton *button in self.focusable) {
        if (![button.accessibilityIdentifier isEqualToString:identifier]) continue;
        if (button.enabled) target = button;
        else {
            // At a stepper limit keep keyboard and VoiceOver focus on this row.
            for (UIView *peer in button.superview.subviews)
                if ([peer isKindOfClass:UIButton.class] && ((UIButton *)peer).enabled) {
                    target = (UIButton *)peer;
                    break;
                }
        }
        scroll = YES;
        break;
    }
    [self focusButton:target scroll:scroll];
    if (UIAccessibilityIsVoiceOverRunning()) {
        __weak UIButton *element = target;
        dispatch_async(dispatch_get_main_queue(), ^{
            if (element.window) UIAccessibilityPostNotification(UIAccessibilityScreenChangedNotification, element);
        });
    }
}

#pragma mark Header

- (void)styleNavigationIcon:(UIButton *)button {
    UIButtonConfiguration *config = button.configuration;
    config.contentInsets = NSDirectionalEdgeInsetsMake(0, 0, 0, 0);
    button.configuration = config;
    button.contentHorizontalAlignment = UIControlContentHorizontalAlignmentCenter;
    [NSLayoutConstraint activateConstraints:@[[button.widthAnchor constraintEqualToConstant:48],
        [button.heightAnchor constraintEqualToConstant:48]]];
}

- (void)addHeaderWithBack:(NSString *)back textBack:(BOOL)textBack about:(BOOL)about {
    UIStackView *bar = [UIStackView new];
    bar.alignment = UIStackViewAlignmentCenter;
    bar.spacing = 8;
    bar.layoutMarginsRelativeArrangement = YES;
    bar.directionalLayoutMargins = NSDirectionalEdgeInsetsMake(4, 16, 4, 16);
    // The scroll view has no intrinsic height. Give the bar its compact
    // height before allocating the remaining space to the page or rail.
    NSLayoutConstraint *height = [bar.heightAnchor constraintEqualToConstant:56];
    height.priority = UILayoutPriorityDefaultLow;
    height.active = YES;
    if (back) {
        UIButton *button = [self buttonTitled:textBack ? back : @"" icon:textBack ? nil : @"chevron.backward" primary:NO
            action:^(CULauncher *launcher, UIButton *__unused sender) { [launcher goBack]; }];
        button.accessibilityLabel = back;
        button.accessibilityIdentifier = @"Back";
        if (!textBack) [self styleNavigationIcon:button];
        [bar addArrangedSubview:button];
    }
    [bar addArrangedSubview:[UIView new]];
    if (self.fromPause) {
        UIButton *resume = [self buttonTitled:[self text:@"Resume game"] icon:nil primary:NO
            action:^(CULauncher *launcher, UIButton *__unused sender) {
                if (launcher.dismissSettings) launcher.dismissSettings(YES);
            }];
        [self styleRow:resume selected:NO];
        [bar addArrangedSubview:resume];
    }
    if (about) {
        UIButton *info = [self buttonTitled:@"" icon:@"info.circle" primary:NO
            action:^(CULauncher *launcher, UIButton *__unused sender) { [launcher showDiagnostics]; }];
        info.accessibilityLabel = [self text:@"About & Diagnostics"];
        info.accessibilityIdentifier = info.accessibilityLabel;
        [self styleNavigationIcon:info];
        [bar addArrangedSubview:info];
    }
    self.settingsHeader = bar;
    [self.chrome insertArrangedSubview:bar atIndex:0];
}

#pragma mark Home

- (void)showHome {
    [self.pages removeAllObjects];
    self.draft = nil;
    self.savedOptions = nil;
    self.fromPause = NO;
    [self buildHome];
}

- (void)buildHome {
    if ([self.delegate respondsToSelector:@selector(launcherWillShowHome:)]) [self.delegate launcherWillShowHome:self];
    [self beginPageCentered:YES];
    CULauncherPalette *palette = self.palette;
    UIView *cover = [UIView new];
    cover.backgroundColor = palette.surface;
    cover.layer.cornerRadius = 22;
    cover.layer.cornerCurve = kCACornerCurveContinuous;
    self.homeCover = cover;

    UIStackView *identity = [UIStackView new];
    identity.axis = UILayoutConstraintAxisVertical;
    identity.alignment = UIStackViewAlignmentLeading;
    identity.spacing = 10;
    identity.translatesAutoresizingMaskIntoConstraints = NO;
    [cover addSubview:identity];
    UILayoutGuide *coverMargins = cover.layoutMarginsGuide;
    [NSLayoutConstraint activateConstraints:@[
        [identity.leadingAnchor constraintEqualToAnchor:coverMargins.leadingAnchor],
        [identity.trailingAnchor constraintEqualToAnchor:coverMargins.trailingAnchor],
        [identity.topAnchor constraintGreaterThanOrEqualToAnchor:coverMargins.topAnchor],
        [identity.centerYAnchor constraintEqualToAnchor:coverMargins.centerYAnchor]]];

    UIView *accent = [UIView new];
    accent.backgroundColor = palette.sectionHeading;
    accent.layer.cornerRadius = 2;
    [identity addArrangedSubview:accent];
    [NSLayoutConstraint activateConstraints:@[[accent.widthAnchor constraintEqualToConstant:28],
        [accent.heightAnchor constraintEqualToConstant:4]]];
    UILabel *title = [self label:self.gameTitle style:UIFontTextStyleLargeTitle];
    UIFont *titleFont = self.style.titleFont ?: [UIFont systemFontOfSize:38 weight:UIFontWeightBold];
    title.font = [[UIFontMetrics metricsForTextStyle:UIFontTextStyleLargeTitle]
        scaledFontForFont:titleFont compatibleWithTraitCollection:self.traitCollection];
    title.accessibilityTraits |= UIAccessibilityTraitHeader;
    [identity addArrangedSubview:title];
    self.homeCoverHeight = [cover.heightAnchor constraintGreaterThanOrEqualToConstant:104];
    self.homeCoverHeight.active = YES;
    if (self.coverImage) {
        UIImageView *art = [[UIImageView alloc] initWithImage:self.coverImage];
        art.contentMode = UIViewContentModeScaleAspectFit;
        [identity addArrangedSubview:art];
        NSLayoutConstraint *height = [art.heightAnchor constraintEqualToConstant:80];
        height.priority = UILayoutPriorityRequired - 1; // allow the stack to hide art at accessibility sizes
        [NSLayoutConstraint activateConstraints:@[[art.widthAnchor constraintEqualToConstant:80], height]];
        self.homeArt = art;
    }

    UIStackView *actions = [UIStackView new];
    actions.axis = UILayoutConstraintAxisVertical;
    actions.spacing = 10;
    UIStackView *layout = [[UIStackView alloc] initWithArrangedSubviews:@[cover, actions]];
    layout.axis = UILayoutConstraintAxisVertical;
    layout.spacing = 20;
    self.homeLayout = layout;
    self.scroll.clipsToBounds = NO;   // a card longer than the window runs off its edge, over the art
    [self.pageStack addArrangedSubview:layout];
    self.stack = actions;
    if (self.importProgress) {
        UILabel *status = [self label:[self text:@"Preparing game files…"] style:UIFontTextStyleBody];
        status.isAccessibilityElement = YES;
        status.accessibilityIdentifier = @"ImportProgress";
        status.accessibilityLabel = [self text:@"Import progress"];
        status.accessibilityValue = status.text;
        status.accessibilityTraits |= UIAccessibilityTraitUpdatesFrequently;
        [actions addArrangedSubview:status];
        self.importLabel = status;
        NSString *cancel = [self text:@"Cancel Import"];
        [self addButton:cancel icon:@"xmark" primary:NO action:^(CULauncher *launcher, UIButton *button) {
            [launcher.importProgress cancel];
            button.enabled = NO;
        }];
        [self liftHomeText:actions];
        [self focusNamed:cancel];
        return;
    }
    NSString *playTitle = [self text:@"Play"], *importTitle = [self text:@"Import Game Files"];
    BOOL ready = self.playReady;
    UIButton *play = [self addButton:playTitle icon:@"play.fill" primary:ready action:^(CULauncher *launcher, UIButton *__unused b) {
        if (launcher.play) launcher.play();
    }];
    [play.heightAnchor constraintGreaterThanOrEqualToConstant:54].active = YES;
    if (self.importAvailable && !self.requiresRelaunch) {
        [self addButton:importTitle icon:@"folder" primary:!ready action:^(CULauncher *launcher, UIButton *__unused b) {
            [launcher chooseGameFolder];
        }];
        if (self.importMessage) [actions addArrangedSubview:[self label:self.importMessage style:UIFontTextStyleBody]];
    }
    if ([self.delegate respondsToSelector:@selector(launcher:buildHomeActions:)])
        [self.delegate launcher:self buildHomeActions:self.builder];
    UIStackView *links = [UIStackView new];
    links.axis = UILayoutConstraintAxisVertical;
    links.spacing = 2;
    links.layoutMarginsRelativeArrangement = YES;
    links.directionalLayoutMargins = NSDirectionalEdgeInsetsMake(4, 6, 4, 6);
    links.backgroundColor = palette.surface;
    links.layer.cornerRadius = 16;
    links.layer.cornerCurve = kCACornerCurveContinuous;
    [actions addArrangedSubview:links];
    self.stack = links;
    UIButton *settings = [self addButton:[self text:@"Settings"] icon:@"gearshape" primary:NO action:^(CULauncher *launcher, UIButton *b) {
        launcher.settingsEntry = b.accessibilityIdentifier;
        [launcher openSettingsAtCategory:nil];
    }];
    [self styleRow:settings selected:NO];
    for (NSNumber *shortcut in self.homeShortcuts) {
        if (![self showsCategory:shortcut.integerValue]) continue;
        NSString *name = [self text:CUSettingsCategoryTitle(shortcut.integerValue)];
        UIButton *button = [self addButton:name icon:self.shortcutIcons[shortcut] ?: CategoryIcon(shortcut.integerValue)
            primary:NO action:^(CULauncher *launcher, UIButton *__unused b) {
            launcher.settingsEntry = name;
            [launcher openSettingsAtCategory:shortcut];
        }];
        [self styleRow:button selected:NO];
    }
    UIButton *about = [self addButton:[self text:@"About & Diagnostics"] icon:@"info.circle" primary:NO
        action:^(CULauncher *launcher, UIButton *__unused b) { [launcher showDiagnostics]; }];
    [self styleRow:about selected:NO];
    self.stack = actions;
    [self.builder inputStatus];
    for (NSString *notice in self.homeNotices) [self.stack addArrangedSubview:[self label:notice style:UIFontTextStyleFootnote]];
    play.enabled = ready && !self.requiresRelaunch;
    if (self.requiresRelaunch)
        [self.stack addArrangedSubview:[self label:[self text:@"Close and reopen the app to play again."]
                                              style:UIFontTextStyleFootnote]];
    [self liftHomeText:actions];
    [self focusNamed:play.enabled ? playTitle : (self.requiresRelaunch || !self.importAvailable) ?
        [self text:@"Settings"] : importTitle];
}

#pragma mark Import

- (void)chooseGameFolder {
    if (self.presentedViewController || self.importProgress || !self.importFolder) return;
    UIDocumentPickerViewController *picker = [[UIDocumentPickerViewController alloc]
        initForOpeningContentTypes:@[UTTypeFolder] asCopy:NO];
    picker.delegate = self;
    [self presentViewController:picker animated:YES completion:nil];
}

- (void)documentPickerWasCancelled:(UIDocumentPickerViewController *)__unused picker {
    self.importMessage = [self text:@"Import cancelled."];
    [self buildHome];
}

- (void)documentPicker:(UIDocumentPickerViewController *)picker didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    NSURL *source = urls.firstObject;
    if (!source || !self.importFolder) {
        [self documentPickerWasCancelled:picker];
        return;
    }
    NSProgress *progress = [NSProgress discreteProgressWithTotalUnitCount:1];
    progress.localizedAdditionalDescription = [self text:@"Opening the installation folder"];
    self.importProgress = progress;
    [self buildHome];
    __weak CULauncher *owner = self;
    self.importFolder(source, progress, ^(NSString *message) {
        CULauncher *launcher = owner;
        if (!launcher) return;
        launcher.importProgress = nil;
        launcher.importMessage = message;
        [launcher showHome];
        if (message) UIAccessibilityPostNotification(UIAccessibilityAnnouncementNotification, message);
    });
}

#pragma mark Diagnostics

- (void)showDiagnostics {
    NSString *entry = [self text:@"About & Diagnostics"];
    [self pushPage:entry returnFocus:entry focus:@"Back" backTitle:nil build:^(CULauncherBuilder *builder) {
        CULauncher *launcher = builder.launcher;
        [builder heading:entry];
        if (launcher.buildDescription) [builder text:launcher.buildDescription style:UIFontTextStyleBody];
        if (!launcher.exportDiagnostics) return;
        [builder note:@"Optional. Describe what happened and the steps to reproduce it. Include only details you want to share."];
        UITextField *description = [UITextField new];
        description.placeholder = [launcher text:@"Steps to reproduce"];
        description.accessibilityLabel = description.placeholder;
        description.borderStyle = UITextBorderStyleRoundedRect;
        description.font = [UIFont preferredFontForTextStyle:UIFontTextStyleBody];
        description.adjustsFontForContentSizeCategory = YES;
        [builder addView:description];
        UIButton *share = [builder capsule:@"Export Diagnostics…" icon:@"square.and.arrow.up" primary:YES
            action:^(CULauncher *owner, UIButton *button) {
                [description resignFirstResponder];
                [owner shareDiagnostics:description.text from:button];
            }];
        [builder addView:share];
    }];
}

- (void)shareDiagnostics:(NSString *)note from:(UIButton *)source {
    NSURL *report = self.exportDiagnostics ? self.exportDiagnostics(note ?: @"") : nil;
    if (!report) {
        [self presentNotice:[self text:@"Could not export diagnostics"]
                    message:[self text:@"Check available storage, then try Export Diagnostics again."]];
        return;
    }
    UIActivityViewController *share = [[UIActivityViewController alloc] initWithActivityItems:@[report]
        applicationActivities:nil];
    share.popoverPresentationController.sourceView = source;
    share.popoverPresentationController.sourceRect = source.bounds;
    __weak CULauncher *owner = self;
    share.completionWithItemsHandler = ^(UIActivityType __unused type, BOOL __unused completed, NSArray *__unused items,
                                         NSError *__unused failure) {
        CULauncher *launcher = owner;
        if (launcher.discardDiagnostics) launcher.discardDiagnostics(report);
    };
    [self presentViewController:share animated:YES completion:nil];
}

- (void)presentNotice:(NSString *)title message:(NSString *)message {
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:title message:message
        preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:[self text:@"OK"] style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}

#pragma mark Settings

- (BOOL)showsCategory:(CUSettingsCategory)category {
    // "Display & Sound" always holds the shared Sound section (CUAudioSession.h).
    if (category == CUSettingsCategoryDisplay && ([self showsSilentModeSetting] || [self showsPowerSavingSetting])) return YES;
    return ![self.delegate respondsToSelector:@selector(launcher:showsCategory:)] ||
        [self.delegate launcher:self showsCategory:category];
}

- (BOOL)showsSilentModeSetting {
    return ![self.delegate respondsToSelector:@selector(launcherShowsSilentModeSetting:)] ||
        [self.delegate launcherShowsSilentModeSetting:self];
}

- (BOOL)showsPowerSavingSetting {
    return [self.delegate respondsToSelector:@selector(launcherShowsPowerSavingSetting:)] &&
        [self.delegate launcherShowsPowerSavingSetting:self];
}

// The Battery section (CUPowerSaving.h), before Sound, for apps that cap their frame rate with it.
- (void)buildPowerSavingSection {
    [self.builder section:@"Battery"];
    [self.builder toggle:@"Save battery in Low Power Mode" key:CUPowerSavingKey];
    // A fixed string, so translated ports can look it up: CUPowerSavingFrameRate is 30.
    [self.builder note:@"On: while Low Power Mode is on, or the device is very warm, the game runs at 30 frames a "
                        "second at most. It goes back to its own rate when they end."];
}

// The Sound section every port shows at the end of "Display & Sound".
- (void)buildSoundSection {
    [self.builder section:@"Sound"];
    [self.builder toggle:@"Play sound in silent mode" key:CUAudioPlaysInSilentModeKey];
    [self.builder note:@"Off: the Ring/Silent switch mutes the game, as in most games. Music or podcasts "
                        "from other apps keep playing either way, and the game's own music stays quiet while they do."];
    // Spatial audio (CUSpatialAudio.h): the app's own renderer has a switch here; iOS's has one in Control Center.
    switch (CUSpatialAudioCurrentMode()) {
        case CUSpatialAudioModeApp:
            [self.builder toggle:@"Spatial audio" key:CUSpatialAudioKey];
            [self.builder note:@"With headphones, the game's sound plays from in front of you instead of inside your "
                                "head. With supported AirPods it stays in place as you turn your head. Off: plain stereo."];
            break;
        case CUSpatialAudioModeSystem:
            [self.builder note:@"With supported AirPods, iOS plays the game in spatial audio. To turn it off or on, "
                                "open Control Center, touch and hold the volume control, then tap Spatial Audio."];
            break;
        case CUSpatialAudioModeNone:
            break;
    }
}

- (NSArray<NSNumber *> *)visibleCategories {
    NSMutableArray *visible = [NSMutableArray array];
    for (NSNumber *category in CUSettingsAllCategories())
        if ([self showsCategory:category.integerValue]) [visible addObject:category];
    return visible;
}

- (void)showPauseSettings {
    self.fromPause = YES;
    self.settingsEntry = nil;
    [self openSettingsAtCategory:nil];
}

- (void)openSettingsAtCategory:(NSNumber *)category {
    [self.pages removeAllObjects];
    NSMutableDictionary *draft = [NSMutableDictionary dictionary];
    BOOL invalid = NO;
    for (NSString *key in self.store.defaults) {
        if (self.fromPause && [self.launchOnlyKeys containsObject:key]) continue;
        id value = [self.store valueForKey:key invalid:&invalid];
        if (value) draft[key] = value;
    }
    // Stored outside the port's store: the same key in every port.
    if ([self showsSilentModeSetting]) draft[CUAudioPlaysInSilentModeKey] = @(CUAudioPlaysInSilentMode());
    if ([self showsSilentModeSetting] && CUSpatialAudioCurrentMode() == CUSpatialAudioModeApp)
        draft[CUSpatialAudioKey] = @(CUSpatialAudioEnabled());
    if ([self showsPowerSavingSetting]) draft[CUPowerSavingKey] = @(CUPowerSavingEnabled());
    self.invalidOptions = invalid;
    self.draft = draft;
    if ([self.delegate respondsToSelector:@selector(launcher:didLoadDraft:)]) [self.delegate launcher:self didLoadDraft:draft];
    self.savedOptions = [draft copy];
    self.showingCategoryIndex = category == nil;
    if (category) self.category = category.integerValue;
    [self showSettingsAt:nil];
}

- (BOOL)enteredFromShortcut {
    return self.settingsEntry && ![self.settingsEntry isEqualToString:[self text:@"Settings"]];
}

- (void)showSettingsAt:(NSString *)focus {
    CGPoint railOffset = self.settingsRail ? self.settingsRail.contentOffset : CGPointZero;
    [self beginPageCentered:NO];
    self.settingsVisible = YES;
    self.settingsConsole = [self usesConsole];
    NSArray<NSNumber *> *visible = [self visibleCategories];
    if (self.settingsConsole && self.showingCategoryIndex) {
        // The rail always has a selected category: the first, unless a reflow
        // picked the category focused in the index.
        self.showingCategoryIndex = NO;
        self.category = visible.firstObject.integerValue;
    }
    if (![visible containsObject:@(self.category)]) self.category = visible.firstObject.integerValue;
    BOOL index = self.showingCategoryIndex;
    NSString *back = (!self.settingsConsole && !index && ![self enteredFromShortcut]) ? [self text:@"Settings"] :
        (self.fromPause ? [self text:@"Back"] : [self text:@"Launcher"]);
    [self addHeaderWithBack:back textBack:NO about:YES];
    NSString *title = index ? (self.fromPause ? [self text:@"Quick settings"] : [self text:@"Settings"]) :
        [self text:CUSettingsCategoryTitle(self.category)];
    UILabel *heading = [self label:title style:UIFontTextStyleLargeTitle];
    heading.accessibilityTraits |= UIAccessibilityTraitHeader;
    [self.pageStack addArrangedSubview:heading];
    if (self.invalidOptions)
        [self.stack addArrangedSubview:[self label:[self text:
            @"Some settings could not be read. Their defaults are shown until you change those settings."]
            style:UIFontTextStyleFootnote]];
    if (index || self.settingsConsole) [self addCategoryPickerInConsole:self.settingsConsole categories:visible];
    if (self.railHeading) self.columnHeadingHeight = [self.railHeading.heightAnchor constraintEqualToAnchor:heading.heightAnchor];
    if (index) {
        [self focusNamed:focus ?: [self text:CUSettingsCategoryTitle(visible.firstObject.integerValue)]];
        return;
    }
    NSUInteger categoryEnd = self.focusable.count;
    self.builder.placedEraseSavedGames = NO;
    [self.delegate launcher:self buildCategory:self.category builder:self.builder];
    // Every game that syncs saves with CloudSaves gets Erase Saved Games at the end of the page.
    if (self.category == CUSettingsCategoryProgression && self.offersEraseSavedGames) [self.builder eraseSavedGames];
    if (self.category == CUSettingsCategoryDisplay && [self showsPowerSavingSetting]) [self buildPowerSavingSection];
    if (self.category == CUSettingsCategoryDisplay && [self showsSilentModeSetting]) [self buildSoundSection];
    if (!focus) {
        focus = self.selectedCategoryButton.accessibilityIdentifier;
        if (!focus && categoryEnd < self.focusable.count) focus = self.focusable[categoryEnd].accessibilityIdentifier;
    }
    if (self.settingsRail) {
        [self.view layoutIfNeeded];
        self.settingsRail.contentOffset = railOffset;
        CGRect selected = [self.settingsRail convertRect:self.selectedCategoryButton.bounds fromView:self.selectedCategoryButton];
        [self.settingsRail scrollRectToVisible:selected animated:NO];
    }
    [self focusNamed:focus];
}

- (void)addCategoryPickerInConsole:(BOOL)console categories:(NSArray<NSNumber *> *)visible {
    UIStackView *categories = console ? [UIStackView new] : self.pageStack;
    if (console) {
        categories.axis = UILayoutConstraintAxisVertical;
        categories.spacing = 4;
        categories.layoutMarginsRelativeArrangement = YES;
        categories.directionalLayoutMargins = NSDirectionalEdgeInsetsMake(8, 8, 8, 8);
        categories.backgroundColor = self.palette.surface;
        categories.layer.cornerRadius = 16;
        categories.layer.cornerCurve = kCACornerCurveContinuous;
        UILabel *heading = [self label:[self text:self.fromPause ? @"Quick settings" : @"Settings"]
                                  style:UIFontTextStyleLargeTitle];
        heading.accessibilityTraits |= UIAccessibilityTraitHeader;
        self.railHeading = heading;
        UIStackView *railContent = [[UIStackView alloc] initWithArrangedSubviews:@[heading, categories]];
        railContent.axis = UILayoutConstraintAxisVertical;
        railContent.spacing = self.pageStack.spacing;
        railContent.translatesAutoresizingMaskIntoConstraints = NO;
        self.settingsRail = [CULauncherScrollView new];
        self.settingsRail.contentInsetAdjustmentBehavior = UIScrollViewContentInsetAdjustmentNever;
        self.railPane = [[UIStackView alloc] initWithArrangedSubviews:@[self.settingsRail]];
        self.railPane.axis = UILayoutConstraintAxisVertical;
        [self.columns insertArrangedSubview:self.railPane atIndex:0];
        [self.settingsRail addSubview:railContent];
        UILayoutGuide *content = self.settingsRail.contentLayoutGuide;
        UILayoutGuide *frame = self.settingsRail.frameLayoutGuide;
        [NSLayoutConstraint activateConstraints:@[
            [content.widthAnchor constraintEqualToAnchor:frame.widthAnchor],
            [railContent.topAnchor constraintEqualToAnchor:content.topAnchor constant:20],
            [railContent.bottomAnchor constraintEqualToAnchor:content.bottomAnchor constant:-16],
            [railContent.leadingAnchor constraintEqualToAnchor:content.leadingAnchor constant:16],
            [railContent.trailingAnchor constraintEqualToAnchor:content.trailingAnchor constant:-8]]];
    }
    for (NSNumber *value in visible) {
        CUSettingsCategory category = value.integerValue;
        NSString *title = [self text:CUSettingsCategoryTitle(category)];
        UIButton *button = [self buttonTitled:title icon:CategoryIcon(category) primary:NO
            action:^(CULauncher *launcher, UIButton *__unused b) {
            launcher.category = category;
            launcher.showingCategoryIndex = NO;
            [launcher showSettingsAt:console ? title : nil];
        }];
        BOOL selected = console && category == self.category;
        [self styleRow:button selected:selected];
        if (selected) self.selectedCategoryButton = button;
        if (!console) {
            NSString *summary = [self.delegate respondsToSelector:@selector(launcher:summaryForCategory:)] ?
                [self.delegate launcher:self summaryForCategory:category] : [self text:DefaultSummary(category)];
            UIButtonConfiguration *config = button.configuration;
            config.subtitle = summary;
            config.subtitleLineBreakMode = NSLineBreakByWordWrapping;
            config.contentInsets = NSDirectionalEdgeInsetsMake(10, 14, 10, 34);
            config.baseBackgroundColor = self.palette.surface;
            UIColor *summaryInk = self.palette.secondaryInk;
            config.subtitleTextAttributesTransformer = ^NSDictionary *(NSDictionary *incoming) {
                NSMutableDictionary *attributes = incoming.mutableCopy;
                attributes[NSForegroundColorAttributeName] = summaryInk;
                return attributes;
            };
            button.configuration = config;
            button.accessibilityHint = summary;
            UIImageView *chevron = [[UIImageView alloc] initWithImage:[UIImage systemImageNamed:@"chevron.forward"]];
            chevron.tintColor = self.palette.secondaryInk;
            chevron.translatesAutoresizingMaskIntoConstraints = NO;
            [button addSubview:chevron];
            [NSLayoutConstraint activateConstraints:@[
                [chevron.trailingAnchor constraintEqualToAnchor:button.trailingAnchor constant:-12],
                [chevron.centerYAnchor constraintEqualToAnchor:button.centerYAnchor]]];
        }
        [categories addArrangedSubview:button];
    }
}

- (void)saveSettings {
    if (!self.draft) return;
    BOOL changed = NO;
    if ([self.delegate respondsToSelector:@selector(launcher:saveExtraSettings:)])
        changed = [self.delegate launcher:self saveExtraSettings:self.draft];
    changed |= [self.store saveDraft:self.draft comparedWith:self.savedOptions];
    NSNumber *silent = self.draft[CUAudioPlaysInSilentModeKey];
    if (silent && ![silent isEqual:self.savedOptions[CUAudioPlaysInSilentModeKey]]) {
        [NSUserDefaults.standardUserDefaults setBool:silent.boolValue forKey:CUAudioPlaysInSilentModeKey];
        CUAudioSessionApply(NO, nil);
        [NSNotificationCenter.defaultCenter postNotificationName:CUAudioPlaysInSilentModeDidChangeNotification object:nil];
        changed = YES;
    }
    NSNumber *spatial = self.draft[CUSpatialAudioKey];
    if (spatial && ![spatial isEqual:self.savedOptions[CUSpatialAudioKey]]) {
        [NSUserDefaults.standardUserDefaults setBool:spatial.boolValue forKey:CUSpatialAudioKey];
        [NSNotificationCenter.defaultCenter postNotificationName:CUSpatialAudioDidChangeNotification object:nil];
        changed = YES;
    }
    NSNumber *power = self.draft[CUPowerSavingKey];
    if (power && ![power isEqual:self.savedOptions[CUPowerSavingKey]]) {
        [NSUserDefaults.standardUserDefaults setBool:power.boolValue forKey:CUPowerSavingKey];
        [NSNotificationCenter.defaultCenter postNotificationName:CUPowerSavingDidChangeNotification object:nil];
        changed = YES;
    }
    self.savedOptions = [self.draft copy];
    self.invalidOptions = [self.store hasInvalidValues];
    if (changed && self.settingsChanged) self.settingsChanged();
}

#pragma mark Pages

- (void)pushPage:(NSString *)title returnFocus:(NSString *)returnFocus build:(void (^)(CULauncherBuilder *))build {
    [self pushPage:title returnFocus:returnFocus focus:nil backTitle:nil build:build];
}

- (void)pushPage:(NSString *)title returnFocus:(NSString *)returnFocus focus:(NSString *)focus
       backTitle:(NSString *)backTitle build:(void (^)(CULauncherBuilder *))build {
    CULauncherPage *page = [CULauncherPage new];
    page.title = title;
    page.returnFocus = returnFocus;
    page.backTitle = backTitle;
    page.build = build;
    [self.pages addObject:page];
    [self rebuildFocusing:focus];
}

- (void)pushCapturePage:(NSString *)title returnFocus:(NSString *)returnFocus
                  build:(void (^)(CULauncherBuilder *))build presses:(BOOL (^)(NSSet<UIPress *> *, BOOL))presses {
    CULauncherPage *page = [CULauncherPage new];
    page.title = title;
    page.returnFocus = returnFocus;
    page.build = build;
    page.presses = presses;
    [self.pages addObject:page];
    [self rebuildFocusing:nil];
}

- (void)rebuildFocusing:(NSString *)identifier {
    CULauncherPage *page = self.pages.lastObject;
    if (page) {
        [self beginPageCentered:NO];
        NSString *back = page.backTitle ? [self text:page.backTitle] : page.presses ? [self text:@"Cancel"] : [self text:@"Back"];
        [self addHeaderWithBack:back textBack:page.backTitle != nil || page.presses != nil about:NO];
        page.build(self.builder);
        if (identifier) [self focusNamed:identifier];
        else [self focusButton:self.focusable.firstObject scroll:NO];
    } else if (self.draft) {
        [self showSettingsAt:identifier];
    } else {
        [self buildHome];
        if (identifier) [self focusNamed:identifier];
    }
}

- (void)goBack {
    [self goBackFocusing:nil];
}

- (void)goBackFocusing:(NSString *)identifier {
    CULauncherPage *page = self.pages.lastObject;
    if (page) {
        [self.pages removeLastObject];
        [self rebuildFocusing:identifier ?: page.returnFocus];
    } else if (self.settingsVisible && !self.settingsConsole && !self.showingCategoryIndex && ![self enteredFromShortcut]) {
        NSString *previous = [self text:CUSettingsCategoryTitle(self.category)];
        self.showingCategoryIndex = YES;
        [self showSettingsAt:previous];
    } else if (self.fromPause && self.dismissSettings) {
        self.dismissSettings(NO);
    } else if (self.draft) {
        NSString *entry = self.settingsEntry;
        [self showHome];
        if (entry) [self focusNamed:entry];
    }
}

- (BOOL)accessibilityPerformEscape {
    if (!self.draft && !self.pages.count) return NO;
    [self goBack];
    return YES;
}

// Rebuilding can add or remove rows. Keep the edited row where it was in the
// viewport, including when a stepper reaches its limit.
- (void)refreshAt:(NSString *)identifier {
    [self saveSettings];
    UIButton *old = self.focusedButton;
    for (UIButton *button in self.focusable)
        if (identifier && [button.accessibilityIdentifier isEqual:identifier]) old = button;
    CGFloat previousY = old ? [old convertRect:old.bounds toView:self.view].origin.y : 0;
    CGPoint offset = self.scroll.contentOffset;
    [self rebuildFocusing:identifier];
    for (UIButton *button in self.focusable) {
        if (old && [button.accessibilityIdentifier isEqual:identifier]) {
            CGFloat newY = [button convertRect:button.bounds toView:self.view].origin.y;
            offset.y = self.scroll.contentOffset.y + newY - previousY;
            break;
        }
    }
    UIEdgeInsets inset = self.scroll.adjustedContentInset;
    CGFloat bottom = self.scroll.contentSize.height - self.scroll.bounds.size.height + inset.bottom;
    offset.y = MAX(-inset.top, MIN(offset.y, bottom));
    [self.scroll setContentOffset:offset animated:NO];
}

#pragma mark Keyboard

- (void)pressesBegan:(NSSet<UIPress *> *)presses withEvent:(UIPressesEvent *)event {
    CULauncherPage *page = self.pages.lastObject;
    if (page.presses) {
        if (page.presses(presses, YES)) return;
        for (UIPress *press in presses)
            if (press.key.keyCode == UIKeyboardHIDUsageKeyboardEscape) {
                [self goBack];
                return;
            }
        [super pressesBegan:presses withEvent:event];
        return;
    }
    __weak CULauncher *owner = self;
    NSSet *unhandled = [self.keyboard pressesBegan:presses handler:^(CUMenuEvent menu) { [owner menuEvent:menu]; }];
    if (unhandled.count) [super pressesBegan:unhandled withEvent:event];
}

- (void)pressesEnded:(NSSet<UIPress *> *)presses withEvent:(UIPressesEvent *)event {
    [self.keyboard pressesEnded:presses];
    CULauncherPage *page = self.pages.lastObject;
    if (page.presses && page.presses(presses, NO)) return;
    [super pressesEnded:presses withEvent:event];
}

- (void)pressesCancelled:(NSSet<UIPress *> *)presses withEvent:(UIPressesEvent *)event {
    [self.keyboard pressesCancelled];
    [super pressesCancelled:presses withEvent:event];
}
@end

@implementation CULauncherFrameTarget
- (void)frame:(CADisplayLink *)link {
    CULauncher *launcher = self.launcher;
    if (launcher) [launcher navigationFrame];
    else [link invalidate];
}
@end
