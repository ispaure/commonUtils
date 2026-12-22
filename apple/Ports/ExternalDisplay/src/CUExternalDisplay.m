// Generalized from NOLF2's external display (nolf2-ios runtime/kernel/src/sys/
// ios/ios_window.mm: GameExternalView, GameExternalScene) with FlatOut 2's
// background handling and device cover.
#import "CUExternalDisplay.h"

#import <QuartzCore/QuartzCore.h>

@implementation CUExternalDisplayView
+ (Class)layerClass { return CAMetalLayer.class; }
- (CAMetalLayer *)metalLayer { return (CAMetalLayer *)self.layer; }
- (void)layoutSubviews {
    [super layoutSubviews];
    // The display's own pixel density, in whole pixels.
    CGFloat scale = self.window.windowScene.screen.nativeScale;
    if (scale <= 0) scale = self.traitCollection.displayScale;
    if (scale <= 0) scale = 1;
    self.contentScaleFactor = scale;
    self.metalLayer.drawableSize = CGSizeMake(round(self.bounds.size.width * scale), round(self.bounds.size.height * scale));
}
@end

@interface CUExternalDisplay ()
@property(nonatomic, weak, nullable) CUExternalDisplaySceneDelegate *delegate;
@property(nonatomic, strong, nullable) id registration;
@property(nonatomic) BOOL frameDue, wasAttached;
@property(nonatomic) int shownState;   // the registration's last logged availability (-1: not read yet)
@property(nonatomic) CGPoint pointer, mirrorPointer;
@property(nonatomic) CGRect pointerInput;
@property(nonatomic) BOOL pointerVisible, mirrorPointerVisible;
@property(nonatomic, strong, nullable) UIHoverGestureRecognizer *hover;
@property(nonatomic) void (*frameCallback)(void *);
@property(nonatomic) void *frameContext;
@property(nonatomic) void (*attachCallback)(bool, void *);
@property(nonatomic) void *attachContext;
- (void)sceneConnected:(CUExternalDisplaySceneDelegate *)delegate;
- (void)sceneLeft:(CUExternalDisplaySceneDelegate *)delegate;
- (void)updateAttachment;
- (void)logShownState;
- (void)log:(NSString *)message;
@end

@interface CUExternalDisplaySceneDelegate ()
@property(nonatomic, strong, nullable) CADisplayLink *link;
@property(nonatomic, strong, nullable) CUExternalDisplayView *surface;
@property(nonatomic, strong, nullable) UIImageView *cursor, *mirrorImage, *mirrorCursor;
@property(nonatomic, weak, nullable) UIView *lastMirrorSource;
@property(nonatomic) CGRect mirrorSourceBounds;
@property(nonatomic) CFTimeInterval lastMirrorFrame;
@end

static UIImage *CursorImage(CUExternalDisplay *display) {
    return display.cursorImage ?: [UIImage systemImageNamed:@"arrow.up.left"];
}

@implementation CUExternalDisplaySceneDelegate
- (void)scene:(UIScene *)scene willConnectToSession:(UISceneSession *)session options:(UISceneConnectionOptions *)options {
    (void)session; (void)options;
    if (![scene isKindOfClass:UIWindowScene.class]) return;
    UIWindowScene *windowScene = (UIWindowScene *)scene;
    UIViewController *controller = [UIViewController new];
    UIView *root = controller.view;
    root.backgroundColor = UIColor.blackColor;
    root.userInteractionEnabled = NO;
    CUExternalDisplayView *surface = [[CUExternalDisplayView alloc] initWithFrame:root.bounds];
    surface.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    surface.backgroundColor = UIColor.blackColor;
    surface.hidden = YES;
    self.cursor = [UIImageView new];
    self.cursor.layer.magnificationFilter = kCAFilterNearest;
    self.cursor.hidden = YES;
    [surface addSubview:self.cursor];
    [root addSubview:surface];
    self.surface = surface;
    self.mirrorImage = [[UIImageView alloc] initWithFrame:root.bounds];
    self.mirrorImage.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    self.mirrorImage.contentMode = UIViewContentModeScaleAspectFit;
    [root addSubview:self.mirrorImage];
    self.mirrorCursor = [UIImageView new];
    self.mirrorCursor.layer.magnificationFilter = kCAFilterNearest;
    self.mirrorCursor.hidden = YES;
    [root addSubview:self.mirrorCursor];
    self.window = [[UIWindow alloc] initWithWindowScene:windowScene];
    self.window.backgroundColor = UIColor.blackColor;
    self.window.rootViewController = controller;
    CUExternalDisplay *display = CUExternalDisplay.shared;
    self.window.hidden = !CUExternalWindowVisible(display.keepsSystemMirroring, display.presenting, display.mirrorSource != nil);
    [surface layoutIfNeeded];
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *))
        self.link = [windowScene displayLinkWithTarget:self selector:@selector(refresh:)];
    else
