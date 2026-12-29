"""Break down populated Home PSS on the two Android hosts, outside the traced comparison."""

import argparse
import json
import re
from pathlib import Path

from compare import conditions, metadata, prepare, sample_launch, schedule, write_json
from device import APPS, HOME, animations
from frames import one
from report import check_conditions, key, read, write

CATEGORIES = ("Java Heap", "Native Heap", "Code", "Stack", "Graphics", "Private Other", "System")
FIELDS = {name: name.lower().replace(" ", "_") + "_kib" for name in CATEGORIES}
CODE_MAPS = ("so", "jar", "apk", "ttf", "dex", "oat")


def check_totals(row):
    pss = int(row["pss_kib"])
    if sum(int(row[name]) for name in FIELDS.values()) != pss or not 0 < pss <= int(row["rss_kib"]):
        raise ValueError("App Summary does not reconcile to total PSS")
    mapped = sum(int(row[f"code_{kind}_kib"]) for kind in CODE_MAPS)
    residual = int(row["code_remaining_kib"])
    if residual < 0 or mapped + residual != int(row["code_kib"]):
        raise ValueError("Private code mappings do not reconcile to App Summary Code")


def parse_memory(dump):
    detail, summary = dump.split("App Summary")

    def value(section, label, separator):
        matches = re.findall(rf"^ *{re.escape(label)}{separator} +(\d+)\b", section, re.MULTILINE)
        return int(one(matches, label))

    totals = one(re.findall(r"TOTAL PSS: +(\d+) +TOTAL RSS: +(\d+)", summary), "PSS/RSS")
    pss, rss = map(int, totals)
    # Android 16's Code category includes private clean and dirty pages of font
    # and APK mappings alongside DEX and shared libraries.
    code = {}
    for kind in CODE_MAPS:
        parts = re.findall(rf"^ *\.{kind} mmap +\d+ +(\d+) +(\d+)\b", detail, re.MULTILINE)
        code[f"code_{kind}_kib"] = sum(map(int, one(parts, kind))) if parts else 0
    groups = {field: value(summary, name, ":") for name, field in FIELDS.items()}
    result = {
        "pss_kib": pss,
        "rss_kib": rss,
        **groups,
        **code,
        "code_remaining_kib": groups["code_kib"] - sum(code.values()),
        # The following PSS buckets overlap App Summary. Never add them to the above.
        "other_mmap_pss_kib": value(detail, "Other mmap", ""),
        "unknown_pss_kib": value(detail, "Unknown", ""),
    }
    check_totals(result)
    return result


def validate(directory, dumps=None):
    spec = json.loads((directory / "device.json").read_text())
    tasks = schedule(spec["apps"], spec["cases"], spec["rounds"], spec["seed"])
    rows = read(directory / "memory.csv")
    if list(map(key, tasks)) != list(map(key, rows)):
        raise ValueError("Unexpected memory trial order")
    for row in rows:
        check_totals(row)
        if spec.get("monitor"):
            check_conditions(row)
        if dumps:
            file = dumps / f"{int(row['round']):02}-{row['app']}.txt"
            if any(int(row[k]) != v for k, v in parse_memory(file.read_text()).items()):
                raise ValueError(f"Memory values differ from {file}")
    print(f"Validated {len(rows)} memory snapshots.")


def run(args):
    args.out.mkdir(parents=True)
    spec = metadata(args)
    write_json(args.out / "device.json", spec)
    prepare(args.apps)
    rows = []
    for task in schedule(args.apps, args.cases, args.rounds, args.seed):
        app = APPS[task["app"]]
        app.stop()
        state = conditions(spec["period_ns"]) if args.monitor else {}
        try:
            _, _, dump = sample_launch(app, task["case"])
            app.screen(*HOME)
        finally:
            app.stop()
        name = f"{task['round']:02}-{task['app']}.txt"
        (args.out / name).write_text(dump + "\n")
        row = {**task, **state, **parse_memory(dump)}
        print(name, row["pss_kib"], "KiB", flush=True)
        rows.append(row)
    if metadata(args) != spec:
        raise RuntimeError("Device or APK metadata changed during collection")
    write(args.out / "memory.csv", rows)
    validate(args.out, args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.set_defaults(apps=["jvm", "native"], cases=["cold"], seed=42)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="Collect a new set of samples")
    mode.add_argument("--check", type=Path, help="Validate a saved run offline")
    parser.add_argument("--dumps", type=Path, help="Reparse the original dumps with --check")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--animations", action="store_true")
    parser.add_argument(
        "--monitor", action="store_true", help="Sample thermal and battery state before launch"
    )
    parser.add_argument("--warm", action="store_true", help="Recreate Home in a running process")
    args = parser.parse_args()
    if args.check:
        validate(args.check, args.dumps)
        raise SystemExit(0)
    if args.dumps:
        parser.error("--dumps requires --check")
    if args.warm:
        args.cases = ["warm"]
    if args.rounds < 2 or args.rounds % 2:
        parser.error("Use a positive even number of rounds for balanced order")
    with animations(args.animations):
        run(args)
