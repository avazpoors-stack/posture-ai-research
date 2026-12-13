# Flutter ProGuard Rules
-keep class io.flutter.app.** { *; }
-keep class io.flutter.plugin.**  { *; }
-keep class io.flutter.util.**  { *; }
-keep class io.flutter.view.**  { *; }
-keep class io.flutter.**  { *; }
-keep class io.flutter.plugins.**  { *; }
-dontwarn io.flutter.embedding.**

# Badane application classes
-keep class ir.badane.** { *; }

# Ignore warnings during optimization
-dontwarn android.content.pm.PackageInfo
-ignorewarnings

# MediaPipe LLM Inference — کلاس‌ها با JNI صدا زده می‌شوند و نباید حذف/تغییرنام شوند.
-keep class com.google.mediapipe.** { *; }
-keep interface com.google.mediapipe.** { *; }
-dontwarn com.google.mediapipe.**
-keepclasseswithmembernames class * { native <methods>; }
-keep class com.google.protobuf.** { *; }
-dontwarn com.google.protobuf.**
-keep class com.google.auto.value.** { *; }
-dontwarn com.google.auto.value.**
