pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

val androidNative = providers.gradleProperty("androidNative").orNull
dependencyResolutionManagement {
    // Newer Compose artifacts no longer include the Intel iOS simulator.
    if (providers.gradleProperty("iosX64").orNull.toBoolean()) {
        versionCatalogs.create("libs") {
            version("compose-multiplatform", "1.10.3")
            version("material3", "1.9.0")
            version("navigation", "2.9.2")
        }
    }
    repositories {
        if (androidNative != null) {
            val repo = file(providers.gradleProperty("compose.repo")
                .getOrElse(".gradle/android-native/0.1.0-alpha.1/maven"))
            check(repo.isDirectory) {
                "Run python3 scripts/prepare-android-native.py or supply -Pcompose.repo=/path/to/maven"
            }
            maven(repo) {
                content { includeVersionByRegex("org[.]jetbrains[.].*", ".*", "0[.]0[.]0-android-native") }
            }
        }
        google()
        mavenCentral()
    }
}

rootProject.name = "LuckinCoffeeClone"
include(":composeApp", ":androidApp", ":benchmarks:probe")
if (androidNative != null) {
    include(":androidNative", ":nativeApp")
    if (!providers.gradleProperty("prebuiltUi").orNull.toBoolean()) include(":androidNative:ui")
}
