/* The Android application module.
 *
 * Additive: nothing here imports, patches or generates the Python package.
 * The deterministic engine lives in `:core` (pure Kotlin/JVM) and is verified
 * against the Python implementation by the parity tests in that module.
 */
import java.net.URI
import org.jetbrains.kotlin.gradle.tasks.KotlinCompile

plugins {
    id("com.android.application")
    kotlin("android")
    kotlin("plugin.serialization")
}

/** Set `-PwithGenai=true` to bundle the optional MediaPipe LLM Inference runtime. */
val withGenai: Boolean = (providers.gradleProperty("withGenai").orNull ?: "false").toBoolean()

android {
    namespace = "ir.postureai.android"
    compileSdk = 34

    defaultConfig {
        applicationId = "ir.postureai.android"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
        resourceConfigurations += listOf("fa", "en")
        vectorDrawables.useSupportLibrary = true
        // The pose model is bundled when the build fetches it (see the Gradle
        // tasks below); the app also accepts a model imported at runtime.
        buildConfigField("String", "LAB_VERSION", "\"lab-mvp/0.4\"")
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.14"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
        debug {
            isMinifyEnabled = false
        }
    }

    packaging {
        resources.excludes += setOf(
            "META-INF/AL2.0",
            "META-INF/LGPL2.1",
            "META-INF/DEPENDENCIES",
        )
    }

    androidResources {
        noCompress += listOf("task")
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    implementation(project(":core"))

    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.1")
    implementation("androidx.navigation:navigation-compose:2.7.7")

    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")

    // Camera
    implementation("androidx.camera:camera-core:1.3.4")
    implementation("androidx.camera:camera-camera2:1.3.4")
    implementation("androidx.camera:camera-lifecycle:1.3.4")
    implementation("androidx.camera:camera-view:1.3.4")

    // Metadata handling (orientation, EXIF stripping)
    implementation("androidx.exifinterface:exifinterface:1.3.7")

    // On-device pose landmarks
    implementation("com.google.mediapipe:tasks-vision:0.10.14")

    // Local persistence
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6.3")

    // The vision-language runtime is opt-in (`-PwithGenai=true`) on purpose: it
    // adds ~30 MB of native code that nobody in this project could verify on a
    // physical device, and the geometric engine never needs it. Without the flag
    // the app still builds, and VisionScreen reports `runtime_missing`.
    if (withGenai) {
        implementation("com.google.mediapipe:tasks-genai:0.10.27")
    }

    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.6.3")
}

tasks.withType<KotlinCompile>().configureEach {
    kotlinOptions {
        jvmTarget = "17"
    }
}

// --------------------------------------------------------------------------- //
// Pose model delivery
//
// The MediaPipe Pose Landmarker bundle (~6.5 MB) is NOT committed: it is fetched
// by the build or imported at runtime from the device. Running
//
//     ./gradlew :app:downloadPoseModel
//
// puts it in app/src/main/assets/models/pose_landmarker_full.task, and the app
// finds it there. Without it the app still builds and runs: pose extraction then
// reports `pose_model_file_missing` and no geometry is produced.
// --------------------------------------------------------------------------- //
val poseModelUrl =
    providers.gradleProperty("poseModelUrl").getOrElse(
        "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
    )
val poseModelTarget = layout.projectDirectory.file("src/main/assets/models/pose_landmarker_full.task")

tasks.register("downloadPoseModel") {
    group = "posture"
    description = "Download the MediaPipe pose landmarker bundle into assets (skipped when present)."
    outputs.file(poseModelTarget)
    doLast {
        val target = poseModelTarget.asFile
        if (target.exists() && target.length() > 1_000_000) {
            logger.lifecycle("pose model already present: ${target.length()} bytes")
            return@doLast
        }
        target.parentFile.mkdirs()
        logger.lifecycle("downloading pose model from $poseModelUrl")
        URI(poseModelUrl).toURL().openStream().use { input ->
            target.outputStream().use { output -> input.copyTo(output) }
        }
        logger.lifecycle("pose model saved: ${target.length()} bytes")
    }
}

tasks.register("printPoseModelStatus") {
    group = "posture"
    doLast {
        val target = poseModelTarget.asFile
        if (target.exists()) {
            println("pose model: ${target.absolutePath} (${target.length()} bytes)")
        } else {
            println("pose model: NOT BUNDLED — run ./gradlew :app:downloadPoseModel")
        }
    }
}
