@import UIKit;
@import AVFoundation;
@import QuartzCore;
#import <VLCKit/VLCKit.h>
#import <vlc/vlc.h>

@interface VLCMediaPlayer (CUPlayerClock)
- (libvlc_media_player_t *)libVLCMediaPlayer;
@end

@interface CULocalVideoView : UIView
+ (NSData *)audioEnvelopeAtPath:(NSString *)path rate:(int)rate limit:(int)limit;
+ (double)probePath:(NSString *)path xvid:(BOOL)xvid;
- (instancetype)initWithPath:(NSString *)path xvid:(BOOL)xvid;
- (instancetype)initWithPath:(NSString *)path xvid:(BOOL)xvid fillHeight:(BOOL)fillHeight;
- (void)runVideo:(BOOL)run;
- (void)seekToMilliseconds:(int64_t)time;
- (int64_t)timeMilliseconds;
- (double)durationSeconds;
- (NSInteger)pictureStatus;
- (void)close;
@end

static void CUApplyAVIOptions(VLCMedia *media, BOOL xvid) {
    if (!xvid) return;
    [media addOption:@":demux=avformat,avi"];
    [media addOption:@":avformat-format=avi"];
}

static void CUVideoParsed(void *opaque, libvlc_parser_task *task, libvlc_parser_status_t status) {
    dispatch_semaphore_signal((__bridge dispatch_semaphore_t)opaque);
}

@implementation CULocalVideoView {
    VLCMediaPlayer *_player;
    BOOL _started;
    BOOL _presented;
}

+ (NSData *)audioEnvelopeAtPath:(NSString *)path rate:(int)rate limit:(int)limit {
    @autoreleasepool {
        AVURLAsset *asset = [AVURLAsset URLAssetWithURL:[NSURL fileURLWithPath:path] options:nil];
        AVAssetTrack *track = [[asset tracksWithMediaType:AVMediaTypeAudio] firstObject];
        if (!track) return nil;
        AVAssetReader *reader = [AVAssetReader assetReaderWithAsset:asset error:NULL];
        AVAssetReaderTrackOutput *output = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:track
            outputSettings:@{AVFormatIDKey: @(kAudioFormatLinearPCM), AVLinearPCMBitDepthKey: @16,
                             AVLinearPCMIsFloatKey: @NO, AVLinearPCMIsBigEndianKey: @NO,
                             AVLinearPCMIsNonInterleaved: @NO}];
        if (![reader canAddOutput:output]) return nil;
        output.alwaysCopiesSampleData = NO;
        [reader addOutput:output];
        if (![reader startReading]) return nil;
        NSUInteger bins = rate * limit;
        NSMutableData *sumData = [NSMutableData dataWithLength:bins * sizeof(float)];
        NSMutableData *countData = [NSMutableData dataWithLength:bins * sizeof(uint32_t)];
        float *sum = sumData.mutableBytes;
        uint32_t *count = countData.mutableBytes;
        NSUInteger last = 0;
        double deadline = CACurrentMediaTime() + 18.;
        while (CACurrentMediaTime() < deadline) {
            CMSampleBufferRef buffer = [output copyNextSampleBuffer];
            if (!buffer) break;
            double time = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(buffer));
            if (time >= limit) {
                CFRelease(buffer);
                break;
            }
            CMBlockBufferRef data = CMSampleBufferGetDataBuffer(buffer);
            const AudioStreamBasicDescription *format =
                CMAudioFormatDescriptionGetStreamBasicDescription(CMSampleBufferGetFormatDescription(buffer));
            char *bytes = NULL;
            size_t length = 0;
            if (isfinite(time) && data && format && format->mBytesPerFrame >= sizeof(int16_t)
                    && format->mChannelsPerFrame && format->mSampleRate > 0
                    && CMBlockBufferGetDataPointer(data, 0, NULL, &length, &bytes) == noErr) {
                size_t frames = length / format->mBytesPerFrame;
                for (size_t frame = 0; frame < frames; frame += 4) {
                    double bin = floor((time + frame / format->mSampleRate) * rate);
                    if (bin < 0 || bin >= bins) continue;
                    NSUInteger index = (NSUInteger)bin;
                    const int16_t *samples = (const int16_t *)(bytes + frame * format->mBytesPerFrame);
                    for (NSUInteger channel = 0; channel < format->mChannelsPerFrame; channel++) {
                        float value = samples[channel] / 32768.f;
                        sum[index] += value * value;
                        count[index]++;
                    }
                    last = MAX(last, index + 1);
                }
            }
            CFRelease(buffer);
        }
        [reader cancelReading];
        for (NSUInteger i = 0; i < last; i++) sum[i] = count[i] ? sqrtf(sum[i] / count[i]) : 0.f;
        sumData.length = last * sizeof(float);
        return sumData;
    }
}

