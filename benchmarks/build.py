"""Build the isolated ARM64 packages for a comparison. Prepare the Native Maven repo first."""

import argparse
import io
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BASE = "b42599fe6bafbee3323db12c3c3f45f457c213b6"
GRADLE_8_7 = "544c35d6bd849ae8a5ed0bcea39ba677dc40f49df7d1835561582da2009b961d"


def gradle(root, *args):
    subprocess.run(["./gradlew", "--console=plain", "--max-workers=3", *args], cwd=root, check=True)


def legacy(out):
    """The original dependencies with identical instrumentation and release optimizations."""
    with tempfile.TemporaryDirectory(prefix="luckin-legacy-") as folder:
        tree = Path(folder)
        archive = subprocess.check_output(["git", "archive", "--format=zip", BASE], cwd=ROOT)
        with ZipFile(io.BytesIO(archive)) as zip_file:
            zip_file.extractall(tree)
        # The original commit includes Gradle 8.7 properties, but omits the wrapper JAR and Unix script.
        for file in ("gradlew", "gradle/wrapper/gradle-wrapper.jar"):
            shutil.copy2(ROOT / file, tree / file)
        with (tree / "gradle/wrapper/gradle-wrapper.properties").open("a") as config:
            config.write(f"\ndistributionSha256Sum={GRADLE_8_7}\n")
        package = Path("kotlin/com/luckin/clone")
        shared = "composeApp/src/commonMain" / package
        for file in ("App.kt", "ui/screens/HomeScreen.kt", "ui/components/AnimatedProductCard.kt"):
            shutil.copy2(ROOT / shared / file, tree / shared / file)
        shutil.copy2(
            ROOT / "androidApp/src/main" / package / "MainActivity.kt",
            tree / "composeApp/src/androidMain" / package,
        )
        with (tree / "composeApp/build.gradle.kts").open("a") as build:
            build.write("""
android {
    compileSdk = 35
    defaultConfig { ndk { abiFilters += "arm64-v8a" } }
    buildTypes.named("release") {
        applicationIdSuffix = ".legacy.benchmark"
        signingConfig = signingConfigs.getByName("debug")
        isMinifyEnabled = true
        isShrinkResources = true
        proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
    }
}
""")
        gradle(tree, "--no-configuration-cache", "--no-daemon", ":composeApp:assembleRelease")
        shutil.copy2(
            tree / "composeApp/build/outputs/apk/release/composeApp-release.apk",
            out / "luckin-legacy-benchmark.apk",
        )


def matched(out, local):
    def copy_native(name):
        shutil.copy2(
            ROOT / "nativeApp/build/outputs/apk/release/nativeApp-release.apk",
            out / f"luckin-{name}-benchmark.apk",
        )
        shutil.copy2(
            ROOT / "androidNative/build/bin/androidNativeArm64/releaseShared/libluckin.so", out / f"{name}.so"
        )

    flags = ["-PandroidNative=arm64-v8a", "-Pbenchmark=true"]
    gradle(
        ROOT,
        *flags,
        ":nativeApp:assembleRelease",
        ":androidApp:assembleRelease",
        ":benchmarks:probe:assembleDebug",
    )
    copy_native("native")
    shutil.copy2(
        ROOT / "androidApp/build/outputs/apk/release/androidApp-release.apk", out / "luckin-jvm-benchmark.apk"
    )
    shutil.copy2(ROOT / "benchmarks/probe/build/outputs/apk/debug/probe-debug.apk", out / "luckin-probe.apk")
    if local:
        gradle(ROOT, *flags, f"-Pcompose.repo={local.resolve()}", ":nativeApp:assembleRelease")
        copy_native("local")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build/distributions")
    parser.add_argument("--local", type=Path, help="Also build against this local Maven repository")
    parser.add_argument(
        "--legacy", action="store_true", help="Also build with the original toolchain using JDK 21"
    )
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    matched(options.out, options.local)
    if options.legacy:
        legacy(options.out)
