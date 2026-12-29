plugins {
    alias(libs.plugins.androidApplication)
    alias(libs.plugins.composeCompiler)
}

android {
    namespace = "com.luckin.clone"
    compileSdk { version = release(libs.versions.android.compileSdk.get().toInt()) { minorApiLevel = 2 } }
    ndkVersion = libs.versions.android.ndk.get()
    defaultConfig {
        applicationId = "com.luckin.clone"
        if (providers.gradleProperty("benchmark").orNull.toBoolean()) {
            applicationIdSuffix = ".benchmark"
            ndk { abiFilters += providers.gradleProperty("androidNative").getOrElse("arm64-v8a") }
        }
        minSdk = libs.versions.android.minSdk.get().toInt()
        targetSdk = libs.versions.android.targetSdk.get().toInt()
        versionCode = 1
        versionName = "1.0"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = signingConfigs.getByName("debug")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
        }
    }
}

dependencies {
    implementation(project(":composeApp"))
    implementation(libs.androidx.activity.compose)
    implementation(libs.compose.runtime)
}
