#!/usr/bin/env python3
"""Fetch the pinned Compose/Skiko Maven repository, optionally overlay local host changes."""

import argparse
import hashlib
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".gradle/android-native"
TAG = "0.1.0-alpha.1"
NAME = f"compose-android-native-{TAG}.zip"
URL = f"https://github.com/overpas/compose-multiplatform-core/releases/download/android-native-{TAG}/{NAME}"
SHA256 = "a75339742ea8eb6e012de8082159a1df11001fd5d4b68bba2bdac317fad16c24"
TARGETS = {"arm64-v8a": "Arm64", "armeabi-v7a": "Arm32", "x86_64": "X64", "x86": "X86"}


def verify(file):
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError(f"Unexpected SHA-256 for {file}. Remove it and retry.")


def prepare(archive):
    CACHE.mkdir(parents=True, exist_ok=True)
    repo = CACHE / TAG / "maven"
    if archive is None and not (CACHE / NAME).exists():
        # Keep partial downloads for the next invocation, especially on slower connections.
        archive = CACHE / NAME
        part = archive.with_suffix(".zip.part")
        subprocess.run(
            [
                "curl",
                "-qfL",
                "--retry",
                "3",
                "--connect-timeout",
                "20",
                "--speed-limit",
                "1024",
                "--speed-time",
                "120",
                "--continue-at",
                "-",
                "--output",
                str(part),
                URL,
            ],
            check=True,
        )
        verify(part)
        part.replace(archive)
    else:
        archive = archive or CACHE / NAME
        verify(archive)
    # Restore any missing/corrupt files. Leave identical KLIBs untouched for Gradle.
    with ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            if entry.is_dir() or not entry.filename.startswith("maven/"):
                continue
            data = bundle.read(entry)
            dest = repo.parent / entry.filename
            if not dest.is_file() or dest.read_bytes() != data:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
    print(f"Prepared {repo}", flush=True)
    return repo


def overlay(repo, compose, skiko, abi):
    target = TARGETS[abi]
    out = CACHE / "local" / abi / "maven"
    others = [f"*-androidnative{arch.lower()}" for arch in TARGETS.values() if arch != target]
    shutil.copytree(repo, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*others))

    def publish(root, wrapper, project, destination, group, modules, *args):
        tasks = [
            f":{module}:publishAndroidNative{target}PublicationTo{destination}Repository"
            for module in modules
        ]
        subprocess.run([wrapper, "-p", project, "--console=plain", *args, *tasks], cwd=root, check=True)
        for module in modules:
            artifact = f"{module}-androidnative{target.lower()}"
            path = Path("org/jetbrains") / group / artifact / "0.0.0-android-native"
            files = root / project / "build/repo" / path
            if module == "ui" and not (files / f"{artifact}-0.0.0-android-native-sources.jar").is_file():
                raise FileNotFoundError(f"Missing Android Native UI sources under {files}")
            for ext in ("klib", "module", "pom"):
                if not (files / f"{artifact}-0.0.0-android-native.{ext}").is_file():
                    raise FileNotFoundError(f"Missing {ext} for {artifact} under {files}")
            shutil.copytree(files, out / path, dirs_exist_ok=True)

    publish(
        skiko,
        "./skiko/gradlew",
        "skiko",
        "BuildRepo",
        "skiko",
        ["skiko-platform"],
        f"-Pskiko.native.android.{target.lower()}.enabled=true",
        "-Pdeploy.release=true",
        "-Pdeploy.version=0.0.0-android-native",
    )
    publish(
        compose,
        "./gradlew",
        "android-native",
        "AndroidNative",
        "compose/ui",
        ["ui-util", "ui-text", "ui"],
        f"-Pskiko.repo={out}",
    )
    print(f'./gradlew -PandroidNative={abi} -Pcompose.repo="{out}" :nativeApp:assembleRelease')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Use a previously downloaded release ZIP")
    parser.add_argument("--compose", type=Path, help="Compose Multiplatform Core checkout")
    parser.add_argument("--skiko", type=Path, help="Skiko checkout")
    parser.add_argument("--abi", choices=TARGETS, default="arm64-v8a", help="Local build architecture")
    args = parser.parse_args()
    if bool(args.compose) != bool(args.skiko):
        parser.error("Supply both --compose and --skiko to build local changes")
    released = prepare(args.archive)
    if args.compose:
        overlay(released, args.compose.resolve(), args.skiko.resolve(), args.abi)
