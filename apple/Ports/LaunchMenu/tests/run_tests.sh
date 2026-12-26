#!/bin/sh
# Compile-checks LaunchMenu (with the Input module it uses) for iOS device
# and Simulator, checks its headers from C and C++, and runs the layout host test.
# Usage: LaunchMenu/tests/run_tests.sh <output dir>
set -eu
here=$(cd "$(dirname "$0")" && pwd)
ports=$(cd "$here/../.." && pwd)
core=$(cd "$ports/../../ports" && pwd)   # the platform-neutral C core
out=${1:?usage: run_tests.sh <output dir>}
mkdir -p "$out"
inc="-I$core/Common/include -I$core/Input/include -I$ports/Input/include -I$ports/LaunchMenu/include"
warn="-Wall -Wextra -Werror"
for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ "$sdk" = iphonesimulator ] && target=$target-simulator
    for src in "$ports"/LaunchMenu/src/*.m "$ports"/LaunchMenu/src/*.c "$core"/Input/src/cu_menu_nav.c; do
        xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warn -Wunguarded-availability $inc \
            -c "$src" -o "$out/$(basename "$src").$sdk.o"
    done
done
printf '#include "CULauncher.h"\n#include "CULaunchLayout.h"\nint cu_probe(void) { return CUDeviceIsDuo(); }\n' > "$out/probe.c"
cp "$out/probe.c" "$out/probe.cpp"
xcrun -sdk iphoneos clang -std=c11 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.c" -o "$out/probe.c.o"
xcrun -sdk iphoneos clang++ -std=c++17 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.cpp" -o "$out/probe.cpp.o"
xcrun clang -std=c11 $warn -fsanitize=address,undefined $inc "$here/test_launch_layout.c" \
    "$ports/LaunchMenu/src/CULaunchLayout.c" -framework CoreGraphics -o "$out/test_launch_layout"
xcrun clang -fobjc-arc -fmodules $warn -fsanitize=address,undefined $inc "$here/test_power_saving.m" \
    -framework Foundation -o "$out/test_power_saving"
"$out/test_power_saving"
"$out/test_launch_layout"
xcrun clang -fobjc-arc -fmodules $warn -fsanitize=address,undefined $inc "$here/test_power_saving.m" \
    -framework Foundation -o "$out/test_power_saving"
"$out/test_power_saving"
echo "launch menu: all checks passed"
