// AUSpatialMixer around a stereo mix (CUSpatialStereo.h).
#import "CUSpatialStereo.h"
#import "CUSpatialAudio.h"

#import <AudioToolbox/AudioToolbox.h>
#import <Foundation/Foundation.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

enum { CUDefaultMaximumFrames = 4096 };
static const double CUFadeSeconds = 0.020;

struct CUSpatialStereo {
    AudioUnit mixer;
    double sampleRate;
    uint32_t maximumFrames;
    bool headTracks;
    _Atomic bool active;
    float gain, fadeStep;       // audio thread: 0 dry … 1 spatial
    Float64 sampleTime;
    float *dryLeft, *dryRight, *wetLeft, *wetRight;
    uint32_t pending;           // frames the input callback hands out
    void *observers[2];         // retained NSNotificationCenter tokens (iOS)
};

static OSStatus CUSpatialStereoInput(void *context, AudioUnitRenderActionFlags *flags, const AudioTimeStamp *time,
                                     UInt32 bus, UInt32 frames, AudioBufferList *data) {
    (void)flags, (void)time, (void)bus;
    CUSpatialStereo *renderer = context;
    if (frames > renderer->pending || data->mNumberBuffers < 2) return kAudioUnitErr_TooManyFramesToProcess;
    const float *source[2] = {renderer->dryLeft, renderer->dryRight};
    for (UInt32 channel = 0; channel < 2; ++channel) {
        if (data->mBuffers[channel].mData)
            memcpy(data->mBuffers[channel].mData, source[channel], frames * sizeof(float));
        else
            data->mBuffers[channel].mData = (void *)source[channel];
        data->mBuffers[channel].mDataByteSize = frames * (UInt32)sizeof(float);
    }
    return noErr;
}

static OSStatus CUSet(AudioUnit unit, AudioUnitPropertyID property, AudioUnitScope scope, const void *value, UInt32 size) {
    return AudioUnitSetProperty(unit, property, scope, 0, value, size);
}

static OSStatus CUSetUInt32(AudioUnit unit, AudioUnitPropertyID property, AudioUnitScope scope, UInt32 value) {
    return CUSet(unit, property, scope, &value, sizeof value);
}

static AudioUnit CUSpatialMixerCreate(double sampleRate, uint32_t maximumFrames, bool headTracking, bool *headTracks,
                                      void *context) {
    AudioComponentDescription description = {kAudioUnitType_Mixer, kAudioUnitSubType_SpatialMixer,
                                             kAudioUnitManufacturer_Apple, 0, 0};
    AudioComponent component = AudioComponentFindNext(NULL, &description);
    AudioUnit mixer = NULL;
    if (!component || AudioComponentInstanceNew(component, &mixer) != noErr) return NULL;
    // Two separate float channels in and out, the stereo layout on both sides.
    AudioStreamBasicDescription format = {
        sampleRate, kAudioFormatLinearPCM, kAudioFormatFlagsNativeFloatPacked | kAudioFormatFlagIsNonInterleaved,
        sizeof(float), 1, sizeof(float), 2, 32, 0};
    AudioChannelLayout stereo = {kAudioChannelLayoutTag_Stereo, 0, 0, {{0}}};
    AURenderCallbackStruct input = {CUSpatialStereoInput, context};
    OSStatus status = CUSetUInt32(mixer, kAudioUnitProperty_ElementCount, kAudioUnitScope_Input, 1);
    if (!status) status = CUSet(mixer, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input, &format, sizeof format);
    if (!status) status = CUSet(mixer, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Output, &format, sizeof format);
    if (!status) status = CUSet(mixer, kAudioUnitProperty_AudioChannelLayout, kAudioUnitScope_Input, &stereo, sizeof stereo);
    if (!status) status = CUSet(mixer, kAudioUnitProperty_AudioChannelLayout, kAudioUnitScope_Output, &stereo, sizeof stereo);
    if (!status) status = CUSetUInt32(mixer, kAudioUnitProperty_SpatialMixerSourceMode, kAudioUnitScope_Input,
                                      kSpatialMixerSourceMode_AmbienceBed);
    if (!status) status = CUSetUInt32(mixer, kAudioUnitProperty_SpatializationAlgorithm, kAudioUnitScope_Input,
                                      kSpatializationAlgorithm_UseOutputType);
    if (!status) status = CUSetUInt32(mixer, kAudioUnitProperty_SpatialMixerOutputType, kAudioUnitScope_Global,
                                      kSpatialMixerOutputType_Headphones);
    if (!status) status = CUSetUInt32(mixer, kAudioUnitProperty_MaximumFramesPerSlice, kAudioUnitScope_Global,
                                      maximumFrames);
    if (!status) status = CUSet(mixer, kAudioUnitProperty_SetRenderCallback, kAudioUnitScope_Input, &input, sizeof input);
    if (status) {
        AudioComponentInstanceDispose(mixer);
        return NULL;
    }
    // Optional: the personal profile when the system offers it, head tracking when asked.
    if (__builtin_available(iOS 18.0, macOS 13.0, tvOS 18.0, *))
        CUSetUInt32(mixer, kAudioUnitProperty_SpatialMixerPersonalizedHRTFMode, kAudioUnitScope_Global,
                    kSpatialMixerPersonalizedHRTFMode_Auto);
    *headTracks = false;
    if (headTracking) {
        if (__builtin_available(iOS 18.0, macOS 12.3, tvOS 18.0, *))
            *headTracks = CUSetUInt32(mixer, kAudioUnitProperty_SpatialMixerEnableHeadTracking,
                                      kAudioUnitScope_Global, 1) == noErr;
    }
    if (AudioUnitInitialize(mixer) != noErr) {
        AudioComponentInstanceDispose(mixer);
        return NULL;
    }
    return mixer;
}

