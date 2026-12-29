"""Analyze delivered input, scheduled app CPU and completed display frames for either Android host."""

import math
from itertools import pairwise
from statistics import median

from device import APPS

STARTS = ("demo", "cold", "warm")
DRAGS = ("home", "menu", "pager")
SCENARIOS = STARTS + DRAGS + ("tap",)
NS = 1_000_000
DRAG_COUNT = 4


def ms(ns):
    return round(ns / NS, 3)


def check_period(expected, low, high):
    # VSP-period is an estimate. The 60 Hz emulator reported 16,666,665 and
    # 16,666,666 ns within a single trace. Allow 1 microsecond of clock variation.
    if low is None or high is None or not expected - 1000 <= low <= high <= expected + 1000:
        raise ValueError(f"Expected refresh period {expected} ± 1000 ns, got {low}..{high}")


def one(rows, what):
    rows = list(rows)
    if len(rows) != 1:
        raise ValueError(f"Expected one {what}, got {len(rows)}")
    return rows[0]


def display_frames(tp, package):
    # Both launchers use BLAST. A single acquire may be nested in two queueBuffer calls.
    # Keep the outer start, then match the frame number *and* SurfaceFlinger commit.
    # Match the activity layer only, excluding the splash screen and system layers.
    frames = list(
        tp.query(f"""
        WITH queued AS (
          SELECT CAST(substr(s.name, instr(s.name, 'frame=') + 6) AS INTEGER) AS number,
                 MIN(CASE WHEN a.name = 'queueBuffer' THEN a.ts END) AS submitted,
                 MAX(a.name = 'eglSwapBuffers') AS egl,
                 t.utid, t.name AS worker, t.tid = p.pid AS main
          FROM slice s JOIN thread_track tr ON tr.id = s.track_id
          JOIN thread t USING (utid) JOIN process p USING (upid)
          CROSS JOIN ancestor_slice(s.id) a
          WHERE p.name = '{package}' AND s.name GLOB 'acquireNextBufferLocked - *Activity*frame=[0-9]*'
          GROUP BY s.id
        ), latched AS (
          SELECT CAST(substr(s.name, instr(s.name, ' - ') + 3) AS INTEGER) AS number,
                 CAST(substr(c.name, 8) AS INTEGER) AS token, s.ts AS latched
          FROM slice s CROSS JOIN ancestor_slice(s.id) c
          WHERE (s.name GLOB 'latchBuffer {package}/* - [0-9]*'
              OR s.name GLOB 'latchBuffer VRI-{package}/* - [0-9]*')
            AND c.name GLOB 'commit [0-9]*'
        )
        SELECT l.number, q.submitted, l.latched, a.ts + a.dur AS presented,
               q.utid, q.egl, q.worker, q.main
        FROM latched l LEFT JOIN queued q USING (number)
        JOIN actual_frame_timeline_slice a ON a.display_frame_token = l.token
        -- An old task can latch a final buffer as the next task starts. Its frame
        -- number can be reused later, but it predates every queued app buffer here.
        WHERE l.latched >= (SELECT min(submitted) FROM queued)
          AND a.layer_name IS NULL AND a.dur > 0
          AND a.present_type IN ('Early Present', 'On-time Present', 'Late Present')
        ORDER BY presented
    """)
    )
    if not frames:
        raise ValueError(f"No completed display frames for {package}")
    return frames


def renderer(frames, app):
    if not frames:
        raise ValueError("No frames in the measured window")
    if any(f.submitted is None or not f.submitted <= f.latched <= f.presented for f in frames):
        raise ValueError("Incomplete or inconsistent buffer submission")
    if len({f.presented for f in frames}) != len(frames) or len({f.number for f in frames}) != len(frames):
        raise ValueError("Ambiguous buffer submission")
    if APPS[app].renderer == "hwui" and all(f.worker == "RenderThread" for f in frames):
        return "hwui"
    if APPS[app].renderer == "gl-worker" and all(
        f.egl and not f.main and f.worker != "RenderThread" for f in frames
    ):
        return "gl-worker"
    raise ValueError(f"Unexpected renderer for {app}: { {(f.worker, f.egl) for f in frames} }")


