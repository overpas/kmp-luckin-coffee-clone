import org.jetbrains.kotlin.gradle.plugin.mpp.KotlinNativeTarget

plugins {
    alias(libs.plugins.kotlinMultiplatform)
    alias(libs.plugins.composeCompiler)
}

// Keep the published module identity so KLIBs compiled against the release still link.
group = "org.jetbrains.compose.ui"
version = libs.versions.compose.androidNative.get()

val native = kotlin.targets.withType<KotlinNativeTarget>().single()
val coordinate = "$group:ui-${native.name.lowercase()}:$version:sources@jar"
val sources = configurations.detachedConfiguration(dependencies.create(coordinate)).apply {
    isTransitive = false
}

abstract class PrepareUi : Sync() {
    @get:Inject abstract val execOperations: ExecOperations
    @get:InputFiles @get:PathSensitive(PathSensitivity.NAME_ONLY)
    abstract val fixes: ConfigurableFileCollection

    @TaskAction
    override fun copy() {
        super.copy()
        fixes.files.sorted().forEach { fix ->
            execOperations.exec {
                workingDir(destinationDir)
                commandLine("patch", "-f", "-F0", "-p5", "-i", fix.absolutePath)
            }
        }
    }
}

val prepare = tasks.register<PrepareUi>("prepareUi") {
    from(zipTree(sources.elements.map { it.single().asFile })) {
        include("**/*.kt")
        eachFile { path = path.replaceFirst("/", "/kotlin/") }
        includeEmptyDirs = false
    }
    fixes.from("AndroidNativeInput.patch", "AndroidNativeSavedState.patch")
    into(layout.buildDirectory.dir("sources"))
}

kotlin {
    applyDefaultHierarchyTemplate()
    var parent = sourceSets.getByName("commonMain")
    for (name in listOf("commonMain", "skikoMain", "nonJvmMain", "nativeMain", "androidNativeMain")) {
        val current = sourceSets.maybeCreate(name)
        if (current != parent && name != "androidNativeMain") current.dependsOn(parent)
        current.kotlin.srcDir(prepare.map { it.destinationDir.resolve("$name/kotlin") })
        parent = current
    }

    compilerOptions {
        freeCompilerArgs.add("-Xexpect-actual-classes")
        optIn.addAll(
            "kotlin.experimental.ExperimentalNativeApi", "kotlin.contracts.ExperimentalContracts",
            "kotlinx.cinterop.ExperimentalForeignApi", "androidx.compose.ui.ExperimentalComposeUiApi",
            "androidx.compose.ui.platform.ExperimentalComposeUiHostApi", "androidx.compose.ui.InternalComposeUiApi",
        )
    }
    sourceSets.commonMain.dependencies {
        api("org.jetbrains.compose.runtime:runtime-retain:$version")
        api("org.jetbrains.compose.runtime:runtime-saveable:$version")
        for (name in listOf("ui-geometry", "ui-graphics", "ui-text", "ui-unit", "ui-util", "ui-skiko")) {
            api("org.jetbrains.compose.ui:$name:$version")
        }
        api("org.jetbrains.androidx.lifecycle:lifecycle-runtime-compose:$version")
        implementation("org.jetbrains.androidx.collection:collection:$version")
        implementation("org.jetbrains.compose.ui:ui-backhandler:$version")
        implementation("org.jetbrains.androidx.navigationevent:navigationevent-compose:$version")
        implementation("org.jetbrains.androidx.lifecycle:lifecycle-viewmodel-compose:$version")
        implementation("androidx.annotation:annotation:1.10.0")
        implementation("org.jetbrains.kotlinx:atomicfu:0.33.0")
    }
}
