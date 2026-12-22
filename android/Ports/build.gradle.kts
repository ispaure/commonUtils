// The Android frontends of the game-port modules: an Android library the
// port's app includes as ":commonutils-ports" (see Ports.md). Kotlin only;
// the native side (libcu_ports.so) is built by the app's CMake through
// jni/cu_ports.cmake, so this module has no native build of its own.
plugins {
    id("com.android.library")
}

android {
    namespace = "io.github.ispaure.commonutils.ports"
    compileSdk = 36

    defaultConfig {
        minSdk = 29
        consumerProguardFiles("consumer-rules.pro")
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    jvmToolchain(17)
}

dependencies {
    // FileProvider (diagnostics export) and WindowInsetsCompat (launcher insets).
    implementation("androidx.core:core:1.13.0")
    // core asks for collection 1.0.0 at runtime; 1.1.0 is the same API.
    implementation("androidx.collection:collection:1.1.0")
    testImplementation("junit:junit:4.13.2")
    // The framework's org.json is a stub on the JVM; manifest tests need the real one.
    testImplementation("org.json:json:20160810")
}