def cpu(tp, pkg, frames, windows):
    times = ",".join(f"({begin},{end})" for begin, end in windows)
    workers = ",".join(str(t) for t in {f.utid for f in frames})
    totals = {"main": 0, "render": 0, "other": 0}
    observed = set()
    for row in tp.query(f"""
        WITH win(t0, t1) AS (VALUES {times})
        SELECT t0, CASE WHEN t.tid = p.pid THEN 'main'
                        WHEN t.utid IN ({workers}) THEN 'render'
                        ELSE 'other' END AS kind,
               SUM(MIN(t1, s.ts + s.dur) - MAX(t0, s.ts)) AS elapsed
        FROM sched_slice s JOIN thread t USING (utid) JOIN process p USING (upid)
        JOIN win ON s.ts < t1 AND s.ts + s.dur > t0
        WHERE s.dur > 0 AND p.name = '{pkg}'
        GROUP BY t0, kind
    """):
        observed.add(row.t0)
        totals[row.kind] += row.elapsed
    if len(observed) != len(windows) or not totals["main"] or not totals["render"]:
        raise ValueError(f"Missing scheduler data for {pkg}")
    return totals


def startup(tp, app, case, frames):
    pkg = APPS[app].package
    launch = one(
        tp.query(f"""
        INCLUDE PERFETTO MODULE android.startup.startups;
        SELECT ts, dur, startup_type FROM android_startups WHERE package = '{pkg}'
    """),
        "startup",
    )
    expected = "warm" if case == "warm" else "cold"
    if launch.startup_type != expected:
        raise ValueError(f"Expected {expected} startup, found {launch.startup_type}")
    # Some Android releases delay the ActivityManager log until after first display.
    reported = one(
        tp.query(f"""
        SELECT ts FROM slice WHERE name GLOB 'reportFullyDrawn() for {{{pkg}/*'
    """),
        "reportFullyDrawn call",
    ).ts
    first = next(f for f in frames if f.presented >= launch.ts)
    key = renderer([first], app)
    if min(reported, first.submitted) < launch.ts:
        raise ValueError("Unexpected activity buffer or launch marker before start")
    totals = cpu(tp, pkg, [first], [(launch.ts, first.presented)])
    return {
        "renderer": key,
        "startup_ms": ms(launch.dur),
        "report_call_ms": ms(reported - launch.ts),
        "first_submit_ms": ms(first.submitted - launch.ts),
        "first_present_ms": ms(first.presented - launch.ts),
        "cpu_to_present_ms": ms(sum(totals.values())),
    }


def input_windows(tp, pkg, count):
    events = list(
        tp.query(f"""
        SELECT ts, name FROM slice
        WHERE name GLOB 'publishMotionEvent(* {pkg}/*' ORDER BY ts
    """)
    )
    edges = [
        (e.ts, e.name.rsplit("action=", 1)[-1].rstrip(")"))
        for e in events
        if not e.name.endswith("action=MOVE)")
    ]
    if [edge for _, edge in edges] != ["DOWN", "UP"] * count:
        raise ValueError(f"Unexpected input for {pkg}: {edges}")
    moves = [e.ts for e in events if e.name.endswith("action=MOVE)")]
    return [(start, end) for (start, _), (end, _) in zip(edges[::2], edges[1::2], strict=True)], moves


def tap(app, frames, start):
    # Account has no infinite transitions once its entrance settles. Reject busy windows.
    if any(start - 100 * NS <= f.presented < start for f in frames):
        raise ValueError("Account was still rendering before the tap")
    first = next((f for f in frames if f.presented >= start), None)
    if first is None:
        raise ValueError("No app presentation after tap")
    key = renderer([first], app)
    if first.submitted < start or first.presented - start > 1_000 * NS:
        raise ValueError("Tap response is ambiguous or missing")
    return {
        "renderer": key,
        "submit_ms": ms(first.submitted - start),
        "queue_to_display_ms": ms(first.presented - first.submitted),
        "response_ms": ms(first.presented - start),
    }


