#!/bin/sh
# Audio module checks (macOS host with Xcode):
#   - device and Simulator compiles of the sources, -Wall -Wextra -Werror
#   - the public header from C, C++, Objective-C and Objective-C++
#   - host tests of the renderer (the real AUSpatialMixer, offline) and of
#     LaunchMenu's CUSpatialAudio.h settings, with ASan and UBSan
# Usage: apple/Ports/Audio/tests/run_tests.sh [scratch directory]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
module=$(dirname "$here")
ports=$(dirname "$module")
core=$(cd "$ports/../../ports" && pwd)   # the platform-neutral C core
scratch=${1:-$(mktemp -d "${TMPDIR:-/tmp}/cu-audio.XXXXXX")}
mkdir -p "$scratch"
includes="-I $core/Common/include -I $ports/LaunchMenu/include -I $module/include"
warnings="-Wall -Wextra -Werror"

for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ "$sdk" = iphonesimulator ] && target=arm64-apple-ios16.0-simulator
    for source in "$module"/src/*.m; do
        xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warnings -Wunguarded-availability $includes \
            -c "$source" -o "$scratch/$(basename "$source").$sdk.o"
    done
    printf '#include "CUSpatialStereo.h"\nint main(void) { CUSpatialStereoDestroy(CUSpatialStereoCreate(48000, 0, false)); return 0; }\n' > "$scratch/headers.c"
    printf '#include "CUSpatialStereo.h"\n#include "CUSpatialAudio.h"\nint main(void) { return CUSpatialAudioCurrentMode() == CUSpatialAudioModeApp && CUSpatialAudioRouteIsHeadphones(); }\n' > "$scratch/headers.m"
    cp "$scratch/headers.c" "$scratch/headers.cpp"
    cp "$scratch/headers.m" "$scratch/headers.mm"
    xcrun -sdk "$sdk" clang -std=c11 -target "$target" $warnings -Wpedantic $includes -c "$scratch/headers.c" -o "$scratch/h.c.o"
    xcrun -sdk "$sdk" clang++ -std=c++17 -target "$target" $warnings -Wpedantic $includes -c "$scratch/headers.cpp" -o "$scratch/h.cpp.o"
    xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warnings -Wunguarded-availability $includes \
        -c "$scratch/headers.m" -o "$scratch/h.m.o"
    xcrun -sdk "$sdk" clang++ -std=c++17 -fobjc-arc -fmodules -fcxx-modules -target "$target" $warnings $includes \
        -c "$scratch/headers.mm" -o "$scratch/h.mm.o"
    xcrun -sdk "$sdk" clang -fobjc-arc -target "$target" "$scratch/CUSpatialStereo.m.$sdk.o" "$scratch/h.m.o" \
        -framework Foundation -framework AudioToolbox -framework AVFAudio -o "$scratch/link.$sdk"
    echo "$sdk: sources and headers compile and link"
done

sanitize="-fsanitize=address,undefined -fno-sanitize-recover=undefined -g"
export CFFIXED_USER_HOME="$scratch/home"
mkdir -p "$CFFIXED_USER_HOME"
xcrun clang -fobjc-arc -fmodules $warnings $sanitize $includes "$module/src/CUSpatialStereo.m" \
    "$here/test_spatial_stereo.m" -framework Foundation -framework AudioToolbox -o "$scratch/spatial"
"$scratch/spatial"
echo "audio: all checks passed ($scratch)"