#endif
        self.link = [windowScene.screen displayLinkWithTarget:self selector:@selector(refresh:)];
    [self.link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
    [CUExternalDisplay.shared sceneConnected:self];
}

- (void)sceneDidDisconnect:(UIScene *)scene {
    (void)scene;
    [self.link invalidate];
    self.link = nil;
    [CUExternalDisplay.shared sceneLeft:self];
    self.surface = nil;
    self.cursor = self.mirrorImage = self.mirrorCursor = nil;
    self.window = nil;
}

// AirPlay can put the display's scene in the background; the picture returns meanwhile. The system
// decides when the scene's content shows, so its states are logged: a test report then tells a scene
// the system stopped showing (mirroring returns on the display) from one the app stopped drawing.
- (void)sceneDidEnterBackground:(UIScene *)scene {
    (void)scene;
    [CUExternalDisplay.shared log:@"external display scene in the background"];
    [CUExternalDisplay.shared updateAttachment];
}
- (void)sceneWillEnterForeground:(UIScene *)scene {
    (void)scene;
    [CUExternalDisplay.shared log:@"external display scene in the foreground"];
    dispatch_async(dispatch_get_main_queue(), ^{ [CUExternalDisplay.shared updateAttachment]; });
}
- (void)sceneWillResignActive:(UIScene *)scene {
    (void)scene;
    [CUExternalDisplay.shared log:@"external display scene inactive"];
}
- (void)sceneDidBecomeActive:(UIScene *)scene {
    (void)scene;
    [CUExternalDisplay.shared log:@"external display scene active"];
}

- (void)updateGameCursor {
    CUExternalDisplay *display = CUExternalDisplay.shared;
    CUExternalDisplayView *surface = self.surface;
    UIImageView *cursor = self.cursor;
    if (!surface || !cursor) return;
    CGPoint mapped;
    const CGRect picture = surface.picture;
    cursor.hidden = !display.pointerVisible || display.mirrorSource || surface.hidden ||
        !CUExternalPointerPoint(display.pointer, display.pointerInput, picture, surface.verticalInset, &mapped);
    if (cursor.hidden) return;
    cursor.image = CursorImage(display);
    const CGFloat scale = surface.contentScaleFactor;
    const CGFloat pixel = CUCursorPixel(picture.size.width, scale);
    const CGPoint hotspot = display.cursorHotspot;
    cursor.frame = CGRectMake(round(mapped.x * scale) / scale - hotspot.x * pixel,
        round(mapped.y * scale) / scale - hotspot.y * pixel,
        cursor.image.size.width * pixel, cursor.image.size.height * pixel);
}

- (void)updateMirrorCursor:(UIView *)source {
    CUExternalDisplay *display = CUExternalDisplay.shared;
    CGPoint mapped;
    self.mirrorCursor.hidden = !display.mirrorPointerVisible || !self.mirrorImage.image ||
        !CGRectEqualToRect(source.bounds, self.mirrorSourceBounds) ||
        !CUMirrorPointerPoint(display.mirrorPointer, source.bounds, self.mirrorImage.bounds, &mapped);
    if (self.mirrorCursor.hidden) return;
    self.mirrorCursor.image = CursorImage(display);
    const CGRect picture = CUAspectFitRect(self.mirrorImage.bounds, source.bounds.size);
    const CGFloat scale = self.surface.contentScaleFactor;
    const CGFloat pixel = CUCursorPixel(picture.size.width, scale);
    const CGPoint origin = [self.mirrorImage convertPoint:mapped toView:self.mirrorCursor.superview];
    const CGSize size = self.mirrorCursor.image.size;
    const CGPoint hotspot = display.cursorHotspot;
    self.mirrorCursor.frame = CGRectMake(round(origin.x * scale) / scale - hotspot.x * pixel,
        round(origin.y * scale) / scale - hotspot.y * pixel, size.width * pixel, size.height * pixel);
}

