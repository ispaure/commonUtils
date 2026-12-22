// Compiled into the app target. The presenting window owns the viewfinder.
@import UIKit;
@import AVFoundation;
@import CoreImage;
@import Vision;

static void *CUPreviewRotation = &CUPreviewRotation;

static AVCaptureDevice *cameraForViewfinder(BOOL scanning) {
    AVCaptureDevice *wide = [AVCaptureDevice defaultDeviceWithDeviceType:AVCaptureDeviceTypeBuiltInWideAngleCamera
        mediaType:AVMediaTypeVideo position:AVCaptureDevicePositionBack];
    if (scanning) {
        if (@available(iOS 15.0, *)) {
            AVCaptureDevice *close = [AVCaptureDevice defaultDeviceWithDeviceType:AVCaptureDeviceTypeBuiltInUltraWideCamera
                mediaType:AVMediaTypeVideo position:AVCaptureDevicePositionBack];
            if (close && [close isFocusModeSupported:AVCaptureFocusModeContinuousAutoFocus] &&
                close.minimumFocusDistance > 0 &&
                (!wide || wide.minimumFocusDistance < 0 || close.minimumFocusDistance < wide.minimumFocusDistance)) {
                return close;
            }
        }
    }
    return wide ?: [AVCaptureDevice defaultDeviceWithMediaType:AVMediaTypeVideo];
}

static AVCaptureVideoOrientation cameraOrientation(UIInterfaceOrientation scene) {
    switch (scene) {
        case UIInterfaceOrientationLandscapeLeft: return AVCaptureVideoOrientationLandscapeLeft;
        case UIInterfaceOrientationLandscapeRight: return AVCaptureVideoOrientationLandscapeRight;
        case UIInterfaceOrientationPortraitUpsideDown: return AVCaptureVideoOrientationPortraitUpsideDown;
        default: return AVCaptureVideoOrientationPortrait;
    }
}

@interface CUCameraPreview : UIView
@end
@implementation CUCameraPreview
+ (Class)layerClass { return AVCaptureVideoPreviewLayer.class; }
@end

@interface CURoomViewfinder : UIViewController <AVCapturePhotoCaptureDelegate, AVCaptureVideoDataOutputSampleBufferDelegate>
@property(nonatomic, strong) AVCaptureSession *session;
@property(nonatomic, strong) AVCapturePhotoOutput *output;
@property(nonatomic, strong) AVCaptureVideoDataOutput *scanner;
@property(nonatomic, strong) VNDetectBarcodesRequest *barcodeRequest;
@property(nonatomic) NSTimeInterval lastScan;
@property(nonatomic, strong) AVCaptureDeviceRotationCoordinator *rotation API_AVAILABLE(ios(17.0));
@property(nonatomic, strong) dispatch_queue_t cameraQueue;
@property(nonatomic, strong) UILabel *caption;
@property(nonatomic, strong) UIButton *shutter;
@property(nonatomic, copy) NSString *prompt;
@property(nonatomic, copy) NSString *failure;
@property(nonatomic, copy) NSString *invite;
@property(nonatomic, strong) UIImage *capturedImage;
@property(nonatomic) BOOL cameraStarted;
@property(atomic) BOOL finished;
@end

