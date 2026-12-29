import org.jetbrains.kotlin.gradle.dsl.KotlinMultiplatformExtension

plugins {
    alias(libs.plugins.androidApplication) apply false
    alias(libs.plugins.androidMultiplatform) apply false
    alias(libs.plugins.composeMultiplatform) apply false
    alias(libs.plugins.composeCompiler) apply false
    alias(libs.plugins.kotlinMultiplatform) apply false
}

val abi = providers.gradleProperty("androidNative").orNull
val port = libs.versions.compose.androidNative.get()
if (abi != null) {
    val target = Attribute.of("org.jetbrains.kotlin.native.target", String::class.java)
    val patchUi = findProject(":androidNative:ui") != null
    subprojects {
        pluginManager.withPlugin("org.jetbrains.kotlin.multiplatform") {
            extensions.configure<KotlinMultiplatformExtension> {
                when (abi) {
                    "arm64-v8a" -> androidNativeArm64()
                    "armeabi-v7a" -> androidNativeArm32()
                    "x86_64" -> androidNativeX64()
                    "x86" -> androidNativeX86()
                    else -> error("Unknown Android ABI: $abi")
                }
            }
            configurations.configureEach {
                val classpath = this
                resolutionStrategy.eachDependency {
                    val platform = classpath.attributes.getAttribute(target)
                    // Common fragments also need metadata with Android Native variants.
                    val metadata = platform == null && classpath.name.endsWith("DependenciesMetadata")
                    val group = requested.group
                    if (metadata || platform?.startsWith("android_") == true) {
                        if (group.startsWith("org.jetbrains.compose.") ||
                            group.startsWith("org.jetbrains.androidx.") || group == "org.jetbrains.skiko"
                        ) useVersion(port)
                    }
                }
                if (patchUi && name.startsWith("androidNative") && name.endsWith("CompileKlibraries")) {
                    resolutionStrategy.dependencySubstitution {
                        substitute(module("org.jetbrains.compose.ui:ui")).using(project(":androidNative:ui"))
                    }
                }
            }
        }
    }
}
