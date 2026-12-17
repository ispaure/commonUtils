// Copyright (c) 2026 Marc-Andre Voyer (marcandre.voyer@gmail.com)
// SPDX-License-Identifier: MIT

#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>

static BOOL CommonUtilsUsesUIKitImageView = NO;

// A UIView with the still-image interface needed by the reader and Toga.
@interface CommonUtilsRasterView : UIView
@property(nonatomic, strong) UIImage *image;
+ (void)setUsesUIKitImageView:(BOOL)enabled;
@end

@implementation CommonUtilsRasterView

+ (void)setUsesUIKitImageView:(BOOL)enabled {
    CommonUtilsUsesUIKitImageView = enabled;
}

- (instancetype)init {
    return [self initWithFrame:CGRectZero];
}

- (instancetype)initWithFrame:(CGRect)frame {
    self = [super initWithFrame:frame];
    if (self) self.userInteractionEnabled = NO;
    return self;
}

- (void)setContentMode:(UIViewContentMode)mode {
    [super setContentMode:mode];
    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    self.layer.contentsGravity = mode == UIViewContentModeScaleAspectFit ? kCAGravityResizeAspect :
                                 mode == UIViewContentModeScaleAspectFill ? kCAGravityResizeAspectFill : kCAGravityResize;
    [CATransaction commit];
}

- (void)setImage:(UIImage *)image {
    if (image == _image) return;
    _image = image;
    UIImage *bitmap = image;
    if (image && (!image.CGImage || image.imageOrientation != UIImageOrientationUp ||
                  image.renderingMode == UIImageRenderingModeAlwaysTemplate)) {
        UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
        format.scale = image.scale;
        UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:image.size format:format];
        bitmap = [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
            UIImage *drawn = image.renderingMode == UIImageRenderingModeAlwaysTemplate ?
                [image imageWithTintColor:self.tintColor renderingMode:UIImageRenderingModeAlwaysOriginal] : image;
            [drawn drawInRect:(CGRect){CGPointZero, image.size}];
        }];
    }
    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    self.layer.contentsScale = bitmap ? bitmap.scale : 1;
    self.layer.contents = (__bridge id)bitmap.CGImage;
    [CATransaction commit];
}

@end

@protocol CommonUtilsRasterPicture <NSObject>
@property(nonatomic, strong) UIImage *image;
@end

static UIView<CommonUtilsRasterPicture> *CommonUtilsMakeRasterPicture(void) {
    Class viewClass = CommonUtilsUsesUIKitImageView ? UIImageView.class : CommonUtilsRasterView.class;
    return [[viewClass alloc] initWithFrame:CGRectZero];
}