+ (double)probePath:(NSString *)path xvid:(BOOL)xvid {
    @autoreleasepool {
        const char *options[] = {"--quiet", "--no-media-library"};
        libvlc_instance_t *instance = libvlc_new(2, options);
        if (!instance) return -1.;
        libvlc_media_t *media = libvlc_media_new_path(path.fileSystemRepresentation);
        if (!media) {
            libvlc_release(instance);
            return -1.;
        }
        if (xvid) {
            libvlc_media_add_option(media, ":demux=avformat,avi");
            libvlc_media_add_option(media, ":avformat-format=avi");
        }
        const struct libvlc_parser_cfg config = {.timeout = 4000000};
        const libvlc_parser_request_t request = {.media = media, .parse_flags = libvlc_media_parse};
        const struct libvlc_parser_cbs callbacks = {.on_parsed = CUVideoParsed};
        dispatch_semaphore_t complete = dispatch_semaphore_create(0);
        libvlc_parser_t *parser = libvlc_parser_new(instance, &config);
        libvlc_parser_task *task = parser ?
            libvlc_parser_task_new_parse(parser, &request, &callbacks, (__bridge void *)complete) : NULL;
        if (task && libvlc_parser_submit(parser, task) == 0)
            dispatch_semaphore_wait(complete, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC));
        if (parser) libvlc_parser_destroy(parser);
        if (task) libvlc_parser_task_release(task);
        libvlc_media_tracklist_t *tracks = libvlc_media_get_tracklist(media, libvlc_track_video);
        double duration = -1.;
        if (tracks) {
            if (libvlc_media_tracklist_count(tracks)) duration = MAX(0., libvlc_media_get_duration(media) / 1000000.);
            libvlc_media_tracklist_delete(tracks);
        }
        libvlc_media_release(media);
        libvlc_release(instance);
        return duration;
    }
}

- (instancetype)initWithPath:(NSString *)path xvid:(BOOL)xvid {
    return [self initWithPath:path xvid:xvid fillHeight:NO];
}

- (instancetype)initWithPath:(NSString *)path xvid:(BOOL)xvid fillHeight:(BOOL)fillHeight {
    if (!(self = [super initWithFrame:CGRectZero])) return nil;
    self.backgroundColor = UIColor.blackColor;
    self.userInteractionEnabled = NO;
    self.accessibilityElementsHidden = YES;
    self.clipsToBounds = YES;
    self.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    _player = [[VLCMediaPlayer alloc] initWithOptions:@[@"--quiet", @"--no-audio", @"--no-spu",
                                                        @"--no-video-title-show", @"--file-caching=150"]];
    VLCMedia *media = [VLCMedia mediaWithPath:path];
    if (!_player || !media) return nil;
    [media addOption:@":no-audio"];
    [media addOption:@":no-spu"];
    CUApplyAVIOptions(media, xvid);
    _player.drawable = self;
    _player.videoFitMode = fillHeight ? VLCVideoFitHeight : VLCVideoFitSmaller;
    _player.media = media;
    return self;
}

- (void)runVideo:(BOOL)run {
    if (run) {
        _started = YES;
        [_player play];
    } else if (_started) {
        [_player pause];
    }
}
- (void)seekToMilliseconds:(int64_t)time {
    if (_player.isSeekable) libvlc_media_player_set_time([_player libVLCMediaPlayer], time * 1000, false);
}
- (int64_t)timeMilliseconds {
    libvlc_media_player_t *player = [_player libVLCMediaPlayer];
    return player ? libvlc_media_player_get_time(player) / 1000 : -1;
}
- (double)durationSeconds {
    libvlc_media_player_t *player = [_player libVLCMediaPlayer];
    return player ? libvlc_media_player_get_length(player) / 1000000. : -1.;
}
- (NSInteger)pictureStatus {
    if (!_started) return 0;
    if (_player.state == VLCMediaPlayerStateError) return -1;
    if (_presented && (_player.state == VLCMediaPlayerStateStopping || _player.state == VLCMediaPlayerStateStopped)) return 2;
    if (_player.hasVideoOut) _presented = YES;
    return _player.hasVideoOut ? 1 : 0;
}
- (void)close {
    VLCMediaPlayer *player = _player;
    _player = nil;
    [player stop];
    player.drawable = nil;
    [self removeFromSuperview];
}
@end
