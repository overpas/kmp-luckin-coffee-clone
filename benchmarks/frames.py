"""Analyze delivered input, scheduled app CPU and completed display frames for either Android host."""

import math
from statistics import median

from device import APPS

STARTS = ("demo", "cold", "warm")
ANIMATED_DRAGS = ("home", "menu", "pager")
DRAGS = ANIMATED_DRAGS + ("account",)
DEFAULT_SCENARIOS = STARTS + ANIMATED_DRAGS + ("tap",)
SCENARIOS = DEFAULT_SCENARIOS + ("account",)
NS = 1_000_000
DRAG_COUNT = 4


def ms(ns):
    return round(ns / NS, 3)


def check_period(expected, low, high):
    # VSP-period is an estimate. The 60 Hz emulator reported 16,666,665 and
    # 16,666,666 ns within a single trace. Allow 1 microsecond of clock variation.
    if low is None or high is None or not expected - 1000 <= low <= high <= expected + 1000:
        raise ValueError(f"Expected refresh period {expected} ± 1000 ns, got {low}..{high}")


def check_display(tp, period):
    timing = one(
        tp.query("""
        SELECT min(c.value) AS low, max(c.value) AS high
        FROM counter c JOIN counter_track t ON c.track_id = t.id
        WHERE t.name GLOB 'VSP-period *' AND c.value > 0
    """),
        "display period",
    )
    if timing.low is not None:
        check_period(period, timing.low, timing.high)
        return
    # Android 14 on redfin emits mode counters on transitions only. Check
    # every recorded transition and independently verify the cadence of the
    # *expected display* frames, including when a trace has no mode change.
    changes = list(
        tp.query("""
        SELECT DISTINCT c.value AS period
        FROM counter c JOIN counter_track t ON c.track_id = t.id
        WHERE (t.name = 'VsyncPeriod' OR t.name GLOB 'VSP-setPeriod *'
            OR t.name GLOB 'VSR-startPeriodTransition *') AND c.value > 0
    """)
    )
    for change in changes:
        check_period(period, change.period, change.period)
    expected = [
        r.ts
        for r in tp.query("""
        SELECT DISTINCT ts FROM expected_frame_timeline_slice
        WHERE layer_name IS NULL ORDER BY ts
    """)
    ]
    check_cadence(period, expected)


def check_cadence(period, expected):
    from itertools import pairwise

    # Display timestamps on the Pixel 5 drift by tens of microseconds. A
    # sleeping compositor also leaves gaps between runs of scheduled frames.
    gaps = [b - a for a, b in pairwise(expected) if b - a < 1.75 * period]
    if len(gaps) < 10 or abs(median(gaps) - period) > 0.03 * period:
        raise ValueError(f"Cannot verify scheduled display cadence at {period} ns")
    for i in range(0, len(gaps) - 9, 5):
        if abs(median(gaps[i : i + 10]) - period) > 0.03 * period:
            raise ValueError(f"Display cadence changed from {period} ns")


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


def cpu(tp, pkg, frames, windows, *, require_render=True):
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
    if require_render and (len(observed) != len(windows) or not totals["main"] or not totals["render"]):
        raise ValueError(f"Missing scheduler data for {pkg}")
    return totals


def launch_stages(tp, pkg, launch, first, totals):
    """Partition the wall clock at Android activity callbacks and first submission."""
    callbacks = list(
        tp.query(f"""
        SELECT s.name, s.ts, s.dur
        FROM slice s JOIN thread_track tr ON tr.id = s.track_id
        JOIN thread t USING (utid) JOIN process p USING (upid)
        WHERE p.name = '{pkg}' AND t.tid = p.pid
          AND s.ts BETWEEN {launch.ts} AND {first.presented}
          AND (s.name IN ('activityDestroy', 'activityStart', 'activityResume')
               OR s.name GLOB 'performDestroy:*')
          AND s.dur >= 0
    """)
    )

    def callback(name):
        return one((s for s in callbacks if s.name == name), name)

    start, resume = callback("activityStart"), callback("activityResume")
    end = resume.ts + resume.dur
    if not launch.ts <= start.ts <= resume.ts <= end <= first.submitted:
        raise ValueError("Unexpected startup callback order")
    destroyed = destroy_cpu = perform = 0
    if launch.startup_type == "warm":
        previous = callback("activityDestroy")
        if previous.ts + previous.dur > start.ts:
            raise ValueError("Overlapping activity destruction and start")
        destroyed = previous.dur
        inner = one((s for s in callbacks if s.name.startswith("performDestroy:")), "performDestroy")
        if not previous.ts <= inner.ts <= inner.ts + inner.dur <= previous.ts + destroyed:
            raise ValueError("performDestroy is outside activityDestroy")
        perform = inner.dur
        times = cpu(tp, pkg, [first], [(previous.ts, previous.ts + destroyed)], require_render=False)
        destroy_cpu = times["main"]
    return {
        "before_start_ms": ms(start.ts - launch.ts),
        "destroy_within_before_start_ms": ms(destroyed),
        "perform_destroy_ms": ms(perform),
        "destroy_main_cpu_ms": ms(destroy_cpu),
        "start_through_resume_ms": ms(end - start.ts),
        "resume_to_submit_ms": ms(first.submitted - end),
        "submit_to_present_ms": ms(first.presented - first.submitted),
        **{key + "_cpu_ms": ms(value) for key, value in totals.items()},
    }


