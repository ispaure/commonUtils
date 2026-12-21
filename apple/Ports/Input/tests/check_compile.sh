#!/bin/bash
# Compile-checks the Input module for iOS device and simulator (iOS 16 target,
# warnings as errors), and checks every public header from C, C++,
# Objective-C and Objective-C++ translation units.
# Usage: apple/Ports/Input/tests/check_compile.sh [output-dir]
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
ports="$(cd "$here/.." && pwd)"
core="$(cd "$ports/../../ports" && pwd)"   # the platform-neutral C core
out="${1:-${TMPDIR:-/tmp}/cu-input-check}"
mkdir -p "$out"
includes=(-I "$core/Common/include" -I "$core/Input/include" -I "$here/include")
warnings=(-Wall -Wextra -Werror)
status=0

compile() { # sdk target file extra...
    local sdk="$1" target="$2" file="$3"
    shift 3
    if xcrun -sdk "$sdk" clang "$@" -target "$target" "${warnings[@]}" "${includes[@]}" \
        -c "$file" -o "$out/$(basename "$file").$sdk.o"; then
        echo "ok   $sdk $(basename "$file")"
    else
        echo "FAIL $sdk $(basename "$file")"
        status=1
    fi
}

for pair in "iphoneos arm64-apple-ios16.0" "iphonesimulator arm64-apple-ios16.0-simulator"; do
    set -- $pair
    sdk="$1" target="$2"
    for file in "$core"/Input/src/*.c; do compile "$sdk" "$target" "$file" -std=c11; done
    for file in "$here"/src/*.m; do
        compile "$sdk" "$target" "$file" -fobjc-arc -fmodules -Wunguarded-availability -Wnullable-to-nonnull-conversion
    done
    header_status=0
    for header in "$core"/Common/include/*.h "$core"/Input/include/*.h "$here"/include/*.h; do
        name="$(basename "$header")"
        for lang in c c++ objective-c objective-c++; do
            case "$lang" in
                c) ext=c; flags=(-x c -std=c11) ;;
                c++) ext=cpp; flags=(-x c++ -std=c++17) ;;
                objective-c) ext=m; flags=(-x objective-c -fobjc-arc -fmodules) ;;
                objective-c++) ext=mm; flags=(-x objective-c++ -std=c++17 -fobjc-arc -fmodules) ;;
            esac
            probe="$out/include_${name%.h}.$ext"
            printf '#include "%s"\n#include "%s"\nint cu_probe_%s(void) { return 0; }\n' \
                "$name" "$name" "${name%.h}" >"$probe"
            if xcrun -sdk "$sdk" clang "${flags[@]}" -target "$target" "${warnings[@]}" -Wpedantic \
                -Wno-gnu-zero-variadic-macro-arguments "${includes[@]}" -c "$probe" -o "$probe.o" 2>"$probe.log"; then
                :
            else
                echo "FAIL $sdk $name as $lang"
                cat "$probe.log"
                status=1
                header_status=1
            fi
        done
    done
    [ $header_status = 0 ] && echo "ok   $sdk headers (C, C++, ObjC, ObjC++)"
done
exit $status
