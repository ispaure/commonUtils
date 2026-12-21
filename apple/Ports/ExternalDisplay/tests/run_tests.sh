#!/bin/sh
# Compile-checks ExternalDisplay for iOS device and Simulator, checks its
# headers from C and C++, and runs the geometry host test on macOS.
# Usage: ExternalDisplay/tests/run_tests.sh <output dir>
set -eu
here=$(cd "$(dirname "$0")" && pwd)
ports=$(cd "$here/../.." && pwd)
core=$(cd "$ports/../../ports" && pwd)   # the platform-neutral C core
out=${1:?usage: run_tests.sh <output dir>}
mkdir -p "$out"
inc="-I$core/Common/include -I$core/ExternalDisplay/include -I$ports/ExternalDisplay/include"
warn="-Wall -Wextra -Werror"
for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ "$sdk" = iphonesimulator ] && target=$target-simulator
    xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warn -Wunguarded-availability $inc \
        -c "$ports/ExternalDisplay/src/CUExternalDisplay.m" -o "$out/CUExternalDisplay.$sdk.o"
done
printf '#include "CUExternalDisplay.h"\nint cu_probe(void) { return CUExternalDisplayAttached(); }\n' > "$out/probe.c"
cp "$out/probe.c" "$out/probe.cpp"
xcrun -sdk iphoneos clang -std=c11 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.c" -o "$out/probe.c.o"
xcrun -sdk iphoneos clang++ -std=c++17 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.cpp" -o "$out/probe.cpp.o"
# The geometry header needs no include path and builds for macOS engines too
# (its frame and crop math is tested with the core: ports/tests/run_tests.sh).
xcrun clang -std=c11 $warn -Wpedantic -fsanitize=address,undefined "$here/test_geometry.c" \
    -I"$ports/ExternalDisplay/include" -framework CoreGraphics -o "$out/test_geometry"
"$out/test_geometry"
echo "external display: all checks passed"
