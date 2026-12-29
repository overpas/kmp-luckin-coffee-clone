"""Validate a run, recompute summary statistics and optionally replay each Perfetto trace."""

import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

from compare import schedule, validate_motion
from device import APPS
from frames import DRAG_COUNT, DRAGS, STARTS, analyze

IDS = ("case", "round", "position", "app")
FILES = {"startup": STARTS, "scroll": DRAGS, "tap": ("tap",)}
METRICS = {
    "startup": (
        "displayed_ms",
        "fully_drawn_ms",
        "first_submit_ms",
        "first_present_ms",
        "cpu_to_present_ms",
        "pss_kib",
        "rss_kib",
    ),
    "scroll": (
        "fps",
        "first_present_ms",
        "first_new_present_ms",
        "gap_p50_ms",
        "gap_p95_ms",
        "cpu_ms_per_frame",
        "cpu_ms_per_s",
        "main_cpu_ms_per_frame",
        "render_cpu_ms_per_frame",
        "other_cpu_ms_per_frame",
        "idle_frames",
        "idle_cpu_ms_per_s",
    ),
    "tap": ("submit_ms", "queue_to_display_ms", "response_ms"),
}


def key(row):
    return tuple(str(row[k]) for k in IDS)


def write(file, rows):
    if rows:
        with file.open("w", newline="") as out:
            writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def read(file):
    if not file.is_file():
        return []
    with file.open(newline="") as src:
        return list(csv.DictReader(src))


def export(root):
    groups = defaultdict(list)
    for file in sorted((root / "traces").glob("*.json")):
        row = json.loads(file.read_text())
        for gesture in row.pop("gestures"):
            groups["gestures"].append({**{k: row[k] for k in IDS}, **gesture})
        kind = next(k for k, cases in FILES.items() if row["case"] in cases)
        groups[kind].append(row)
    for kind, rows in groups.items():
        write(root / f"{kind}.csv", rows)
    device, rows = validate(root)
    write(root / "summary.csv", list(summarize(device, rows)))


def check_row(row, gestures, height):
    case = row["case"]
    expected = APPS[row["app"]].renderer
    if row["renderer"] != expected:
        raise ValueError(f"Wrong renderer for {key(row)}")
    kind = next(k for k, cases in FILES.items() if case in cases)
    for col in METRICS[kind]:
        value = float(row[col])
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"Invalid {col} in {key(row)}")
    if case in STARTS:
        if abs(float(row["startup_ms"]) - int(row["displayed_ms"])) > 5:
            raise ValueError(f"Perfetto and am disagree on startup in {key(row)}")
        if int(row["fully_drawn_ms"]) < int(row["displayed_ms"]):
            raise ValueError(f"Premature full display log in {key(row)}")
    if case == "tap" and not math.isclose(
        float(row["response_ms"]), float(row["submit_ms"]) + float(row["queue_to_display_ms"]), abs_tol=0.002
    ):
        raise ValueError(f"Inconsistent tap timing in {key(row)}")
    if case not in DRAGS:
        if gestures:
            raise ValueError(f"Unexpected gestures in {key(row)}")
        return
    if [int(g["gesture"]) for g in gestures] != list(range(1, DRAG_COUNT + 1)):
        raise ValueError(f"Missing or duplicate drags in {key(row)}")
    for field in ("frames", "gaps_over_25_ms"):
        if sum(int(g[field]) for g in gestures) != int(row[field]):
            raise ValueError(f"Inconsistent {field} for {key(row)}")
    if int(row["frames"]) - len(gestures) != int(row["gaps"]):
        raise ValueError(f"Gap count includes time between gestures in {key(row)}")
    if abs(int(row["frames"]) * 1000 / float(row["active_ms"]) - float(row["fps"])) > 0.002:
        raise ValueError(f"Inconsistent display rate in {key(row)}")
    anchor = str if case == "pager" else int
    initial = previous = anchor(gestures[0]["anchor_before"])
    for i, gesture in enumerate(gestures):
        if anchor(gesture["anchor_before"]) != previous:
            raise ValueError(f"Unmatched anchors in {key(row)}")
        previous = anchor(gesture["anchor_after"])
        validate_motion(case, initial, previous, i % 2 == 0, height)


def replay(file, row, gestures, period):
    if hashlib.sha256(file.read_bytes()).hexdigest() != row["trace_sha256"]:
        raise ValueError(f"Trace hash mismatch for {file}")
    metrics, details = analyze(file, row["app"], row["case"], period=period)
    for expected, actual in [(row, metrics), *zip(gestures, details, strict=True)]:
        for field, value in actual.items():
            if str(value) != expected[field]:
                raise ValueError(f"{file} {field} expected {expected[field]}, got {value}")


def validate(root, traces=None):
    device = json.loads((root / "device.json").read_text())
    plan = schedule(device["apps"], device["cases"], device["rounds"], device["seed"])
    rows, gestures = {}, defaultdict(list)
    for name, cases in FILES.items():
        for row in read(root / f"{name}.csv"):
            if key(row) in rows or row["case"] not in cases:
                raise ValueError(f"Duplicate or misplaced {key(row)}")
            rows[key(row)] = row
    for gesture in read(root / "gestures.csv"):
        gestures[key(gesture)].append(gesture)
    if set(rows) != set(map(key, plan)) or set(gestures) - set(rows):
        raise ValueError("Trials do not match the launch schedule")
    if len({r["trace_sha256"] for r in rows.values()}) != len(rows):
        raise ValueError("Duplicate trace")
    for index, task in enumerate(plan, 1):
        row, details = rows[key(task)], gestures[key(task)]
        check_row(row, details, device["display_px"][1])
        if traces:
            file = traces / f"{index:03}-{row['case']}-{row['app']}.pftrace"
            replay(file, row, details, device["period_ns"])
    return device, list(rows.values())


def summarize(device, rows):
    for case in device["cases"]:
        kind = next(k for k, cases in FILES.items() if case in cases)
        for app in device["apps"]:
            group = [r for r in rows if (r["case"], r["app"]) == (case, app)]
            for metric in METRICS[kind]:
                values = [float(r[metric]) for r in group]
                q1, _, q3 = quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
                yield {
                    "case": case,
                    "app": app,
                    "metric": metric,
                    "n": len(values),
                    "minimum": min(values),
                    "q1": round(q1, 4),
                    "median": round(median(values), 4),
                    "q3": round(q3, 4),
                    "maximum": max(values),
                }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--traces", type=Path, help="Recompute the trace-derived fields too")
    options = parser.parse_args()
    data, trials = validate(options.root, options.traces)
    summary = list(summarize(data, trials))
    if read(options.root / "summary.csv") != [{k: str(v) for k, v in r.items()} for r in summary]:
        raise ValueError("Summary does not match raw results")
    print(f"Validated {len(trials)} trials.")
    for row in summary:
        print(f"{row['case']:6} {row['app']:6} {row['metric']:26} {row['median']:10.3f}")