- (void)refresh:(CADisplayLink *)link {
    CUExternalDisplay *display = CUExternalDisplay.shared;
    if (display.delegate != self) return;
    [display logShownState];
    UIView *source = display.mirrorSource;
    const BOOL showGame = display.presenting && !source;
    self.surface.hidden = !showGame;
    const BOOL visible = CUExternalWindowVisible(display.keepsSystemMirroring, display.presenting, source != nil);
    if (self.window.hidden == visible) self.window.hidden = !visible;
    display.frameDue = showGame;
    if (showGame) {
        if (display.frameRequested) display.frameRequested();
        if (display.frameCallback) display.frameCallback(display.frameContext);
    }
    if (!source.window || CGRectIsEmpty(source.bounds)) {
        self.mirrorImage.image = nil;
        self.mirrorCursor.hidden = YES;
        self.lastMirrorSource = nil;
        return;
    }
    [self updateMirrorCursor:source];
    const double fps = display.mirrorFramesPerSecond > 0 ? display.mirrorFramesPerSecond : 30;
    if (self.lastMirrorSource == source && link.timestamp - self.lastMirrorFrame < 1.0 / fps) return;
    self.lastMirrorSource = source;
    self.lastMirrorFrame = link.timestamp;

    // Keep one live view on the device and mirror its visible state, so
    // focus, edits and settings are shared by both displays.
    const CGSize size = source.bounds.size;
    const CGSize target = self.mirrorImage.bounds.size;
    if (target.width <= 0 || target.height <= 0) return;
    UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
    const CGFloat scale = MIN(target.width / size.width, target.height / size.height);
    format.scale = MAX(1, MIN(2, scale * self.surface.contentScaleFactor));
    format.opaque = YES;
    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:size format:format];
    __block BOOL drawn = NO;
    UIImage *image = [renderer imageWithActions:^(UIGraphicsImageRendererContext *__unused context) {
        drawn = [source drawViewHierarchyInRect:(CGRect){CGPointZero, size} afterScreenUpdates:NO];
    }];
    if (drawn) {
        self.mirrorImage.image = image;
        self.mirrorSourceBounds = source.bounds;
        [self updateMirrorCursor:source];
    }
}
@end

@implementation CUExternalDisplay
+ (CUExternalDisplay *)shared {
    static CUExternalDisplay *display;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ display = [self new]; });
    return display;
}

- (instancetype)init {
    if ((self = [super init])) {
        _sceneConfigurationName = @"External Display";
        _mirrorFramesPerSecond = 30;
        _cursorHotspot = CGPointMake(1, 1);
        _shownState = -1;
    }
    return self;
}

- (void)log:(NSString *)message {
    if (self.log) self.log(message);
}

- (void)registerAccessoryWithViewController:(UIViewController *)controller {
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *)) {
        if (self.registration || !controller) return;
        UISceneConfiguration *config = [[UISceneConfiguration alloc] initWithName:self.sceneConfigurationName
            sessionRole:UIWindowSceneSessionRoleExternalDisplayNonInteractive];
        config.delegateClass = CUExternalDisplaySceneDelegate.class;
        self.registration = [controller registerSceneAccessory:
            [UISceneAccessory externalNonInteractiveSceneAccessoryWithConfiguration:config]];
        [self log:@"external display accessory registered"];
    }
#else
    (void)controller;
#endif
}

// The system shows the accessory's scene only while its registration is available; otherwise the display
// mirrors the device. Logged on each change, read once per display refresh.
- (void)logShownState {
#if CU_HAS_IOS27_SDK
    if (@available(iOS 27.0, *)) {
        UISceneAccessoryRegistration *registration = self.registration;
        if (!registration) return;
        const int state = (registration.available ? 1 : 0) | (registration.enabled ? 2 : 0);
        if (state == self.shownState) return;
        self.shownState = state;
        [self log:[NSString stringWithFormat:@"external display accessory available=%d enabled=%d",
            state & 1, (state >> 1) & 1]];
    }
#endif
}

- (CUExternalDisplayView *)surface { return self.delegate.surface; }
- (UIWindowScene *)scene { return self.delegate.window.windowScene; }

- (BOOL)isAttached {
    UIWindowScene *scene = self.scene;
    return scene && self.surface && scene.activationState != UISceneActivationStateBackground;
}

- (void)sceneConnected:(CUExternalDisplaySceneDelegate *)delegate {
    self.delegate = delegate;
    self.frameDue = YES;
    const CGSize size = delegate.window.windowScene.coordinateSpace.bounds.size;
    [self log:[NSString stringWithFormat:@"external display connected: %.0fx%.0f points, scale %.2f",
        size.width, size.height, delegate.surface.contentScaleFactor]];
    if (self.surfaceConnected && delegate.surface) self.surfaceConnected(delegate.surface);
    [self updateAttachment];
}

- (void)sceneLeft:(CUExternalDisplaySceneDelegate *)delegate {
    if (self.delegate != delegate) return;
    [self log:@"external display disconnected"];
    self.delegate = nil;
    self.frameDue = NO;
    [self updateAttachment];
}

