"""Verify Android packages and attribute Kotlin/Native .text bytes using the original link output."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from device import APPS


def command(*args):
    return subprocess.check_output(args, text=True)


def text_section(tools, path):
    headers = command(tools / "llvm-readelf", "-SW", path)
    match = re.search(r"\]\s+\.text\s+PROGBITS\s+(\w+)\s+(\w+)\s+(\w+)", headers)
    if not match:
        raise ValueError(f"Missing .text in {path}")
    base, pos, size = (int(v, 16) for v in match.groups())
    return base, path.read_bytes()[pos : pos + size]


def owner(symbol):
    if symbol.startswith("kfun:com.luckin.clone."):
        return "app_kotlin"
    if symbol.startswith("kfun:androidx.compose."):
        return "compose_kotlin"
    if symbol.startswith("kfun:"):
        return "other_kotlin"
    return "other_symbols"


def sizes(symbols, base, length):
    # Folded methods may share the same machine code. Count each address range once.
    entries = defaultdict(set)
    for line in symbols.splitlines():
        cols = line.split(maxsplit=3)
        if len(cols) == 4 and cols[2] in {"t", "T", "W"}:
            start, count = int(cols[0], 16), int(cols[1], 16)
            if base <= start < base + length and count:
                entries[start, start + count].add(owner(cols[3]))
    result = Counter()
    previous = base
    for (start, end), groups in sorted(entries.items()):
        if start < previous or end > base + length:
            raise ValueError("Unexpected overlap or symbol outside .text")
        label = next(iter(groups)) if len(groups) == 1 else "folded_across_groups"
        result[label] += end - start
        previous = end
    result["unattributed"] = length - sum(result.values())
    return dict(sorted(result.items()))


def inspect_so(tools, library, symbols):
    segments = command(tools / "llvm-readelf", "-lW", library)
    alignments = [int(s.split()[-1], 16) for s in segments.splitlines() if s.lstrip().startswith("LOAD ")]
    exports = command(tools / "llvm-nm", "-D", "--defined-only", library)
    names = [s.split()[-1] for s in exports.splitlines()]
    if not alignments or min(alignments) < 16384 or names != ["ANativeActivity_onCreate"]:
        raise ValueError(f"Invalid native library: {names}, {alignments}")
    base, data = text_section(tools, library)
    result = {
        "load_alignments": alignments,
        "exports": names,
        "text_bytes": len(data),
        "text_sha256": hashlib.sha256(data).hexdigest(),
    }
    if symbols:
        if (base, data) != text_section(tools, symbols):
            raise ValueError("Unstripped symbols are from a different link")
        result["text_breakdown"] = sizes(
            command(tools / "llvm-nm", "-S", "--defined-only", symbols), base, len(data)
        )
        if not {"app_kotlin", "compose_kotlin"} <= result["text_breakdown"].keys():
            raise ValueError("Pass the unstripped ARM64 library")
    return result


def inspect_apk(path, build_tools, tools, symbols=None):
    command(build_tools / "apksigner", "verify", path)
    command(build_tools / "zipalign", "-c", "-P", "16", "4", path)
    manifest = command(build_tools / "aapt2", "dump", "badging", path)
    package = re.search(r"package: name='([^']+)'", manifest)[1]
    activity = re.search(r"launchable-activity: name='([^']+)'", manifest)[1]
    with ZipFile(path) as apk:
        fonts = {
            name.split("/")[-1]: hashlib.sha256(apk.read(name)).hexdigest()
            for name in apk.namelist()
            if name.endswith(".ttf")
        }
        dex = [f for f in apk.infolist() if f.filename.endswith(".dex")]
        libs = [f for f in apk.infolist() if f.filename.endswith(".so")]
        result = {
            "package": package,
            "activity": activity,
            "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "fonts": fonts,
            "dex_bytes": sum(f.file_size for f in dex),
            "dex_in_zip": sum(f.compress_size for f in dex),
            "libs": {f.filename: f.file_size for f in libs},
            "libs_in_zip": sum(f.compress_size for f in libs),
        }
        if len(fonts) != 4 or not dex:
            raise ValueError(f"Missing assets or DEX in {path}")
        if activity == "android.app.NativeActivity":
            if len(libs) != 1 or not libs[0].filename.endswith("/libluckin.so"):
                raise ValueError(f"Expected one Luckin library in {path}")
            with tempfile.TemporaryDirectory() as folder:
                library = Path(folder) / "libluckin.so"
                library.write_bytes(apk.read(libs[0]))
                result.update(inspect_so(tools, library, symbols))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="Directory with luckin-APP-benchmark.apk and optional APP.so"
    )
    parser.add_argument("--apps", nargs="+", choices=APPS, default=["jvm", "native"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--device", type=Path, help="Match installed APK hashes from device.json")
    args = parser.parse_args()
    sdk = Path(os.getenv("ANDROID_HOME") or os.environ["ANDROID_SDK_ROOT"])
    ndk = Path(os.getenv("ANDROID_NDK_HOME", sdk / "ndk/29.0.14206865"))
    tools = next((ndk / "toolchains/llvm/prebuilt").glob("*/bin"))
    results = {}
    for name in args.apps:
        so = args.directory / f"{name}.so"
        info = inspect_apk(
            args.directory / f"luckin-{name}-benchmark.apk",
            sdk / "build-tools/37.0.0",
            tools,
            so if so.exists() else None,
        )
        if (info["package"], info["activity"]) != (APPS[name].package, APPS[name].activity):
            raise ValueError(f"Unexpected package or entry point for {name}")
        if args.device and json.loads(args.device.read_text())["apks"][name]["sha256"] != info["sha256"]:
            raise ValueError(f"This is not the measured build of {name}")
        results[name] = info
    if any(info["fonts"] != results[args.apps[0]]["fonts"] for info in results.values()):
        raise ValueError("The builds do not share identical fonts")
    args.out.write_text(json.dumps(results, indent=2) + "\n")