def skiko_stages(tp, pkg, launch, first):
    """Measure the native first frame in a separate run with app tracing enabled."""
    labels = {
        "Skiko:initEGL": "init_egl_ms",
        "Skiko:attachEGL": "attach_egl_ms",
        "Skiko:record": "record_ms",
        "Skiko:replay": "replay_ms",
        "Skiko:submit": "submit_ms",
    }
    keys = (*labels.values(), "submit_cpu_ms", "next_10_submit_median_ms")
    if first.worker == "RenderThread":
        return dict.fromkeys(keys, "")
    sections = list(
        tp.query(f"""
        SELECT s.name, s.ts, s.dur, t.utid, t.tid = p.pid AS main
        FROM slice s JOIN thread_track tr ON tr.id = s.track_id
        JOIN thread t USING (utid) JOIN process p USING (upid)
        WHERE p.name = '{pkg}' AND s.name GLOB 'Skiko:*'
          AND s.ts >= {launch.ts} AND s.dur > 0
        ORDER BY s.ts
    """)
    )
    result = {}
    for label, key in labels.items():
        event = one((s for s in sections if s.name == label and s.ts < first.submitted), label)
        expected_thread = event.main if label == "Skiko:record" else event.utid == first.utid
        if not expected_thread or event.ts + event.dur > first.submitted:
            raise ValueError(f"Unexpected first frame {label} section")
        result[key] = ms(event.dur)
        if label == "Skiko:submit":
            window = [(event.ts, event.ts + event.dur)]
            times = cpu(tp, pkg, [first], window, require_render=False)
            if not 0 < times["render"] <= event.dur:
                raise ValueError("Invalid submit worker CPU time")
            result["submit_cpu_ms"] = ms(times["render"])
    later = [
        s.dur
        for s in sections
        if s.name == "Skiko:submit" and s.utid == first.utid and s.ts > first.submitted
    ][:10]
    if len(later) != 10:
        raise ValueError("Missing later Skiko submissions")
    result["next_10_submit_median_ms"] = ms(median(later))
    return result


def startup(tp, app, case, frames, stages=None, trace_app=False):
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
    if stages is not None:
        stages.update(launch_stages(tp, pkg, launch, first, totals))
        if trace_app:
            stages.update(skiko_stages(tp, pkg, launch, first))
    return {
        "renderer": key,
        "startup_ms": ms(launch.dur),
        "report_call_ms": ms(reported - launch.ts),
        "first_submit_ms": ms(first.submitted - launch.ts),
        "first_present_ms": ms(first.presented - launch.ts),
        "cpu_to_present_ms": ms(sum(totals.values())),
    }


def dispatch_windows(times, count):
    # Android 14 does not name individual actions. Each scripted, single-
    # pointer input is an isolated burst. Require a separate dispatch to
    # this app for every motion and split only across the known idle gaps.
    groups = []
    for t in times:
        if not groups or t - groups[-1][-1] > 500 * NS:
            groups.append([])
        if groups[-1] and t <= groups[-1][-1]:
            raise ValueError("Non-increasing dispatch times")
        groups[-1].append(t)
    if len(groups) != count or any(len(group) < 2 for group in groups):
        raise ValueError(f"Unexpected motion bursts: {[len(group) for group in groups]}")
    windows = [(group[0], group[-1]) for group in groups]
    moves = [t for group in groups for t in group[1:-1]]
    return windows, moves


def legacy_input_windows(tp, pkg, count):
    # startDispatchCycleLocked is also used for finishing input. Only keep
    # invocations inside InputDispatcher's initial motion dispatch.
    events = list(
        tp.query(f"""
        WITH delivered AS (
          SELECT a.id AS motion, s.ts
          FROM slice s CROSS JOIN ancestor_slice(s.id) a
          WHERE s.name GLOB 'startDispatchCycleLocked(inputChannel=* {pkg}/*'
            AND a.name = 'dispatchMotionLocked'
        )
        SELECT s.id, COUNT(d.ts) AS sent, MIN(d.ts) AS ts
        FROM slice s LEFT JOIN delivered d ON d.motion = s.id
        WHERE s.name = 'dispatchMotionLocked'
        GROUP BY s.id ORDER BY s.ts
    """)
    )
    if not events or any(e.sent != 1 for e in events):
        raise ValueError(f"Missing or ambiguous motion dispatch for {pkg}")
    windows, moves = dispatch_windows([e.ts for e in events], count)
    # Cross-check the edges against SurfaceFlinger's independent touch
    # boost signal. Its delayed reset is never used as the UP timestamp.
    states = list(
        tp.query("""
        SELECT c.ts, c.value FROM counter c JOIN counter_track t ON c.track_id = t.id
        WHERE t.name = 'TouchState' ORDER BY c.ts
    """)
    )
    if [s.value for s in states] != [1, 0] * count:
        raise ValueError("TouchState does not match the scripted gestures")
    for (begin, end), on, off in zip(windows, states[::2], states[1::2], strict=True):
        if abs(on.ts - begin) > 50 * NS or not end <= off.ts < end + 500 * NS:
            raise ValueError("TouchState and gesture dispatch disagree")
    return windows, moves