CUSpatialStereo *CUSpatialStereoCreate(double sampleRate, uint32_t maximumFrames, bool headTracking) {
    if (!(sampleRate >= 8000 && sampleRate <= 384000)) return NULL;
    if (!maximumFrames) maximumFrames = CUDefaultMaximumFrames;
    CUSpatialStereo *renderer = calloc(1, sizeof *renderer);
    float *buffers = renderer ? calloc(4 * (size_t)maximumFrames, sizeof(float)) : NULL;
    if (!buffers) {
        free(renderer);
        return NULL;
    }
    renderer->sampleRate = sampleRate;
    renderer->maximumFrames = maximumFrames;
    renderer->fadeStep = (float)(1.0 / (CUFadeSeconds * sampleRate));
    renderer->dryLeft = buffers;
    renderer->dryRight = buffers + maximumFrames;
    renderer->wetLeft = buffers + 2 * (size_t)maximumFrames;
    renderer->wetRight = buffers + 3 * (size_t)maximumFrames;
    atomic_init(&renderer->active, false);
    renderer->mixer = CUSpatialMixerCreate(sampleRate, maximumFrames, headTracking, &renderer->headTracks, renderer);
    if (!renderer->mixer) {
        free(buffers);
        free(renderer);
        return NULL;
    }
    return renderer;
}

void CUSpatialStereoDestroy(CUSpatialStereo *renderer) {
    if (!renderer) return;
    for (int i = 0; i < 2; ++i)
        if (renderer->observers[i]) {
            id observer = (__bridge_transfer id)renderer->observers[i];
            [NSNotificationCenter.defaultCenter removeObserver:observer];
        }
    AudioUnitUninitialize(renderer->mixer);
    AudioComponentInstanceDispose(renderer->mixer);
    free(renderer->dryLeft);
    free(renderer);
}

void CUSpatialStereoSetActive(CUSpatialStereo *renderer, bool active) {
    atomic_store_explicit(&renderer->active, active, memory_order_relaxed);
}

bool CUSpatialStereoIsActive(const CUSpatialStereo *renderer) {
    return atomic_load_explicit(&((CUSpatialStereo *)renderer)->active, memory_order_relaxed);
}

bool CUSpatialStereoHeadTracks(const CUSpatialStereo *renderer) { return renderer->headTracks; }
double CUSpatialStereoSampleRate(const CUSpatialStereo *renderer) { return renderer->sampleRate; }

