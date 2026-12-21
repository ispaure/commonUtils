#!/bin/sh
# RetailImport checks: device and Simulator compiles, header use from C/C++,
# and the host import test (ASan/UBSan) against a NOLF2-shaped fixture.
# usage: run_tests.sh SCRATCH [NOLF2_CHECKOUT]
# SCRATCH must not exist yet or be empty; NOLF2_CHECKOUT (read-only) makes the
# fixture also pass NOLF2's iosbuild/retail.py checker first.
set -eu
[ $# -ge 1 ] || { echo "usage: $0 SCRATCH [NOLF2_CHECKOUT]" >&2; exit 2; }
here=$(cd "$(dirname "$0")/.." && pwd)
ports=$(cd "$here/.." && pwd)
core=$(cd "$ports/../../ports" && pwd)   # the platform-neutral C core
out=$1
mkdir -p "$out"
[ -z "$(ls -A "$out")" ] || { echo "$out is not empty" >&2; exit 2; }
flags="-Wall -Wextra -Werror -I$core/Common/include -I$here/include"

for sdk in iphoneos iphonesimulator; do
    target=arm64-apple-ios16.0
    [ $sdk = iphonesimulator ] && target=arm64-apple-ios16.0-simulator
    xcrun -sdk $sdk clang -fobjc-arc -fmodules -target $target $flags -c "$here/src/CURetailImport.m" -o "$out/retail.$sdk.o"
    printf '#include "CURetailImport.h"\nint cu_retail_import_c;\n' > "$out/header.c"
    xcrun -sdk $sdk clang -target $target $flags -c "$out/header.c" -o "$out/header.$sdk.o"
    printf '#include "CURetailImport.h"\nint cu_retail_import_cpp;\n' > "$out/header.cpp"
    xcrun -sdk $sdk clang++ -std=c++17 -target $target $flags -c "$out/header.cpp" -o "$out/header.cpp.$sdk.o"
    printf '#import "CURetailImport.h"\nNSErrorDomain cu_domain(void) { return CURetailImportErrorDomain; }\n' > "$out/header.mm"
    xcrun -sdk $sdk clang++ -std=c++17 -fobjc-arc -fmodules -target $target $flags -c "$out/header.mm" -o "$out/header.mm.$sdk.o"
done
echo "iphoneos/iphonesimulator: source and headers compile"

if [ $# -ge 2 ]; then
    PYTHONDONTWRITEBYTECODE=1 python3 -B "$here/tests/make_fixture.py" "$out/fixture" --nolf2 "$2"
else
    python3 -B "$here/tests/make_fixture.py" "$out/fixture"
fi
mkdir -p "$out/home" "$out/tmp"
xcrun clang -fobjc-arc -fmodules -g -fsanitize=address,undefined -fno-sanitize-recover=undefined $flags \
    "$here/src/CURetailImport.m" "$here/tests/test_retail_import.m" -o "$out/test_retail_import"
CFFIXED_USER_HOME="$out/home" TMPDIR="$out/tmp/" "$out/test_retail_import" "$out/fixture" "$out/work"
echo "retailimport: done"
