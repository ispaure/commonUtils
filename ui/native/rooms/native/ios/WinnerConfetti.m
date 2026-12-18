// A short, noninteractive burst above the results and its transition. Compiled into the app target.
@import UIKit;
@import QuartzCore;

static UIImage *LaurelParticle(BOOL seal, UIColor *color, UIColor *highlight) {
    UIGraphicsImageRendererFormat *format = [UIGraphicsImageRendererFormat defaultFormat];
    format.scale = 2;
    UIGraphicsImageRenderer *renderer = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(18, 14) format:format];
    return [renderer imageWithActions:^(UIGraphicsImageRendererContext *context) {
        [color setFill];
        [highlight setStroke];
        if (seal) {
            [[UIBezierPath bezierPathWithOvalInRect:CGRectMake(3, .8, 12, 12)] fill];
            UIBezierPath *rim = [UIBezierPath bezierPathWithOvalInRect:CGRectMake(4.6, 2.4, 8.8, 8.8)];
            rim.lineWidth = .8;
            [rim stroke];
            UIBezierPath *stamp = [UIBezierPath bezierPath];
            [stamp moveToPoint:CGPointMake(6.4, 6.3)];
            [stamp addLineToPoint:CGPointMake(9, 4)];
            [stamp addLineToPoint:CGPointMake(11.6, 6.3)];
            [stamp addLineToPoint:CGPointMake(9, 9.5)];
            [stamp closePath];
            stamp.lineWidth = .8;
            [stamp stroke];
            return;
        }
        UIBezierPath *leaf = [UIBezierPath bezierPath];
        [leaf moveToPoint:CGPointMake(1, 11.5)];
        [leaf addCurveToPoint:CGPointMake(17, 2) controlPoint1:CGPointMake(3.4, 3.3)
                controlPoint2:CGPointMake(9.5, 5.1)];
        [leaf addCurveToPoint:CGPointMake(1, 11.5) controlPoint1:CGPointMake(14.9, 8.7)
                controlPoint2:CGPointMake(9.6, 12.4)];
        [leaf closePath];
        [leaf fill];
        UIBezierPath *vein = [UIBezierPath bezierPath];
        [vein moveToPoint:CGPointMake(.2, 12.5)];
        [vein addQuadCurveToPoint:CGPointMake(15.4, 3.8) controlPoint:CGPointMake(10.6, 8.8)];
        vein.lineWidth = .9;
        [vein stroke];
    }];
}

static UIColor *CUConfettiColor(NSString *hex) {
    unsigned value = 0;
    NSString *digits = [hex hasPrefix:@"#"] ? [hex substringFromIndex:1] : hex;
    if (digits.length != 6 || ![[NSScanner scannerWithString:digits] scanHexInt:&value]) return nil;
    return [UIColor colorWithRed:((value >> 16) & 255) / 255.0 green:((value >> 8) & 255) / 255.0
                            blue:(value & 255) / 255.0 alpha:1];
}

static NSArray<UIColor *> *CUConfettiColors(NSString *list) {
    NSMutableArray<UIColor *> *colors = [NSMutableArray array];
    for (NSString *hex in [list componentsSeparatedByString:@","]) {
        UIColor *color = CUConfettiColor([hex stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet]);
        if (color) [colors addObject:color];
    }
    return colors;
}

@interface CUWinnerConfetti : UIView
+ (instancetype)showIn:(UIWindow *)window;
// Comma-separated #RRGGBB lists for the laurel leaves and seals, and one highlight stroke colour.
+ (instancetype)showIn:(UIWindow *)window leaves:(NSString *)leaves seals:(NSString *)seals
             highlight:(NSString *)highlight;
@end

@implementation CUWinnerConfetti {
    CAEmitterLayer *_emitter;
    NSArray<UIColor *> *_leaves, *_seals;
    UIColor *_highlight;
}

+ (instancetype)showIn:(UIWindow *)window {
    return [self showIn:window leaves:@"#B87D3B,#E0B063,#F7D69C,#8F592E" seals:@"#783645,#38614D"
              highlight:@"#F7D68C"];
}

+ (instancetype)showIn:(UIWindow *)window leaves:(NSString *)leaves seals:(NSString *)seals
             highlight:(NSString *)highlight {
    if (!window || window.hidden || UIAccessibilityIsReduceMotionEnabled()) return nil;
    CUWinnerConfetti *burst = [[self alloc] initWithFrame:window.bounds];
    burst->_leaves = CUConfettiColors(leaves);
    burst->_seals = CUConfettiColors(seals);
    burst->_highlight = CUConfettiColor(highlight) ?: [UIColor colorWithRed:.97 green:.84 blue:.55 alpha:1];
    if (!burst->_leaves.count && !burst->_seals.count) return nil;
    burst.userInteractionEnabled = NO;
    burst.accessibilityElementsHidden = YES;
    burst.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    [window addSubview:burst];
    [burst start];
    return burst;
}

- (void)start {
    UIColor *gilt = _highlight;
    NSArray<UIColor *> *colors = [_leaves arrayByAddingObjectsFromArray:_seals];
    NSMutableArray<CAEmitterCell *> *cells = [NSMutableArray array];
    for (NSUInteger index = 0; index < colors.count; index++) {
        BOOL seal = index >= _leaves.count;
        UIImage *artwork = LaurelParticle(seal, colors[index], gilt);
        CAEmitterCell *chip = [CAEmitterCell emitterCell];
        chip.contents = (__bridge id)artwork.CGImage;
        chip.contentsScale = artwork.scale;
        chip.birthRate = seal ? 25 : 69;
        chip.lifetime = 2.15;
        chip.lifetimeRange = .35;
        chip.velocity = 705;
        chip.velocityRange = 250;
        chip.emissionLongitude = -M_PI_2;
        chip.emissionRange = M_PI * .37;
        chip.yAcceleration = 440;
        chip.scale = seal ? .83 : .72;
        chip.scaleRange = seal ? .19 : .38;
        chip.spin = 2.7;
        chip.spinRange = 8;
        chip.alphaSpeed = -.28;
        [cells addObject:chip];
    }
    _emitter = [CAEmitterLayer layer];
    _emitter.emitterShape = kCAEmitterLayerLine;
    _emitter.emitterCells = cells;
    [self.layer addSublayer:_emitter];
    [self layoutSubviews];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, .65 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        self->_emitter.birthRate = 0;
    });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 3.2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        [self removeFromSuperview];
    });
}

- (void)layoutSubviews {
    [super layoutSubviews];
    _emitter.frame = self.bounds;
    _emitter.emitterPosition = CGPointMake(self.bounds.size.width * .5, self.bounds.size.height);
    _emitter.emitterSize = CGSizeMake(self.bounds.size.width * .91, 1);
}
@end
