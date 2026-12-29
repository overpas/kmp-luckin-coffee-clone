plugins {
    alias(libs.plugins.androidApplication)
}

android {
    namespace = "com.luckin.clone.nativeapp"
    compileSdk { version = release(libs.versions.android.compileSdk.get().toInt()) { minorApiLevel = 2 } }
    ndkVersion = libs.versions.android.ndk.get()
    defaultConfig {
        applicationId = "com.luckin.clone.nativeapp"
        if (providers.gradleProperty("benchmark").orNull.toBoolean()) {
            applicationIdSuffix = if (providers.gradleProperty("compose.repo").isPresent) {
                ".local.benchmark"
            } else {
                ".benchmark"
            }
        }
        minSdk = libs.versions.android.minSdk.get().toInt()
        targetSdk = libs.versions.android.targetSdk.get().toInt()
        versionCode = 1
        versionName = "1.0"
        ndk { abiFilters += providers.gradleProperty("androidNative").get() }
    }
    sourceSets["main"].res.directories.add(rootProject.file("androidApp/src/main/res").path)
    buildTypes {
        debug { applicationIdSuffix = ".debug" }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = signingConfigs.getByName("debug")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
        }
    }
}

dependencies {
    // Android callbacks for accessibility, back navigation and text input.
    implementation(libs.compose.native.services)
}

val launcher = evaluationDependsOn(":androidNative")
val assets = launcher.tasks.named<Sync>("stageComposeAssets")
androidComponents.onVariants { variant ->
    val libraries = launcher.tasks.named<Sync>(variant.computeTaskName("stage", "JniLibs"))
    variant.sources.assets?.addStaticSourceDirectory(assets.get().destinationDir.path)
    variant.sources.jniLibs?.addStaticSourceDirectory(libraries.get().destinationDir.path)
    variant.lifecycleTasks.registerPreBuild(assets)
    variant.lifecycleTasks.registerPreBuild(libraries)
}
