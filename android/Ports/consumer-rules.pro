# The JNI glue (jni/cu_ports_jni.c) binds these classes and native methods by name.
-keepclasseswithmembernames class io.github.ispaure.commonutils.ports.** {
    native <methods>;
}
