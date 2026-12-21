#!/bin/bash
# Builds and runs the Input module host tests on macOS.
# Usage: apple/Ports/Input/tests/run_tests.sh [output-dir]
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
ports="$(cd "$here/.." && pwd)"
out="${1:-${TMPDIR:-/tmp}/cu-input-tests}"
mkdir -p "$out"
includes=(-I "$ports/Common/include" -I "$here/include" -I "$here/tests")
warnings=(-Wall -Wextra -Werror)
status=0

run() { # name compiler-args...
    local name="$1"
    shift
    xcrun -sdk macosx clang "${warnings[@]}" "${includes[@]}" "$@" -o "$out/$name"
    "$out/$name" || status=1
}

run test_gyro -std=c11 "$here/tests/test_gyro.c" "$here/src/cu_gyro.c" -lm
run test_menu_nav -std=c11 "$here/tests/test_menu_nav.c" "$here/src/cu_menu_nav.c"
run test_touch_layout -std=c11 -fsanitize=address,undefined "$here/tests/test_touch_layout.c" "$here/src/cu_touch_layout.c" -lm
xcrun -sdk macosx clang -std=c11 "${warnings[@]}" "${includes[@]}" -c "$here/src/cu_gyro.c" -o "$out/cu_gyro.o"
xcrun -sdk macosx clang -std=c11 "${warnings[@]}" "${includes[@]}" -c "$here/src/cu_input_math.c" -o "$out/cu_input_math.o"
run test_references -x c++ -std=c++17 "$here/tests/test_references.cpp" -x none "$out/cu_gyro.o" "$out/cu_input_math.o" -lc++
run test_bindings -fobjc-arc -fmodules "$here/tests/test_bindings.m" "$here/src/CUControllerBindings.m" \
    -framework Foundation -framework GameController
exit $status
