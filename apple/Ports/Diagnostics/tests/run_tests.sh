#!/bin/sh
# Diagnostics module checks (macOS host with Xcode):
#   - device and Simulator compiles of every source, -Wall -Wextra -Werror
#   - public headers from C, C++, Objective-C and Objective-C++ translation units
#   - host tests of the C core and the Foundation layer, with ASan and UBSan
#   - the NOLF2 adoption shim from Diagnostics.md: device/Simulator compile and a host run
# Usage: apple/Ports/Diagnostics/tests/run_tests.sh [scratch directory]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
module=$(dirname "$here")
ports=$(dirname "$module")
scratch=${1:-$(mktemp -d "${TMPDIR:-/tmp}/cu-diagnostics.XXXXXX")}
mkdir -p "$scratch"
includes="-I $ports/Common/include -I $module/include"
warnings="-Wall -Wextra -Werror"

for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ "$sdk" = iphonesimulator ] && target=arm64-apple-ios16.0-simulator
    for source in "$module"/src/*.c "$module"/src/*.m; do
        xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warnings $includes \
            -c "$source" -o "$scratch/$(basename "$source").$sdk.o"
    done
    xcrun -sdk "$sdk" clang++ -std=c++17 -fobjc-arc -fmodules -fcxx-modules -target "$target" $warnings $includes \
        -c "$here/nolf2_adoption_example.mm" -o "$scratch/nolf2_adoption_example.$sdk.o"
    printf '#include "CUDiagnostics.h"\n#include "CUDiagnosticsSession.h"\nint main(void) { return CUDiagIsRunning(); }\n' > "$scratch/headers.c"
    cp "$scratch/headers.c" "$scratch/headers.cpp"
    cp "$scratch/headers.c" "$scratch/headers.m"
    cp "$scratch/headers.c" "$scratch/headers.mm"
    xcrun -sdk "$sdk" clang -target "$target" $warnings $includes -c "$scratch/headers.c" -o "$scratch/h.c.o"
    xcrun -sdk "$sdk" clang++ -std=c++17 -target "$target" $warnings $includes -c "$scratch/headers.cpp" -o "$scratch/h.cpp.o"
    xcrun -sdk "$sdk" clang -fobjc-arc -fmodules -target "$target" $warnings $includes -c "$scratch/headers.m" -o "$scratch/h.m.o"
    xcrun -sdk "$sdk" clang++ -fobjc-arc -fmodules -fcxx-modules -target "$target" $warnings $includes -c "$scratch/headers.mm" -o "$scratch/h.mm.o"
    echo "$sdk: sources, headers and the NOLF2 shim compile"
done

sanitize="-fsanitize=address,undefined -fno-sanitize-recover=undefined -g"
# Host runs keep Library/ and the export folder inside the scratch directory.
export CFFIXED_USER_HOME="$scratch/home" TMPDIR="$scratch/tmp/"
mkdir -p "$CFFIXED_USER_HOME" "$TMPDIR"
xcrun clang $warnings $sanitize $includes "$module/src/CUDiagnostics.c" "$here/test_diagnostics_core.c" -o "$scratch/core"
rm -rf "$scratch/core-run" && mkdir "$scratch/core-run" && "$scratch/core" "$scratch/core-run"
xcrun clang -fobjc-arc -fmodules $warnings $sanitize $includes "$module/src/CUDiagnostics.c" \
    "$module/src/CUDiagnosticsSession.m" "$here/test_diagnostics_session.m" -framework Foundation -o "$scratch/session"
rm -rf "$scratch/session-run" && mkdir "$scratch/session-run" && "$scratch/session" "$scratch/session-run"
xcrun clang $warnings $sanitize $includes -c "$module/src/CUDiagnostics.c" -o "$scratch/core.host.o"
xcrun clang -fobjc-arc -fmodules $warnings $sanitize $includes -c "$module/src/CUDiagnosticsSession.m" -o "$scratch/session.host.o"
xcrun clang++ -std=c++17 -fobjc-arc -fmodules -fcxx-modules -DCU_DIAGNOSTICS_SHIM_MAIN $warnings $sanitize $includes \
    -c "$here/nolf2_adoption_example.mm" -o "$scratch/shim.host.o"
xcrun clang++ $sanitize "$scratch/core.host.o" "$scratch/session.host.o" "$scratch/shim.host.o" -framework Foundation -o "$scratch/shim"
"$scratch/shim" "$CFFIXED_USER_HOME"
echo "diagnostics: all checks passed ($scratch)"
