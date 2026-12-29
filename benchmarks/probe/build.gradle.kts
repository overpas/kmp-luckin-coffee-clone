plugins {
    alias(libs.plugins.androidApplication)
}

android {
    namespace = "com.luckin.clone.probe"
    compileSdk { version = release(libs.versions.android.compileSdk.get().toInt()) { minorApiLevel = 2 } }
    defaultConfig {
        minSdk = libs.versions.android.minSdk.get().toInt()
        targetSdk = libs.versions.android.targetSdk.get().toInt()
    }
}