@implementation CURoomViewfinder
- (void)openScannerInWindow:(UIWindow *)window caption:(NSString *)prompt {
    self.scanner = [AVCaptureVideoDataOutput new];
    self.scanner.alwaysDiscardsLateVideoFrames = YES;
    self.barcodeRequest = [VNDetectBarcodesRequest new];
    self.barcodeRequest.symbologies = @[VNBarcodeSymbologyQR];
    [self openInWindow:window caption:prompt];
}
- (void)openInWindow:(UIWindow *)window caption:(NSString *)prompt {
    UIViewController *presenter = window.rootViewController;
    while (presenter.presentedViewController) presenter = presenter.presentedViewController;
    BOOL active = window.windowScene ? window.windowScene.activationState == UISceneActivationStateForegroundActive
                                     : UIApplication.sharedApplication.applicationState == UIApplicationStateActive;
    if (!active || !presenter ||
        presenter.view.window != window || presenter.isBeingDismissed) {
        self.failure = @"Return to the app window and try the camera again.";
        self.finished = YES;
        return;
    }
    self.prompt = prompt;
    self.cameraQueue = dispatch_queue_create("commonutils.room.camera", DISPATCH_QUEUE_SERIAL);
    self.session = [AVCaptureSession new];
    if (!self.scanner) self.output = [AVCapturePhotoOutput new];
    self.modalPresentationStyle = UIModalPresentationFullScreen;
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(sceneInactive:)
        name:(window.windowScene ? UISceneWillDeactivateNotification : UIApplicationWillResignActiveNotification)
        object:(window.windowScene ?: (id)UIApplication.sharedApplication)];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(sessionInterrupted:)
        name:AVCaptureSessionWasInterruptedNotification object:self.session];
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(sessionInterrupted:)
        name:AVCaptureSessionRuntimeErrorNotification object:self.session];
    [presenter presentViewController:self animated:NO completion:nil];
}
- (void)sceneInactive:(NSNotification *)note { [self close]; }
- (void)sessionInterrupted:(NSNotification *)note {
    dispatch_async(dispatch_get_main_queue(), ^{
        if (!self.finished) {
            self.failure = @"Camera interrupted. Open the camera again to retry.";
            [self close];
        }
    });
}

