"""Validate a run, recompute summary statistics and optionally replay each Perfetto trace."""

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median, quantiles

from compare import schedule, validate_motion
from device import APPS, move_count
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
    if case == "account" and (int(row["idle_frames"]) or any(int(g["already_queued"]) for g in gestures)):
        raise ValueError(f"Unexpected Account rendering before input in {key(row)}")
    for field in ("frames", "gaps_over_25_ms"):
        if sum(int(g[field]) for g in gestures) != int(row[field]):
            raise ValueError(f"Inconsistent {field} for {key(row)}")
    if int(row["frames"]) - len(gestures) != int(row["gaps"]):
        raise ValueError(f"Gap count includes time between gestures in {key(row)}")
    if "gaps_over_1_5_periods" in row and not 0 <= int(row["gaps_over_1_5_periods"]) <= int(row["gaps"]):
        raise ValueError(f"Invalid display gap count in {key(row)}")
    if abs(int(row["frames"]) * 1000 / float(row["active_ms"]) - float(row["fps"])) > 0.002:
        raise ValueError(f"Inconsistent display rate in {key(row)}")
    anchor = str if case == "pager" else int
    initial = previous = anchor(gestures[0]["anchor_before"])
    for i, gesture in enumerate(gestures):
        if anchor(gesture["anchor_before"]) != previous:
            raise ValueError(f"Unmatched anchors in {key(row)}")
        previous = anchor(gesture["anchor_after"])
        validate_motion(case, initial, previous, i % 2 == 0, height)


def replay(file, row, gestures, period, stages=None, trace_app=False):
    if hashlib.sha256(file.read_bytes()).hexdigest() != row["trace_sha256"]:
        raise ValueError(f"Trace hash mismatch for {file}")
    breakdown = {} if stages is not None and row["case"] in STARTS else None
    metrics, details = analyze(
        file, row["app"], row["case"], period=period, stages=breakdown, trace_app=trace_app
    )
    # Original 60 Hz results only saved the fixed 25 ms threshold.
    if "gaps_over_1_5_periods" not in row:
        metrics.pop("gaps_over_1_5_periods", None)
    for expected, actual in [(row, metrics), *zip(gestures, details, strict=True)]:
        for field, value in actual.items():
            if str(value) != expected[field]:
                raise ValueError(f"{file} {field} expected {expected[field]}, got {value}")
    if breakdown is not None:
        stages.append({**{k: row[k] for k in (*IDS, "trace_sha256")}, **breakdown})


def check_stages(rows, stages):
    launches = {key(r): r for r in rows if r["case"] in STARTS}
    if len(stages) != len(launches) or set(map(key, stages)) != set(launches):
        raise ValueError("Stages do not match startup trials")
    for stage in stages:
        row = launches[key(stage)]
        wall = ("before_start_ms", "start_through_resume_ms", "resume_to_submit_ms", "submit_to_present_ms")
        thread = ("main_cpu_ms", "render_cpu_ms", "other_cpu_ms")
        if stage["trace_sha256"] != row["trace_sha256"]:
            raise ValueError(f"Stage trace mismatch for {key(stage)}")
        for fields, target in ((wall, "first_present_ms"), (thread, "cpu_to_present_ms")):
            parts = [float(stage[k]) for k in fields]
            if min(parts) < 0 or not math.isclose(sum(parts), float(row[target]), abs_tol=0.003):
                raise ValueError(f"Inconsistent stage total for {key(stage)} {target}")
        if not 0 <= float(stage["destroy_within_before_start_ms"]) <= float(stage["before_start_ms"]):
            raise ValueError(f"Invalid destruction interval for {key(stage)}")
        if "destroy_main_cpu_ms" in stage:
            destroy = float(stage["destroy_within_before_start_ms"])
            if not 0 <= float(stage["destroy_main_cpu_ms"]) <= min(destroy, float(stage["main_cpu_ms"])):
                raise ValueError(f"Invalid main-thread destruction CPU for {key(stage)}")
            if not 0 <= float(stage["perform_destroy_ms"]) <= destroy:
                raise ValueError(f"Invalid performDestroy duration for {key(stage)}")
        if stage.get("submit_ms") and not 0 < float(stage["submit_cpu_ms"]) <= float(stage["submit_ms"]):
            raise ValueError(f"Inconsistent Skiko submit time for {key(stage)}")


