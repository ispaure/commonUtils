#!/bin/bash
# Builds and runs the platform-neutral C core's host tests (any host with a C11
# and C++17 clang: macOS or Linux), checks every core header from C and C++, and
# compile-checks the core for Android arm64 when an NDK is found
# ($ANDROID_NDK_HOME, or the newest under $ANDROID_HOME/ndk or
# ~/Library/Android/sdk/ndk).
# Usage: ports/tests/run_tests.sh [output-dir]
set -euo pipefail
core="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:-${TMPDIR:-/tmp}/cu-ports-core-tests}"
mkdir -p "$out"
cc="${CC:-clang}"
cxx="${CXX:-clang++}"
includes=(-I "$core/Common/include" -I "$core/Input/include" -I "$core/Diagnostics/include"
    -I "$core/ExternalDisplay/include" -I "$core/Input/tests")
warnings=(-Wall -Wextra -Werror)
sanitize=(-fsanitize=address,undefined -fno-sanitize-recover=undefined -g)
status=0

run() { # name compiler args...
    local name="$1" compiler="$2"
    shift 2
    if "$compiler" "${warnings[@]}" "${includes[@]}" "$@" -o "$out/$name"; then
        "$out/$name" "$out/$name.run" || status=1
    else
        echo "FAIL build $name"
        status=1
    fi
}

run test_gyro "$cc" -std=c11 "$core/Input/tests/test_gyro.c" "$core/Input/src/cu_gyro.c" -lm
run test_menu_nav "$cc" -std=c11 "$core/Input/tests/test_menu_nav.c" "$core/Input/src/cu_menu_nav.c"
run test_touch_layout "$cc" -std=c11 "${sanitize[@]}" "$core/Input/tests/test_touch_layout.c" \
    "$core/Input/src/cu_touch_layout.c" -lm
run test_mouse_set "$cc" -std=c11 "${sanitize[@]}" "$core/Input/tests/test_mouse_set.c"
"$cc" -std=c11 "${warnings[@]}" "${includes[@]}" -c "$core/Input/src/cu_gyro.c" -o "$out/cu_gyro.o"
"$cc" -std=c11 "${warnings[@]}" "${includes[@]}" -c "$core/Input/src/cu_input_math.c" -o "$out/cu_input_math.o"
run test_references "$cxx" -x c++ -std=c++17 "$core/Input/tests/test_references.cpp" -x none \
    "$out/cu_gyro.o" "$out/cu_input_math.o"
rm -rf "$out/test_diagnostics_core.run" && mkdir "$out/test_diagnostics_core.run"
run test_diagnostics_core "$cc" -std=c11 "${sanitize[@]}" "$core/Diagnostics/tests/test_diagnostics_core.c" \
    "$core/Diagnostics/src/CUDiagnostics.c"
run test_display_fit "$cc" -std=c11 -Wpedantic "$core/ExternalDisplay/tests/test_display_fit.c" -lm

# Every header from C and C++, twice (include guards).
for header in "$core"/*/include/*.h; do
    name="$(basename "$header")"
    for lang in c c++; do
        if [ "$lang" = c ]; then flags=(-x c -std=c11); ext=c; else flags=(-x c++ -std=c++17); ext=cpp; fi
        probe="$out/include_${name%.h}.$ext"
        printf '#include "%s"\n#include "%s"\nint cu_probe(void) { return 0; }\n' "$name" "$name" >"$probe"
        if ! "$cc" "${flags[@]}" "${warnings[@]}" -Wpedantic "${includes[@]}" -c "$probe" -o "$probe.o"; then
            echo "FAIL $name as $lang"
            status=1
        fi
    done
done

# Android arm64: the core must build with the NDK's clang and Bionic.
ndk="${ANDROID_NDK_HOME:-}"
if [ -z "$ndk" ]; then
    for root in "${ANDROID_HOME:-}/ndk" "$HOME/Library/Android/sdk/ndk" "$HOME/Android/Sdk/ndk"; do
        [ -d "$root" ] && ndk="$(ls -d "$root"/*/ 2>/dev/null | sort -V | tail -1)"
        [ -n "$ndk" ] && break
    done
fi
if [ -n "$ndk" ]; then
    android_cc="$(ls "$ndk"/toolchains/llvm/prebuilt/*/bin/clang | head -1)"
    for source in "$core"/Input/src/*.c "$core"/Diagnostics/src/*.c; do
        if ! "$android_cc" --target=aarch64-linux-android29 -std=c11 "${warnings[@]}" "${includes[@]}" \
            -c "$source" -o "$out/$(basename "$source").android.o"; then
            echo "FAIL android $(basename "$source")"
            status=1
        fi
    done
    [ $status = 0 ] && echo "ok   Android arm64 ($(basename "$ndk"))"
else
    echo "skip Android arm64: no NDK found"
fi

[ $status = 0 ] && echo "ports core: all checks passed ($out)"
exit $status
