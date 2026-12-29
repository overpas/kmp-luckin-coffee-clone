"""How much of each scripted MOVE interval was spent in Android 14's input wait queue?"""

import argparse
import hashlib
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from compare import schedule
from device import APPS
from frames import DRAG_COUNT, DRAGS, legacy_input_windows, ms, one
from report import IDS, key, read, validate, write


def intervals(windows, moves, counters):
    """Match each single-pointer dispatch to one complete wait, including DOWN and UP."""
    from itertools import pairwise

    dispatches = sorted([t for window in windows for t in window] + moves)
    if [c.value for c in counters] != [1, 0] * len(dispatches):
        raise ValueError("Expected one wait queue entry per motion event")
    waits = {}
    for t, start, end in zip(dispatches, counters[::2], counters[1::2], strict=True):
        if not t <= start.ts < end.ts or t in waits:
            raise ValueError("Invalid wait queue transition")
        waits[t] = (start.ts, end.ts)
    for t, following in pairwise(dispatches):
        if waits[t][1] > following:
            raise ValueError("Next motion was dispatched before the previous one finished")

    for i, (begin, end) in enumerate(windows, 1):
        group = [t for t in moves if begin < t < end]
        if len(group) < 2:
            raise ValueError("Missing consecutive MOVE events")
        gaps, before, waiting, after = [], [], [], []
        for t, following in pairwise(group):
            start, finish = waits[t]
            gaps.append(following - t)
            before.append(start - t)
            waiting.append(finish - start)
            after.append(following - finish)
        n = len(gaps)
        yield {
            "gesture": i,
            "moves": len(group),
            "median_move_ms": ms(median(gaps)),
            "median_wait_ms": ms(median(waiting)),
            "p95_wait_ms": ms(sorted(waiting)[math.ceil(n * 0.95) - 1]),
            "mean_move_ms": ms(sum(gaps) / n),
            "mean_before_ms": ms(sum(before) / n),
            "mean_wait_ms": ms(sum(waiting) / n),
            "mean_after_ms": ms(sum(after) / n),
        }


def trace_intervals(file, row):
    from perfetto.trace_processor import TraceProcessor

    if hashlib.sha256(file.read_bytes()).hexdigest() != row["trace_sha256"]:
        raise ValueError(f"Hash mismatch for {file}")
    pkg = APPS[row["app"]].package
    with TraceProcessor(trace=str(file)) as tp:
        windows, moves = legacy_input_windows(tp, pkg, DRAG_COUNT)
        # Match the full package first. Android 14's traceWaitQueueLength
        # truncates the counter to 39 characters including the "wq:" prefix.
        track = one(
            tp.query(f"""
                SELECT id FROM counter_track WHERE name IN (
                  SELECT DISTINCT substr('wq:' || substr(name, instr(name, 'inputChannel=') + 13), 1, 39)
                  FROM slice WHERE name GLOB 'startDispatchCycleLocked(inputChannel=* {pkg}/*'
                )
            """),
            f"wait queue in {file}",
        )
        counters = list(
            tp.query(f"SELECT ts, value FROM counter WHERE track_id = {track.id} ORDER BY ts, id")
        )
        return list(intervals(windows, moves, counters))


def check_entry(entry, gesture):
    for field in ("gesture", "moves", "median_move_ms"):
        if str(entry[field]) != str(gesture[field]):
            raise ValueError(f"Dispatch data disagrees with gesture {field}")
    durations = [float(entry[k]) for k in ("mean_before_ms", "mean_wait_ms", "mean_after_ms")]
    if min(durations) < 0 or not math.isclose(sum(durations), float(entry["mean_move_ms"]), abs_tol=0.0021):
        raise ValueError("MOVE interval breakdown does not sum to the mean")
    if not 0 < float(entry["median_wait_ms"]) <= float(entry["p95_wait_ms"]):
        raise ValueError("Invalid wait time percentiles")


def run(root, traces):
    device, rows = validate(root)
    if (
        device["ro.build.version.sdk"] != "34"
        or device.get("input_hz")
        or not set(device["cases"]) & set(DRAGS)
    ):
        raise ValueError("Use an Android 14 run with synchronous drag trials")
    path = root / "dispatch.csv"
    saved = read(path)
    if not saved and traces is None:
        raise ValueError("Pass --traces to compute dispatch.csv")
    by_task = {key(r): r for r in rows}
    gestures = defaultdict(list)
    for gesture in read(root / "gestures.csv"):
        gestures[key(gesture)].append(gesture)
    plan = schedule(device["apps"], device["cases"], device["rounds"], device["seed"])
    result = []
    for i, task in enumerate(plan, 1):
        if task["case"] not in DRAGS:
            continue
        row = by_task[key(task)]
        if traces:
            file = traces / f"{i:03}-{row['case']}-{row['app']}.pftrace"
            details = trace_intervals(file, row)
        else:
            details = saved[len(result) : len(result) + DRAG_COUNT]
        for entry, gesture in zip(details, gestures[key(task)], strict=True):
            check_entry(entry, gesture)
            if not traces and key(entry) != key(row):
                raise ValueError("Dispatch results are out of order")
            result.append({**{k: row[k] for k in IDS}, **entry})
    if saved and saved != [{k: str(v) for k, v in r.items()} for r in result]:
        raise ValueError("Saved dispatch results differ")
    if not saved:
        write(path, result)
    print(f"Validated {len(result)} drags and {sum(int(r['moves']) - 1 for r in result)} MOVE intervals.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--traces", type=Path, help="Read and verify the original Perfetto traces")
    args = parser.parse_args()
    run(args.root, args.traces)
