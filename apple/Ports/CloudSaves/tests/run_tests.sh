#!/bin/sh
# Compile-checks CloudSaves for iOS device and Simulator, checks its headers
# from C and C++, and runs the snapshot host test on macOS.
# With a booted Simulator's UDID, also runs the quiet-sync test there: two
# devices sharing one simulated iCloud.
# Usage: CloudSaves/tests/run_tests.sh <output dir> [Simulator UDID]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
ports=$(cd "$here/../.." && pwd)
core=$(cd "$ports/../../ports" && pwd)   # the platform-neutral C core
out=${1:?usage: run_tests.sh <output dir> [Simulator UDID]}
mkdir -p "$out"
inc="-I$core/Common/include -I$ports/CloudSaves/include"
warn="-Wall -Wextra -Werror"
for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ "$sdk" = iphonesimulator ] && target=$target-simulator
    for src in "$ports"/CloudSaves/src/*.m "$ports"/CloudSaves/src/*.c; do
        xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warn -Wunguarded-availability $inc \
            -c "$src" -o "$out/$(basename "$src").$sdk.o"
    done
done
printf '#include "CUCloudSaves.h"\n#include "CUSaveSnapshot.h"\nstatic CUSaveSyncState cu_probe_state;\nint cu_probe(void) { return cu_save_choose(0, 0, 0, 0) + cu_save_offer(0, 0, 0, 0, 0) + (int)cu_save_step(cu_probe_state); }\n' > "$out/probe.c"
cp "$out/probe.c" "$out/probe.cpp"
xcrun -sdk iphoneos clang -std=c11 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.c" -o "$out/probe.c.o"
xcrun -sdk iphoneos clang++ -std=c++17 -target arm64-apple-ios16.0 $warn -Wpedantic $inc -c "$out/probe.cpp" -o "$out/probe.cpp.o"
xcrun clang -fobjc-arc -fmodules $warn -fsanitize=address,undefined $inc \
    "$here/test_save_snapshot.m" "$ports/CloudSaves/src/CUSaveSnapshot.m" "$ports/CloudSaves/src/cu_save_choose.c" \
    -framework Foundation -o "$out/test_save_snapshot"
"$out/test_save_snapshot"
xcrun -sdk iphonesimulator clang -fobjc-arc -fmodules -target arm64-apple-ios16.0-simulator $warn $inc \
    "$here/test_quiet_sync.m" "$ports"/CloudSaves/src/*.m "$ports/CloudSaves/src/cu_save_choose.c" \
    -framework CloudKit -framework UIKit -framework QuartzCore -o "$out/test_quiet_sync"
if [ -n "${2:-}" ]; then xcrun simctl spawn "$2" "$out/test_quiet_sync"; else echo "quiet sync: built, not run (no Simulator given)"; fi
echo "cloud saves: all checks passed"