def drag_stats(windows, moves, frames):
    active, gaps, details = [], [], []
    for index, (begin, end) in enumerate(windows, 1):
        group = [f for f in frames if begin <= f.presented < end]
        events = [t for t in moves if begin <= t < end]
        if len(events) < 2 or len(group) < 2 or not 750 * NS <= end - begin <= 1100 * NS:
            raise ValueError(f"Invalid 850 ms gesture {index} ({len(events)} moves, {len(group)} frames)")
        delays = [b.presented - a.presented for a, b in pairwise(group)]
        inputs = [b - a for a, b in pairwise(events)]
        # These screens are animating before DOWN. Distinguish an already-queued frame
        # from a fresh submission. Neither proves when scroll content first changed.
        fresh = next((f for f in group if f.submitted is not None and f.submitted >= begin), None)
        if fresh is None:
            raise ValueError(f"No new submission during drag {index}")
        active.extend(group)
        gaps.extend(delays)
        details.append(
            {
                "gesture": index,
                "duration_ms": ms(end - begin),
                "frames": len(group),
                "first_present_ms": ms(group[0].presented - begin),
                "first_new_present_ms": ms(fresh.presented - begin),
                "already_queued": int(group[0] is not fresh),
                "moves": len(events),
                "median_move_ms": ms(median(inputs)),
                "move_gaps_over_25_ms": sum(t > 25 * NS for t in inputs),
                "max_gap_ms": ms(max(delays)),
                "gaps_over_25_ms": sum(t > 25 * NS for t in delays),
            }
        )
    return active, gaps, details


def scroll(tp, app, frames, windows, moves):
    active, gaps, details = drag_stats(windows, moves, frames)
    key = renderer(active, app)
    pkg = APPS[app].package
    times = cpu(tp, pkg, active, windows)
    duration = sum(end - begin for begin, end in windows)
    n = len(active)
    # First DOWN follows 1.5 s of animation without input. Use a 1 s interior interval.
    start = windows[0][0]
    idle_window = [(start - 1200 * NS, start - 200 * NS)]
    idle = [f for f in frames if idle_window[0][0] <= f.presented < idle_window[0][1]]
    if renderer(idle, app) != key:
        raise ValueError("Missing animated baseline")
    idle_times = cpu(tp, pkg, idle, idle_window)
    row = dict(
        renderer=key,
        active_ms=ms(duration),
        frames=n,
        fps=round(n * 1e9 / duration, 3),
        first_present_ms=round(median(g["first_present_ms"] for g in details), 3),
        first_new_present_ms=round(median(g["first_new_present_ms"] for g in details), 3),
        gaps=len(gaps),
        gaps_over_25_ms=sum(g > 25 * NS for g in gaps),
        gap_p50_ms=ms(median(gaps)),
        gap_p95_ms=ms(sorted(gaps)[math.ceil(len(gaps) * 0.95) - 1]),
        cpu_ms_per_frame=ms(sum(times.values()) / n),
        cpu_ms_per_s=round(sum(times.values()) * 1000 / duration, 3),
        **{key + "_cpu_ms_per_frame": ms(value / n) for key, value in times.items()},
        idle_frames=len(idle),
        idle_cpu_ms_per_s=ms(sum(idle_times.values())),
    )
    return row, details


def analyze(file, app, case, drag_count=DRAG_COUNT, period=None):
    from perfetto.trace_processor import TraceProcessor

    pkg = APPS[app].package
    with TraceProcessor(trace=str(file)) as tp:
        loss = [
            row.name
            for row in tp.query(
                "SELECT name FROM stats WHERE severity IN ('error', 'data_loss') AND value > 0"
            )
        ]
        if loss:
            raise ValueError(f"Incomplete trace {file}: {loss}")
        if period:
            timing = one(
                tp.query("""
                SELECT min(c.value) AS low, max(c.value) AS high
                FROM counter c JOIN counter_track t ON c.track_id = t.id
                WHERE t.name GLOB 'VSP-period *' AND c.value > 0
            """),
                "display period",
            )
            check_period(period, timing.low, timing.high)
        frames = display_frames(tp, pkg)
        if case in STARTS:
            return startup(tp, app, case, frames), []
        if case == "tap":
            windows, moves = input_windows(tp, pkg, 1)
            if moves:
                raise ValueError("Unexpected MOVE during tap")
            return tap(app, frames, windows[0][0]), []
        if case not in DRAGS:
            raise ValueError(case)
        windows, moves = input_windows(tp, pkg, drag_count)
        return scroll(tp, app, frames, windows, moves)
