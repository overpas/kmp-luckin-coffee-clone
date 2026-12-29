# Luckin Coffee on Android Native

[The original demo](https://github.com/salem98/kmp-luckin-coffee-clone/tree/b42599fe6bafbee3323db12c3c3f45f457c213b6)
puts its screens in common Kotlin. This makes it possible to exercise a parallax header,
a horizontally paged banner, animated cards inside nested scroll containers, a two-column
menu, a second scrolling category list, a product dialog, the floating cart, custom Canvas
icons and a saved Navigation back stack without replacing the data layer.

The catalog is local mock data. Account, checkout and order history are demo screens.
The app bundles the original Poppins files and uses the original default font family.
There is no sign-in, database, image loading service or network fetch in the measurements.

## Build and run

Use a Unix-like host with JDK 21, Git, Python 3, curl, `patch`, Android SDK platform
37.2, Build Tools 37.0.0 and NDK 29.0.14206865. Point `ANDROID_HOME` at the SDK.
For a separate NDK directory set `ANDROID_NDK_HOME`. The build targets API 36 and
requires Android 7.0 (API 24) or newer.

Run from the checkout root. The first step downloads the
[Compose Android Native 0.1.0-alpha.1 Maven archive](https://github.com/overpas/compose-multiplatform-core/releases/tag/android-native-0.1.0-alpha.1)
and verifies the SHA-256 in [the setup script](../scripts/prepare-android-native.py).
An interrupted download can resume by running the command again. For an existing download pass `--archive /path/to/compose-android-native-0.1.0-alpha.1.zip`.
Gradle also needs access to its normal plugin and dependency repositories on first use.

```sh
python3 scripts/prepare-android-native.py
./gradlew --max-workers=3 -PandroidNative=arm64-v8a \
    :androidApp:assembleRelease :nativeApp:assembleRelease
adb install -r androidApp/build/outputs/apk/release/androidApp-release.apk
adb install -r nativeApp/build/outputs/apk/release/nativeApp-release.apk
adb shell am start -n com.luckin.clone/.MainActivity
adb shell am start -n com.luckin.clone.nativeapp/android.app.NativeActivity
```

When using a bridged emulator, run only the device commands through its wrapper,
for example `android-bridge run adb install -r nativeApp/build/outputs/apk/release/nativeApp-release.apk`.
Keep Gradle on the build host.

| Target | Launcher | Installed release package |
|---|---|---|
| Android JVM | [ComponentActivity](../androidApp/src/main/kotlin/com/luckin/clone/MainActivity.kt) | `com.luckin.clone` |
| Android Native | [NativeActivity](src/androidNativeMain/kotlin/Main.kt) | `com.luckin.clone.nativeapp` |

The two packages coexist. Release builds use R8, resource shrinking and the local debug
key for testing. Supply your own signing configuration for distribution. Debug packages
have an extra `.debug` suffix. For an ordinary JVM-only build run
`./gradlew :androidApp:assembleDebug` without preparing the Native repository.

Select one ABI per build with `-PandroidNative=arm64-v8a`, `armeabi-v7a`, `x86_64` or
`x86`. The next build reuses the output APK path. On a host with limited memory try
`--max-workers=1`. Release links use a 16 KiB maximum page size and only export
`ANativeActivity_onCreate`.

## What changed

* [composeApp](../composeApp) is a KMP library. The two launchers share the same
  [App](../composeApp/src/commonMain/kotlin/com/luckin/clone/App.kt), Navigation Compose
  destinations and resources. AGP 9 keeps the Android application in a separate module.
* [androidNative](build.gradle.kts) links `libluckin.so` using Kotlin/Native. The
  [APK shell](../nativeApp) packages it with the shared assets and the port's small
  Android services JAR for platform callbacks such as accessibility and back navigation.
  The Native APK contains DEX for this bridge. Compose, the screens and Skiko run in native code.
* [Gradle](../build.gradle.kts) selects the port for Android Native and shared metadata.
  The regular Android, Apple, desktop and Wasm targets use their published dependencies.
  The Compose version warning for `0.0.0-android-native` is expected on the Native classpath.
* Launching normally preserves the loading screen and automatic carousel. The
  [measurement mode](../benchmarks/README.md) also supports stable input data, a
  populated first frame and per-host full-display reporting.

## Two fixes for the alpha host

[The ui module](ui/build.gradle.kts) unpacks only the UI sources in the selected Maven
repository, applies two small patches in its build directory, and recompiles that KLIB
under the original module identity. Both were reproduced on the emulator. Neither
the Maven archive nor a sibling Compose checkout is edited.

* [Preserve batched touch coordinates](ui/AndroidNativeInput.patch). The velocity tracker
  reads `HistoricalChange.originalEventPosition`. Leaving this at zero produced large
  reverse flings on release, even when content tracked the finger during the drag.
* [Restore mutable state maps](ui/AndroidNativeSavedState.patch). The Navigation state
  holder removes restored keys. The host's read-only maps caused
  `UnsupportedOperationException` when Android recreated the task after process death.

The patches use paths relative to the Compose Multiplatform Core checkout for review.
They modify files copyright 2026 The Android Open Source Project, under the
[Apache License 2.0](ui/LICENSE.txt). If using a repository that already includes both
fixes, pass `-PprebuiltUi=true` to use its KLIB directly. Doing this with the unmodified
alpha is useful for reproducing the failures and bypasses both fixes.

The [regression results](../benchmarks/results/arm64-api36/builds.md#host-regressions)
include the measured scroll displacement on each build. To check whether both
patches still apply to a sibling source checkout without changing any files, run

```sh
git -C ../compose-multiplatform-core apply --check "$PWD"/androidNative/ui/*.patch
```

## Testing a local framework revision

The optional overlay uses the pinned release for all other dependencies. Point it at
compatible Android Native branches of Compose Multiplatform Core and Skiko. It runs
their publication tasks locally and copies UI, UI text, UI utilities and the Skiko platform
artifacts into a separate Maven directory.

```sh
python3 scripts/prepare-android-native.py --compose ../compose-multiplatform-core \
    --skiko ../skiko --abi arm64-v8a
./gradlew --max-workers=3 -PandroidNative=arm64-v8a \
    -Pcompose.repo=.gradle/android-native/local/arm64-v8a/maven :nativeApp:assembleRelease
```

The local release uses the same application ID as the regular Native release. Use
`-Pbenchmark=true` to install isolated copies of both alongside the regular apps.

## Other targets

```sh
./gradlew :composeApp:desktopJar :composeApp:wasmJsBrowserDevelopmentWebpack
./gradlew :composeApp:compileKotlinIosArm64 :composeApp:linkDebugFrameworkIosSimulatorArm64
./gradlew -PiosX64=true :composeApp:compileKotlinIosX64
```

Apple builds need macOS and Xcode. The Intel iOS simulator is opt-in because the current
Compose artifacts omit this target. The compatibility switch selects older published
Compose, Material and Navigation versions for that Gradle invocation. Run it separately.
