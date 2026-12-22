#!/bin/bash
# Builds the Android frontends module (android/Ports) and runs its JVM unit
# tests offline, then the platform-neutral C core's tests (ports/tests), which
# also compile-check the core and the JNI glue's inputs for Android arm64.
#
# The module has no Gradle settings of its own: this script writes a throwaway
# settings file in the output folder that includes it, the way a port's app
# does, and keeps every build output there (nothing is written in the module).
#
# Needs, all offline: Gradle 9.5.0 (~/.gradle/wrapper/dists/gradle-9.5.0-bin or
# $GRADLE), JDK 17 (/usr/libexec/java_home -v 17 or $JAVA_HOME), the Android SDK
# with platform 36 ($ANDROID_HOME, default ~/Library/Android/sdk) and the cached
# Android Gradle plugin 9.3.1 and test libraries in ~/.gradle/caches.
# Usage: android/Ports/tests/run_tests.sh [output-dir] [--skip-core]
set -euo pipefail
module="$(cd "$(dirname "$0")/.." && pwd)"
root="$(cd "$module/../.." && pwd)"
out="${1:-${TMPDIR:-/tmp}/cu-android-ports-tests}"
skip_core="${2:-}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"

if [ -z "${JAVA_HOME:-}" ] && [ -x /usr/libexec/java_home ]; then
    JAVA_HOME="$(/usr/libexec/java_home -v 17)"
fi
export JAVA_HOME
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
gradle="${GRADLE:-}"
if [ -z "$gradle" ]; then
    gradle="$(ls -d "$HOME"/.gradle/wrapper/dists/gradle-9.5.0-bin/*/gradle-9.5.0/bin/gradle 2>/dev/null | head -n 1)"
fi
[ -x "$gradle" ] || { echo "Gradle 9.5.0 not found; set GRADLE" >&2; exit 2; }

project="$out/project"
mkdir -p "$project"
cat >"$project/settings.gradle.kts" <<EOF
pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
    resolutionStrategy {
        eachPlugin {
            if (requested.id.id.startsWith("com.android.")) useModule("com.android.tools.build:gradle:9.3.1")
        }
    }
}
dependencyResolutionManagement {
    repositories { google(); mavenCentral() }
}
rootProject.name = "commonutils-ports-tests"
include(":commonutils-ports")
project(":commonutils-ports").projectDir = file("$module")
gradle.beforeProject { layout.buildDirectory.set(file("$out/build/\${name}")) }
EOF
cat >"$project/gradle.properties" <<EOF
org.gradle.jvmargs=-Xmx2g
android.useAndroidX=true
EOF
: >"$project/build.gradle.kts"

results="$out/build/commonutils-ports/test-results/testDebugUnitTest"
rm -rf "$results"   # count this run's tests only
status=0
"$gradle" --offline --no-daemon --console=plain -q -p "$project" --project-cache-dir "$out/gradle-cache" \
    :commonutils-ports:assembleDebug :commonutils-ports:testDebugUnitTest || status=1

if [ -d "$results" ]; then
    python3 - "$results" <<'EOF' || status=1
import sys, xml.etree.ElementTree as ET
from pathlib import Path
tests = failures = skipped = 0
for report in sorted(Path(sys.argv[1]).glob('TEST-*.xml')):
    suite = ET.parse(report).getroot()
    tests += int(suite.get('tests', 0))
    failures += int(suite.get('failures', 0)) + int(suite.get('errors', 0))
    skipped += int(suite.get('skipped', 0))
print(f'android/Ports JVM tests: {tests} run, {failures} failed, {skipped} skipped')
sys.exit(1 if failures or not tests else 0)
EOF
else
    echo "FAIL no JVM test results in $results"
    status=1
fi

if [ "$skip_core" != "--skip-core" ]; then
    "$root/ports/tests/run_tests.sh" "$out/core" || status=1
fi
[ $status -eq 0 ] && echo "android/Ports: PASS" || echo "android/Ports: FAIL"
exit $status
