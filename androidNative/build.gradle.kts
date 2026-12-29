import org.jetbrains.kotlin.gradle.plugin.mpp.KotlinNativeTarget
import org.jetbrains.kotlin.gradle.plugin.mpp.NativeBuildType
import org.jetbrains.kotlin.konan.target.HostManager

plugins {
    alias(libs.plugins.kotlinMultiplatform)
    alias(libs.plugins.composeMultiplatform)
    alias(libs.plugins.composeCompiler)
}

val abi = providers.gradleProperty("androidNative").get()
val sdk = providers.environmentVariable("ANDROID_HOME").orElse(providers.environmentVariable("ANDROID_SDK_ROOT"))
val composeRepo = rootProject.file(
    providers.gradleProperty("compose.repo").getOrElse(".gradle/android-native/0.1.0-alpha.1/maven")
)
val ndkVersion = libs.versions.android.ndk.get()
val ndk = providers.environmentVariable("ANDROID_NDK_HOME").orElse(sdk.map { "$it/ndk/$ndkVersion" })
val tools = file(ndk).resolve("toolchains/llvm/prebuilt").listFiles().orEmpty()
    .singleOrNull { it.resolve("sysroot").isDirectory }
    ?: error("Install NDK $ndkVersion or set ANDROID_NDK_HOME")
val triple = when (abi) {
    "arm64-v8a" -> "aarch64-linux-android"
    "armeabi-v7a" -> "armv7a-linux-androideabi"
    "x86_64" -> "x86_64-linux-android"
    "x86" -> "i686-linux-android"
    else -> error("Unsupported ABI $abi")
}

kotlin {
    sourceSets.commonMain.dependencies {
        implementation(project(":composeApp"))
        implementation(libs.compose.ui)
        implementation(libs.compose.resources)
    }

    val target = targets.withType<KotlinNativeTarget>().single()
    val main = target.compilations.getByName("main").defaultSourceSet
    tasks.register<Sync>("stageComposeAssets") {
        from(main.resources)
        from(composeRepo) {
            include("LICENSE", "COMPOSE-LICENSE.txt", "NOTICE", "SKIA-LICENSE")
            into("licenses/android-native")
        }
        into(layout.buildDirectory.dir("native/assets"))
    }

    val konan = target.konanTarget.name
    val exports = file("luckin.map")
    target.binaries.sharedLib {
        baseName = "luckin"
        freeCompilerArgs += "-Xoverride-konan-properties=" +
            "targetToolchain.${HostManager.host.name}-$konan=$tools;targetSysRoot.$konan=$tools/sysroot"
        // Kotlin/Native's Android runtime targets API 21. The app requires 24+.
        linkerOpts("--target=${triple}21", "--sysroot=$tools/sysroot", "-Wl,--no-undefined,-z,max-page-size=16384")
        if (buildType == NativeBuildType.RELEASE) {
            binaryOption("smallBinary", "true")
            binaryOption("latin1Strings", "true")
            linkerOpts("-Wl,--version-script=$exports", "-Wl,--gc-sections,--icf=safe,--pack-dyn-relocs=android")
        }
        val link = linkTaskProvider
        link.configure { inputs.file(exports) }
        val variant = buildType.name.lowercase().replaceFirstChar(Char::uppercase)
        tasks.register<Sync>("stage${variant}JniLibs") {
            dependsOn(link)
            from(link.flatMap { it.outputFile }) { into(abi) }
            into(layout.buildDirectory.dir("native/$variant/jniLibs"))
        }
    }
}