- (void)updateAttachment {
    const BOOL attached = self.attached;
    if (attached == self.wasAttached) return;
    self.wasAttached = attached;
    if (!attached) self.frameDue = NO;
    [self log:[NSString stringWithFormat:@"external display %@", attached ? @"attached" : @"detached"]];
    if (self.attachmentChanged) self.attachmentChanged(attached);
    if (self.attachCallback) self.attachCallback(attached, self.attachContext);
}

- (void)setMirrorSource:(UIView *)source {
    UIView *previous = _mirrorSource;
    if (previous == source) return;
    if (self.hover) [previous removeGestureRecognizer:self.hover];
    _mirrorSource = source;
    self.mirrorPointerVisible = NO;
    self.hover = nil;
    if (!source) return;
    UIHoverGestureRecognizer *hover = [[UIHoverGestureRecognizer alloc] initWithTarget:self action:@selector(hovered:)];
    hover.allowedTouchTypes = @[@(UITouchTypeIndirectPointer)];
    hover.cancelsTouchesInView = NO;
    [source addGestureRecognizer:hover];
    self.hover = hover;
}

- (void)hovered:(UIHoverGestureRecognizer *)hover {
    if (hover.view != self.mirrorSource) return;
    self.mirrorPointerVisible = hover.state == UIGestureRecognizerStateBegan || hover.state == UIGestureRecognizerStateChanged;
    if (self.mirrorPointerVisible) self.mirrorPointer = [hover locationInView:hover.view];
}

- (void)setPointer:(CGPoint)point input:(CGRect)input visible:(BOOL)visible {
    self.pointer = point;
    self.pointerInput = input;
    self.pointerVisible = visible;
    [self.delegate updateGameCursor];
}

- (void *)metalLayerTakingFrame:(BOOL)takeFrame {
    if (!self.presenting || self.mirrorSource || !self.attached) return NULL;
    if (takeFrame) {
        if (!self.frameDue) return NULL;
        self.frameDue = NO;
    }
    return (__bridge void *)self.surface.layer;
}

+ (UIView *)coverViewWithText:(NSString *)text {
    UIView *cover = [UIView new];
    cover.backgroundColor = UIColor.blackColor;
    cover.userInteractionEnabled = NO;
    UILabel *label = [UILabel new];
    label.text = text ?: NSLocalizedString(@"Playing on the external display", nil);
    label.textColor = [UIColor colorWithWhite:0.75 alpha:1];
    label.font = [UIFont preferredFontForTextStyle:UIFontTextStyleHeadline];
    label.adjustsFontForContentSizeCategory = YES;
    label.numberOfLines = 0;
    label.textAlignment = NSTextAlignmentCenter;
    label.translatesAutoresizingMaskIntoConstraints = NO;
    [cover addSubview:label];
    [NSLayoutConstraint activateConstraints:@[
        [label.centerXAnchor constraintEqualToAnchor:cover.centerXAnchor],
        [label.centerYAnchor constraintEqualToAnchor:cover.centerYAnchor],
        [label.widthAnchor constraintLessThanOrEqualToAnchor:cover.widthAnchor constant:-32]]];
    return cover;
}
@end

bool CUExternalDisplayAttached(void) { return CUExternalDisplay.shared.attached; }

void *CUExternalDisplayMetalLayer(bool takeFrame) { return [CUExternalDisplay.shared metalLayerTakingFrame:takeFrame]; }

void CUExternalDisplaySetPresenting(bool presenting) { CUExternalDisplay.shared.presenting = presenting; }

void CUExternalDisplaySetPicture(CUExternalPicture frame, double drawableWidth, double drawableHeight,
                                 unsigned sourceHeight) {
    CUExternalDisplayView *surface = CUExternalDisplay.shared.surface;
    if (!surface || drawableWidth <= 0 || drawableHeight <= 0) return;
    const CGRect bounds = surface.bounds;
    surface.picture = CGRectMake(bounds.origin.x + frame.x * bounds.size.width / drawableWidth,
        bounds.origin.y + frame.y * bounds.size.height / drawableHeight,
        frame.width * bounds.size.width / drawableWidth, frame.height * bounds.size.height / drawableHeight);
    surface.verticalInset = sourceHeight ? (CGFloat)frame.inset / sourceHeight : 0;
}

void CUExternalDisplaySetPointer(CGPoint point, CGRect input, bool visible) {
    [CUExternalDisplay.shared setPointer:point input:input visible:visible];
}

void CUExternalDisplaySetFrameCallback(void (*callback)(void *), void *context) {
    CUExternalDisplay.shared.frameCallback = callback;
    CUExternalDisplay.shared.frameContext = context;
}

void CUExternalDisplaySetAttachmentCallback(void (*callback)(bool, void *), void *context) {
    CUExternalDisplay.shared.attachCallback = callback;
    CUExternalDisplay.shared.attachContext = context;
}
