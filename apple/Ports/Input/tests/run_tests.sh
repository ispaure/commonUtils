#!/bin/bash
# Builds and runs the Input module host tests on macOS.
# Usage: apple/Ports/Input/tests/run_tests.sh [output-dir]
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
ports="$(cd "$here/.." && pwd)"
core="$(cd "$ports/../../ports" && pwd)"   # the platform-neutral C core
out="${1:-${TMPDIR:-/tmp}/cu-input-tests}"
mkdir -p "$out"
includes=(-I "$core/Common/include" -I "$core/Input/include" -I "$here/include" -I "$core/Input/tests")
warnings=(-Wall -Wextra -Werror)
status=0

run() { # name compiler-args...
    local name="$1"
    shift
    xcrun -sdk macosx clang "${warnings[@]}" "${includes[@]}" "$@" -o "$out/$name"
    "$out/$name" || status=1
}

# The C core's own tests (gyro, menu navigation, touch layouts): ports/tests/run_tests.sh.
run test_bindings -fobjc-arc -fmodules "$here/tests/test_bindings.m" "$here/src/CUControllerBindings.m" \
    -framework Foundation -framework GameController
exit $status