def check_conditions(row):
    if not (0 <= int(row["thermal_status"]) < 3 and 0 <= int(row["battery_pct"]) <= 100):
        raise ValueError(f"Invalid phone state for {key(row)}")
    if not (1 <= int(row["battery_status"]) <= 5 and math.isfinite(float(row["battery_deci_c"]))):
        raise ValueError(f"Invalid battery state for {key(row)}")


def validate(root, traces=None, *, stages=None):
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
        size = device["account_landscape_px"] if row["case"] == "account" else device["display_px"]
        check_row(row, details, size[1])
        if "input_hz" in device and any(int(g["moves"]) != move_count(device["input_hz"]) for g in details):
            raise ValueError(f"Incorrect paced MOVE count for {key(row)}")
        if device.get("monitor"):
            check_conditions(row)
            if row["case"] in DRAGS and "gaps_over_1_5_periods" not in row:
                raise ValueError(f"Missing cadence metric for {key(row)}")
        if traces:
            file = traces / f"{index:03}-{row['case']}-{row['app']}.pftrace"
            replay(file, row, details, device["period_ns"], stages, device.get("trace_app", False))
            if index % 50 == 0 or index == len(plan):
                print(f"Replayed {index}/{len(plan)} traces", file=sys.stderr, flush=True)
    if (root / "stages.csv").is_file():
        saved = read(root / "stages.csv")
        check_stages(rows.values(), saved)
        if stages is not None:
            # The original emulator report predates the nested destruction measurements.
            omit = (
                {"perform_destroy_ms", "destroy_main_cpu_ms"}
                if saved and "destroy_main_cpu_ms" not in saved[0]
                else set()
            )
            if saved != [{k: str(v) for k, v in r.items() if k not in omit} for r in stages]:
                raise ValueError("Saved stages differ from replay")
    return device, list(rows.values())


def quartiles(values):
    return quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3


def paired(device, rows, left, right):
    """Subtract within each round so both observations come from the same order block."""
    by_round = {(r["case"], r["app"], int(r["round"])): r for r in rows}
    for case in device["cases"]:
        kind = next(k for k, cases in FILES.items() if case in cases)
        for metric in METRICS[kind]:
            differences = [
                float(by_round[case, left, i][metric]) - float(by_round[case, right, i][metric])
                for i in range(1, device["rounds"] + 1)
            ]
            q1, middle, q3 = quartiles(differences)
            yield case, metric, q1, middle, q3, sum(d < 0 for d in differences)


def summarize(device, rows):
    for case in device["cases"]:
        kind = next(k for k, cases in FILES.items() if case in cases)
        for app in device["apps"]:
            group = [r for r in rows if (r["case"], r["app"]) == (case, app)]
            for metric in METRICS[kind]:
                values = [float(r[metric]) for r in group]
                q1, _, q3 = quartiles(values)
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
    parser.add_argument("--stages", action="store_true", help="Derive activity startup stages on replay")
    parser.add_argument(
        "--pair", nargs=2, choices=APPS, help="Show within-round differences, first minus second"
    )
    options = parser.parse_args()
    if options.stages and not options.traces:
        parser.error("--stages requires --traces")
    stage_file = options.root / "stages.csv"
    stages = [] if options.traces and (options.stages or stage_file.exists()) else None
    data, trials = validate(options.root, options.traces, stages=stages)
    summary = list(summarize(data, trials))
    if read(options.root / "summary.csv") != [{k: str(v) for k, v in r.items()} for r in summary]:
        raise ValueError("Summary does not match raw results")
    print(f"Validated {len(trials)} trials.")
    if options.stages and not stage_file.exists():
        check_stages(trials, stages)
        write(stage_file, stages)
    if options.pair:
        if len(set(options.pair)) != 2 or set(options.pair) - set(data["apps"]):
            parser.error("Choose two different builds in this run")
        print(f"{options.pair[0]} minus {options.pair[1]} per round")
        print(f"{'case':8} {'metric':26} {'q1':>10} {'median':>10} {'q3':>10} {'lower':>8}")
        for case, metric, q1, middle, q3, lower in paired(data, trials, *options.pair):
            print(f"{case:8} {metric:26} {q1:10.3f} {middle:10.3f} {q3:10.3f} {lower:5}/{data['rounds']}")
    else:
        for row in summary:
            print(f"{row['case']:8} {row['app']:6} {row['metric']:26} {row['median']:10.3f}")