- (UIButton *)control:(NSString *)title action:(SEL)action primary:(BOOL)primary {
    UIButton *button = [UIButton buttonWithType:UIButtonTypeSystem];
    UIButtonConfiguration *style = UIButtonConfiguration.filledButtonConfiguration;
    style.title = title;
    style.baseForegroundColor = UIColor.whiteColor;
    style.baseBackgroundColor = primary ? [UIColor colorWithRed:.12 green:.27 blue:.20 alpha:1] : UIColor.blackColor;
    style.cornerStyle = UIButtonConfigurationCornerStyleCapsule;
    button.configuration = style;
    button.titleLabel.adjustsFontForContentSizeCategory = YES;
    button.titleLabel.numberOfLines = 0;
    [button.heightAnchor constraintGreaterThanOrEqualToConstant:44].active = YES;
    [button addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    return button;
}
- (void)loadView {
    self.view = [CUCameraPreview new];
    self.view.backgroundColor = UIColor.blackColor;
    AVCaptureVideoPreviewLayer *preview = (id)self.view.layer;
    preview.videoGravity = AVLayerVideoGravityResizeAspectFill;
    preview.session = self.session;
    self.caption = [UILabel new];
    self.caption.font = [UIFont preferredFontForTextStyle:UIFontTextStyleHeadline];
    self.caption.adjustsFontForContentSizeCategory = YES;
    self.caption.textColor = UIColor.whiteColor;
    self.caption.backgroundColor = UIColor.blackColor;
    self.caption.numberOfLines = 0;
    self.caption.text = self.prompt;
    self.caption.textAlignment = NSTextAlignmentCenter;
    self.caption.accessibilityTraits |= UIAccessibilityTraitHeader;
    UIButton *cancel = [self control:@"Cancel" action:@selector(close) primary:NO];
    UIStackView *controls = [[UIStackView alloc] initWithArrangedSubviews:@[cancel]];
    if (!self.scanner) {
        self.shutter = [self control:@"Take photo" action:@selector(takeFrame) primary:YES];
        self.shutter.enabled = NO;
        [controls addArrangedSubview:self.shutter];
    }
    controls.spacing = 8;
    UILayoutGuide *safe = self.view.safeAreaLayoutGuide;
    for (UIView *item in @[self.caption, controls]) {
        item.translatesAutoresizingMaskIntoConstraints = NO;
        [self.view addSubview:item];
        [NSLayoutConstraint activateConstraints:@[
            [item.centerXAnchor constraintEqualToAnchor:safe.centerXAnchor],
            [item.leadingAnchor constraintGreaterThanOrEqualToAnchor:safe.leadingAnchor constant:8],
            [item.trailingAnchor constraintLessThanOrEqualToAnchor:safe.trailingAnchor constant:-8]
        ]];
    }
    [self.caption.topAnchor constraintEqualToAnchor:safe.topAnchor constant:6].active = YES;
    [controls.bottomAnchor constraintEqualToAnchor:safe.bottomAnchor constant:-6].active = YES;
    [self.caption.bottomAnchor constraintLessThanOrEqualToAnchor:controls.topAnchor constant:-4].active = YES;
}
- (void)setCaptionText:(NSString *)text {
    if (![self.caption.text isEqualToString:text]) self.caption.text = text;
}
- (void)viewDidAppear:(BOOL)animated {
    [super viewDidAppear:animated];
    if (self.cameraStarted) return;
    self.cameraStarted = YES;
    dispatch_async(self.cameraQueue, ^{
        if (self.finished) return;
        AVCaptureDevice *device = cameraForViewfinder(self.scanner != nil);
        AVCaptureDeviceInput *input = device ? [AVCaptureDeviceInput deviceInputWithDevice:device error:NULL] : nil;
        [self.session beginConfiguration];
        if (self.scanner && [self.session canSetSessionPreset:AVCaptureSessionPreset1920x1080])
            self.session.sessionPreset = AVCaptureSessionPreset1920x1080;
        else if ([self.session canSetSessionPreset:AVCaptureSessionPreset1280x720])
            self.session.sessionPreset = AVCaptureSessionPreset1280x720;
        BOOL ready = input && [self.session canAddInput:input];
        if (ready) {
            [self.session addInput:input];
            AVCaptureOutput *output = self.scanner ? (AVCaptureOutput *)self.scanner : self.output;
            ready = [self.session canAddOutput:output];
            if (ready) {
                [self.session addOutput:output];
                if (self.scanner) {
                    dispatch_queue_t scanQueue = dispatch_queue_create("commonutils.room.barcode", DISPATCH_QUEUE_SERIAL);
                    [self.scanner setSampleBufferDelegate:self queue:scanQueue];
                }
            }
        }
        BOOL turnOffTorch = device.hasTorch && device.torchMode != AVCaptureTorchModeOff;
        BOOL focus = self.scanner && [device isFocusModeSupported:AVCaptureFocusModeContinuousAutoFocus];
        if (ready && (turnOffTorch || focus)) {
            if ([device lockForConfiguration:NULL]) {
                if (turnOffTorch) device.torchMode = AVCaptureTorchModeOff;
                if (focus) device.focusMode = AVCaptureFocusModeContinuousAutoFocus;
                [device unlockForConfiguration];
            } else if (turnOffTorch) {
                ready = NO;
            }
        }
        [self.session commitConfiguration];
        if (ready && !self.finished) [self.session startRunning];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.finished) return;
            if (!self.session.isRunning) {
                self.failure = @"Camera unavailable. Check camera access and try again.";
                [self close];
            } else {
                if (@available(iOS 17.0, *)) {
                    self.rotation = [[AVCaptureDeviceRotationCoordinator alloc]
                        initWithDevice:device previewLayer:self.view.layer];
                    [self.rotation addObserver:self forKeyPath:@"videoRotationAngleForHorizonLevelPreview"
                        options:0 context:CUPreviewRotation];
                }
                [self updateOrientationForPhoto:NO];
                self.shutter.enabled = YES;
            }
        });
    });
}
- (NSString *)readQR:(VNImageRequestHandler *)handler {
    if (![handler performRequests:@[self.barcodeRequest] error:NULL]) return nil;
    for (VNBarcodeObservation *code in self.barcodeRequest.results) {
        if (code.payloadStringValue.length) return code.payloadStringValue;
    }
    return nil;
}
- (void)captureOutput:(AVCaptureOutput *)output didOutputSampleBuffer:(CMSampleBufferRef)sample
    fromConnection:(AVCaptureConnection *)connection {
    NSTimeInterval now = NSProcessInfo.processInfo.systemUptime;
    if (self.finished || now - self.lastScan < 0.20) return;
    CVPixelBufferRef pixels = CMSampleBufferGetImageBuffer(sample);
    if (!pixels) return;
    self.lastScan = now;
    NSString *value = [self readQR:[[VNImageRequestHandler alloc] initWithCVPixelBuffer:pixels options:@{}]];
    if (!value && !self.finished) {
        CIImage *inverted = [[CIImage imageWithCVPixelBuffer:pixels] imageByApplyingFilter:@"CIColorInvert"];
        value = [self readQR:[[VNImageRequestHandler alloc] initWithCIImage:inverted options:@{}]];
    }
    if (value) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.finished) return;
            self.invite = value;
            [self close];
        });
    }
}
- (void)updateOrientationForPhoto:(BOOL)photo {
    UIWindow *window = self.view.window;
    if (!window || self.finished || !self.session.isRunning) return;
    AVCaptureConnection *connection = photo ? [self.output connectionWithMediaType:AVMediaTypeVideo]
                                           : ((AVCaptureVideoPreviewLayer *)self.view.layer).connection;
    if (@available(iOS 17.0, *)) {
        CGFloat angle = photo ? self.rotation.videoRotationAngleForHorizonLevelCapture
                              : self.rotation.videoRotationAngleForHorizonLevelPreview;
        if (self.rotation && [connection isVideoRotationAngleSupported:angle]) {
            connection.videoRotationAngle = angle;
            return;
        }
    }
    UIInterfaceOrientation scene = window.windowScene ? window.windowScene.interfaceOrientation
                                                      : UIApplication.sharedApplication.statusBarOrientation;
    if (scene == UIInterfaceOrientationUnknown) return;
    if (connection.isVideoOrientationSupported) connection.videoOrientation = cameraOrientation(scene);
}
- (void)observeValueForKeyPath:(NSString *)key ofObject:(id)object change:(NSDictionary *)change context:(void *)context {
    if (context == CUPreviewRotation) {
        dispatch_async(dispatch_get_main_queue(), ^{ [self updateOrientationForPhoto:NO]; });
        return;
    }
    [super observeValueForKeyPath:key ofObject:object change:change context:context];
}
- (void)viewDidLayoutSubviews {
    [super viewDidLayoutSubviews];
    [self updateOrientationForPhoto:NO];
}
- (void)viewWillTransitionToSize:(CGSize)size withTransitionCoordinator:(id<UIViewControllerTransitionCoordinator>)coordinator {
    [super viewWillTransitionToSize:size withTransitionCoordinator:coordinator];
    [coordinator animateAlongsideTransition:nil completion:^(id<UIViewControllerTransitionCoordinatorContext> context) {
        [self updateOrientationForPhoto:NO];
    }];
}
- (void)takeFrame {
    if (self.finished || !self.shutter.enabled) return;
    self.shutter.enabled = NO;
    [self updateOrientationForPhoto:YES];
    AVCapturePhotoSettings *settings = [AVCapturePhotoSettings photoSettings];
    settings.flashMode = AVCaptureFlashModeOff;
    settings.photoQualityPrioritization = AVCapturePhotoQualityPrioritizationSpeed;
    [self.output capturePhotoWithSettings:settings delegate:self];
}
- (void)captureOutput:(AVCapturePhotoOutput *)output didFinishProcessingPhoto:(AVCapturePhoto *)photo error:(NSError *)error {
    NSData *data = error ? nil : photo.fileDataRepresentation;
    UIImage *image = data ? [UIImage imageWithData:data] : nil;
    dispatch_async(dispatch_get_main_queue(), ^{
        if (self.finished) return;
        self.capturedImage = image;
        if (!image) self.failure = @"The photo was unavailable. Open the camera to try again.";
        [self close];
    });
}
- (void)captureOutput:(AVCapturePhotoOutput *)output didFinishCaptureForResolvedSettings:(AVCaptureResolvedPhotoSettings *)settings error:(NSError *)error {
    if (error) [self sessionInterrupted:nil];
}
- (void)viewDidDisappear:(BOOL)animated {
    [super viewDidDisappear:animated];
    if (!self.view.window) [self close];
}
- (void)close {
    if (self.finished) return;
    self.finished = YES;
    if (@available(iOS 17.0, *)) {
        [self.rotation removeObserver:self forKeyPath:@"videoRotationAngleForHorizonLevelPreview" context:CUPreviewRotation];
        self.rotation = nil;
    }
    [NSNotificationCenter.defaultCenter removeObserver:self];
    if (self.cameraQueue) dispatch_async(self.cameraQueue, ^{ [self.session stopRunning]; });
    if (self.presentingViewController && !self.isBeingDismissed)
        [self dismissViewControllerAnimated:NO completion:nil];
}
@end