// Renders dryLeft/dryRight (`frames` ≤ maximumFrames) into wetLeft/wetRight and
// blends them back into dry by the fade gain. Returns false when the slice
// stays untouched (inactive and fully faded out).
static bool CUSpatialStereoRender(CUSpatialStereo *renderer, uint32_t frames) {
    const bool active = atomic_load_explicit(&renderer->active, memory_order_relaxed);
    if (!active && renderer->gain <= 0) return false;
    AudioBufferList *output = (AudioBufferList *)&(struct { UInt32 count; AudioBuffer buffers[2]; }){
        2, {{1, frames * (UInt32)sizeof(float), renderer->wetLeft}, {1, frames * (UInt32)sizeof(float), renderer->wetRight}}};
    AudioTimeStamp time = {0};
    time.mSampleTime = renderer->sampleTime;
    time.mFlags = kAudioTimeStampSampleTimeValid;
    AudioUnitRenderActionFlags flags = 0;
    renderer->pending = frames;
    OSStatus status = AudioUnitRender(renderer->mixer, &flags, &time, 0, frames, output);
    renderer->pending = 0;
    renderer->sampleTime += frames;
    const float *wetLeft = output->mBuffers[0].mData, *wetRight = output->mBuffers[1].mData;
    if (status != noErr || !wetLeft || !wetRight) wetLeft = renderer->dryLeft, wetRight = renderer->dryRight;
    const float target = active ? 1.0f : 0.0f, step = renderer->fadeStep;
    float gain = renderer->gain;
    for (uint32_t i = 0; i < frames; ++i) {
        if (gain < target) gain = gain + step < target ? gain + step : target;
        else if (gain > target) gain = gain - step > target ? gain - step : target;
        renderer->dryLeft[i] += gain * (wetLeft[i] - renderer->dryLeft[i]);
        renderer->dryRight[i] += gain * (wetRight[i] - renderer->dryRight[i]);
    }
    renderer->gain = gain;
    return true;
}

void CUSpatialStereoProcessInterleaved(CUSpatialStereo *renderer, float *samples, uint32_t frames) {
    while (frames) {
        const uint32_t slice = frames < renderer->maximumFrames ? frames : renderer->maximumFrames;
        for (uint32_t i = 0; i < slice; ++i) {
            renderer->dryLeft[i] = samples[2 * i];
            renderer->dryRight[i] = samples[2 * i + 1];
        }
        if (!CUSpatialStereoRender(renderer, slice)) return;
        for (uint32_t i = 0; i < slice; ++i) {
            samples[2 * i] = renderer->dryLeft[i];
            samples[2 * i + 1] = renderer->dryRight[i];
        }
        samples += 2 * (size_t)slice;
        frames -= slice;
    }
}

void CUSpatialStereoProcessPlanar(CUSpatialStereo *renderer, float *left, float *right, uint32_t frames) {
    while (frames) {
        const uint32_t slice = frames < renderer->maximumFrames ? frames : renderer->maximumFrames;
        memcpy(renderer->dryLeft, left, slice * sizeof(float));
        memcpy(renderer->dryRight, right, slice * sizeof(float));
        if (!CUSpatialStereoRender(renderer, slice)) return;
        memcpy(left, renderer->dryLeft, slice * sizeof(float));
        memcpy(right, renderer->dryRight, slice * sizeof(float));
        left += slice;
        right += slice;
        frames -= slice;
    }
}

static int16_t CUSample16(float value) {
    const float scaled = value * 32768.0f;
    return scaled >= 32767.0f ? 32767 : scaled <= -32768.0f ? -32768 : (int16_t)scaled;
}

void CUSpatialStereoProcessInt16(CUSpatialStereo *renderer, int16_t *samples, uint32_t frames) {
    while (frames) {
        const uint32_t slice = frames < renderer->maximumFrames ? frames : renderer->maximumFrames;
        for (uint32_t i = 0; i < slice; ++i) {
            renderer->dryLeft[i] = samples[2 * i] / 32768.0f;
            renderer->dryRight[i] = samples[2 * i + 1] / 32768.0f;
        }
        if (!CUSpatialStereoRender(renderer, slice)) return;
        for (uint32_t i = 0; i < slice; ++i) {
            samples[2 * i] = CUSample16(renderer->dryLeft[i]);
            samples[2 * i + 1] = CUSample16(renderer->dryRight[i]);
        }
        samples += 2 * (size_t)slice;
        frames -= slice;
    }
}

void CUSpatialStereoFollowSession(CUSpatialStereo *renderer) {
#if TARGET_OS_IPHONE
    if (renderer->observers[0]) return;
    void (^update)(NSNotification *) = ^(NSNotification *note) {
        (void)note;
        CUSpatialStereoSetActive(renderer, CUSpatialAudioCurrentMode() == CUSpatialAudioModeApp &&
                                               CUSpatialAudioEnabled() && CUSpatialAudioRouteIsHeadphones());
    };
    update(nil);
    NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
    renderer->observers[0] = (__bridge_retained void *)[center addObserverForName:AVAudioSessionRouteChangeNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:update];
    renderer->observers[1] = (__bridge_retained void *)[center addObserverForName:CUSpatialAudioDidChangeNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:update];
#else
    (void)renderer;
#endif
}