def input_windows(tp, pkg, count):
    events = list(
        tp.query(f"""
        SELECT ts, name FROM slice
        WHERE name GLOB 'publishMotionEvent(* {pkg}/*' ORDER BY ts
    """)
    )
    if not events:
        return legacy_input_windows(tp, pkg, count)
    edges = [
        (e.ts, e.name.rsplit("action=", 1)[-1].rstrip(")"))
        for e in events
        if not e.name.endswith("action=MOVE)")
    ]
    if [edge for _, edge in edges] != ["DOWN", "UP"] * count:
        raise ValueError(f"Unexpected input for {pkg}: {edges}")
    moves = [e.ts for e in events if e.name.endswith("action=MOVE)")]
    return [(start, end) for (start, _), (end, _) in zip(edges[::2], edges[1::2], strict=True)], moves


def quiet_response(app, frames, start):
    # Account has no infinite transitions once its entrance settles. Reject busy windows.
    if any(start - 100 * NS <= f.presented < start for f in frames):
        raise ValueError("Account was still rendering before DOWN")
    first = next((f for f in frames if f.presented >= start), None)
    if first is None:
        raise ValueError("No app presentation after DOWN")
    key = renderer([first], app)
    if first.submitted < start or first.presented - start > 1_000 * NS:
        raise ValueError("Input response is ambiguous or missing")
    return {
        "renderer": key,
        "submit_ms": ms(first.submitted - start),
        "queue_to_display_ms": ms(first.presented - first.submitted),
        "response_ms": ms(first.presented - start),
    }


def drag_stats(windows, moves, frames):
    # Keep offline CSV validation usable with macOS's system Python 3.9.
    from itertools import pairwise

    active, gaps, details = [], [], []
    for index, (begin, end) in enumerate(windows, 1):
        group = [f for f in frames if begin <= f.presented < end]
        events = [t for t in moves if begin <= t < end]
        if len(events) < 2 or len(group) < 2 or not 750 * NS <= end - begin <= 1100 * NS:
            raise ValueError(f"Invalid 850 ms gesture {index} ({len(events)} moves, {len(group)} frames)")
        delays = [b.presented - a.presented for a, b in pairwise(group)]
        inputs = [b - a for a, b in pairwise(events)]
        # On an animated screen the next frame may already be in flight.
        # Even a fresh submission may belong to an unrelated animation.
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


def scroll(tp, app, frames, windows, moves, *, quiet=False, period=None):
    active, gaps, details = drag_stats(windows, moves, frames)
    if quiet:
        for begin, _ in windows:
            quiet_response(app, frames, begin)
    key = renderer(active, app)
    pkg = APPS[app].package
    times = cpu(tp, pkg, active, windows)
    duration = sum(end - begin for begin, end in windows)
    n = len(active)
    # First DOWN follows 1.5 s without input. Use a 1 s interior interval.
    start = windows[0][0]
    idle_window = [(start - 1200 * NS, start - 200 * NS)]
    idle = [f for f in frames if idle_window[0][0] <= f.presented < idle_window[0][1]]
    if quiet and idle:
        raise ValueError("Account presented frames during the idle baseline")
    if not quiet and renderer(idle, app) != key:
        raise ValueError("Missing animated baseline")
    idle_times = cpu(tp, pkg, idle or active, idle_window, require_render=not quiet)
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
    if period:
        row["gaps_over_1_5_periods"] = sum(2 * gap > 3 * period for gap in gaps)
    return row, details


def analyze(file, app, case, drag_count=DRAG_COUNT, period=None, stages=None, trace_app=False):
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
            check_display(tp, period)
        frames = display_frames(tp, pkg)
        if case in STARTS:
            return startup(tp, app, case, frames, stages, trace_app), []
        if case == "tap":
            windows, moves = input_windows(tp, pkg, 1)
            if moves:
                raise ValueError("Unexpected MOVE during tap")
            return quiet_response(app, frames, windows[0][0]), []
        if case not in DRAGS:
            raise ValueError(case)
        windows, moves = input_windows(tp, pkg, drag_count)
        return scroll(tp, app, frames, windows, moves, quiet=case == "account", period=period)
