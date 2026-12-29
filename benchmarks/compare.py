"""Compare isolated Luckin releases. Run on an idle portrait Android device via adb."""

import argparse
import hashlib
import itertools
import json
import math
import os
import random
import re
import subprocess
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from capture import record
from device import (
    APPS,
    HOME,
    LATTE,
    MENU,
    NATIVE_TOP_INSET,
    animations,
    apk,
    display_size,
    move_count,
    paced_swipe,
    shell,
    swipe,
)
from frames import ANIMATED_DRAGS, DEFAULT_SCENARIOS, DRAG_COUNT, DRAGS, SCENARIOS, STARTS, analyze, one
from smoke import landscape

FIRST_PAGE = "BLUE-MING NEW YEAR"
SECOND_PAGE = "LUCKIN DAY"


def schedule(apps, cases, rounds, seed):
    """Balance app position and predecessor with complete blocks of launch permutations."""
    rng = random.Random(seed)
    permutations = list(itertools.permutations(apps))
    plan = []
    for case in cases:
        for index in range(rounds):
            if index % len(permutations) == 0:
                rng.shuffle(permutations)
            order = permutations[index % len(permutations)]
            for position, app in enumerate(order, 1):
                plan.append({"case": case, "round": index + 1, "position": position, "app": app})
    return plan


def tap_point(size):
    # The JVM exposes the tab label. Native exposes the whole tab including its icon.
    # Use the same pixel inside both hit targets.
    return round(640 * size[0] / 1080), int(os.environ.get("LUCKIN_ORDER_Y", round(2280 * size[1] / 2400)))


def metadata(args):
    info = {
        key: shell(f"getprop {key}")
        for key in (
            "ro.build.fingerprint",
            "ro.build.version.sdk",
            "ro.product.model",
            "ro.soc.model",
            "ro.product.cpu.abi",
            "ro.hardware.egl",
            "debug.hwui.renderer",
        )
    }
    size = list(display_size())
    if size[0] >= size[1]:
        raise ValueError("Rotate to portrait first")
    if "account" in args.cases:
        info["account_landscape_px"] = size[::-1]
    if NATIVE_TOP_INSET:
        info["native_portrait_inset_px"] = NATIVE_TOP_INSET
    if getattr(args, "trace_app", False):
        info["trace_app"] = True
    if getattr(args, "monitor", False):
        info["monitor"] = True
    if getattr(args, "input_hz", None):
        if int(info["ro.build.version.sdk"]) < 31:
            raise ValueError("Paced input requires API 31 or newer")
        info["input_hz"] = args.input_hz
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, text=True
    ).strip()
    return dict(
        info,
        revision=revision,
        perfetto=version("perfetto"),
        display_px=size,
        density=shell("wm density"),
        page_size=int(shell("getconf PAGE_SIZE")),
        cpus=int(shell("nproc")),
        period_ns=int(shell("dumpsys SurfaceFlinger --latency | head -1")),
        graphics=shell("dumpsys SurfaceFlinger | grep '^GLES:' | head -1"),
        settings={
            k: shell(f"settings get global {k}")
            for k in ("animator_duration_scale", "window_animation_scale", "transition_animation_scale")
        },
        art="speed",
        apps=args.apps,
        cases=args.cases,
        rounds=args.rounds,
        seed=args.seed,
        apks={name: apk(APPS[name].package) for name in args.apps},
        probe=apk("com.luckin.clone.probe"),
        swipes={case: swipe(case, size) for case in DRAGS if case in args.cases},
        order_tap_px=list(tap_point(size)) if "tap" in args.cases else None,
    )


def prepare(apps):
    for name in apps:
        app = APPS[name]
        app.stop()
        app.clear()
        result = shell(f"cmd package compile -f -m speed {app.package}")
        if result != "Success":
            raise RuntimeError(f"Cannot precompile {name}: {result}")
        try:
            app.launch()
            time.sleep(1)
            app.screen(*HOME, FIRST_PAGE)
        finally:
            app.stop()


def launch_metrics(package, since, log, memory):
    pattern = r"^\s*(\d+\.\d+).*?Fully drawn " + re.escape(package) + r"/\S+?: \+(?:(\d+)s)?(?:(\d+)ms)?\s*$"
    matches = (m for m in re.finditer(pattern, log, re.MULTILINE) if float(m[1]) >= since and (m[2] or m[3]))
    match = one(matches, "Fully drawn log entry")
    pss, rss = one(re.findall(r"TOTAL PSS:\s*(\d+)\s+TOTAL RSS:\s*(\d+)", memory), "PSS/RSS pair")
    return {
        "fully_drawn_ms": int(match[2] or 0) * 1000 + int(match[3] or 0),
        "pss_kib": int(pss),
        "rss_kib": int(rss),
    }


def sample_launch(app, case, trace=None, trace_app=False):
    """Use the same launch and sampling delay in traced and untraced memory tests."""
    warm = case == "warm"
    if warm:
        app.launch()
        time.sleep(1)
        app.screen(*HOME)
        pid = shell(f"pidof {app.package}")
        shell("input keyevent HOME; sleep 1")
    recording = record(trace, app.package if trace_app else None) if trace else nullcontext()
    with recording:
        since = float(shell("date +%s.%N"))
        displayed = app.launch(warm=warm, demo=case == "demo")
        time.sleep(3)
        memory = shell(f"dumpsys meminfo {app.package}")
    if warm and pid != shell(f"pidof {app.package}"):
        raise RuntimeError("Warm launch lost its original process")
    return displayed, since, memory


def launch(app, case, trace, trace_app=False):
    displayed, since, memory = sample_launch(app, case, trace, trace_app)
    log = shell(f"logcat -v epoch -d -s ActivityTaskManager:I | grep -F 'Fully drawn {app.package}/'")
    app.screen(*HOME)
    return dict(displayed_ms=displayed, **launch_metrics(app.package, since, log, memory))


def drag_marker(app, case, forward):
    if case == "account":
        screen = app.screen("Login / Sign Up", "Account")
        x, y = screen.center("Account")
        if x <= y:
            raise RuntimeError("Expected landscape Account")
        return screen.find("Login / Sign Up")[1]
    if case == "pager":
        label = SECOND_PAGE if forward else FIRST_PAGE
        screen = app.screen(*HOME, label)
        if screen.has(FIRST_PAGE if forward else SECOND_PAGE):
            raise RuntimeError("Pager did not settle on one banner")
        return label
    anchor = LATTE if case == "menu" else "Recommend for You"
    screen = app.screen("Home", "Menu", anchor)
    return screen.find(anchor)[1]


def validate_motion(case, initial, current, forward, height):
    if case == "pager":
        if current != (SECOND_PAGE if forward else FIRST_PAGE):
            raise ValueError(f"Unexpected page {current}")
        return
    distance = initial - current
    if forward and distance < height * 0.20:
        raise ValueError(f"{case} failed to scroll forward: {initial} -> {current}")
    if not forward and abs(distance) > height * 0.10:
        raise ValueError(f"{case} failed to return: {initial} -> {current}")


def drags(app, case, trace, size, input_hz=None):
    height = size[0] if case == "account" else size[1]
    if case == "menu":
        app.screen(*HOME).tap("Menu")
        time.sleep(1.4)
        app.screen(*MENU)
    initial = drag_marker(app, case, False)

    def move(index, *, warmup=False):
        forward = index % 2 == 0
        duration = 600 if warmup and not forward and case != "pager" else 850
        command = swipe(case, size, not forward, duration)
        if input_hz and not warmup:
            paced_swipe(app, command, input_hz)
            time.sleep(0.95)
        else:
            shell(command + "; sleep 0.95")
        marker = drag_marker(app, case, forward)
        validate_motion(case, initial, marker, forward, height)
        return marker

    # Precompose the next cards/page in both directions. Return to the same starting point.
    move(0, warmup=True)
    reset = move(1, warmup=True)
    if case == "account":
        initial = reset
    markers = []
    with record(trace):
        time.sleep(1.5)
        for index in range(DRAG_COUNT):
            markers.append(move(index))
            time.sleep(0.35)
    return [
        {"anchor_before": initial if i == 0 else markers[i - 1], "anchor_after": m}
        for i, m in enumerate(markers)
    ]


def interaction(app, case, trace, size, input_hz=None):
    app.launch()
    time.sleep(1)
    pid = shell(f"pidof {app.package}")
    home = app.screen(*HOME, FIRST_PAGE)
    if case in ("tap", "account"):
        home.tap("Account")
        time.sleep(1.3)
    if case == "account":
        app.screen("Guest User", "Account")
        with landscape():
            time.sleep(0.5)
            markers = drags(app, case, trace, size)
    elif case == "tap":
        x, y = tap_point(size)
        left, top, right, bottom = app.screen("Guest User", "Order").portrait_hitbox("Order")
        if not (left <= x < right and top <= y < bottom):
            raise ValueError(f"Calibrate the shared Order tap point for this display: {x}, {y}")
        with record(trace):
            shell(f"sleep 1; input tap {x} {y}; sleep 1")
        app.screen("My Orders", "No Orders Yet")
        markers = []
    else:
        markers = drags(app, case, trace, size, input_hz)
    if pid != shell(f"pidof {app.package}"):
        raise RuntimeError(f"Process changed during {case}")
    return markers


def conditions(period):
    state = shell(
        "dumpsys battery | grep -E '^  (level|temperature|status):'; "
        "dumpsys thermalservice | grep 'Thermal Status:'; "
        "echo saver: $(settings get global low_power); "
        "echo period: $(dumpsys SurfaceFlinger --latency | head -1)"
    )

    def value(label):
        return int(one(re.findall(rf"^ *{label}: (\d+)$", state, re.MULTILINE), label))

    if value("period") != period or value("saver") != 0:
        raise RuntimeError("Refresh rate or battery saver changed")
    result = {
        "thermal_status": value("Thermal Status"),
        "battery_pct": value("level"),
        "battery_deci_c": value("temperature"),
        "battery_status": value("status"),
    }
    if result["thermal_status"] >= 3:
        raise RuntimeError(f"Severe thermal throttling. Allow the phone to cool: {result}")
    return result


def trial(task, trace, device):
    name, case = task["app"], task["case"]
    app = APPS[name]
    markers, metrics = [], {}
    app.stop()
    state = conditions(device["period_ns"]) if device.get("monitor") else {}
    try:
        if case in STARTS:
            metrics = launch(app, case, trace, device.get("trace_app", False))
        else:
            markers = interaction(app, case, trace, device["display_px"], device.get("input_hz"))
    finally:
        app.stop()
    result, gestures = analyze(trace, name, case, period=device["period_ns"])
    details = [dict(**gesture, **marker) for gesture, marker in zip(gestures, markers, strict=True)]
    if "input_hz" in device and any(g["moves"] != move_count(device["input_hz"]) for g in details):
        raise ValueError("Paced MOVE count differs from the trace")
    return dict(
        **task,
        **state,
        trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),
        **metrics,
        **result,
        gestures=details,
    )


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def run(args):
    root = args.out
    traces = root / "traces"
    traces.mkdir(parents=True, exist_ok=args.resume)
    spec = root / "device.json"
    device = metadata(args)
    plan = schedule(args.apps, args.cases, args.rounds, args.seed)
    if args.resume:
        if json.loads(spec.read_text()) != device:
            raise RuntimeError("Device, APKs or run settings changed. Start a fresh run.")
    else:
        write_json(spec, device)
    prepare(args.apps)
    time.sleep(1)  # Let the last warm-up surface disappear before tracing.
    for i, task in enumerate(plan, 1):
        name = f"{i:03}-{task['case']}-{task['app']}"
        trace = traces / f"{name}.pftrace"
        row = traces / f"{name}.json"
        if row.exists():
            previous = json.loads(row.read_text())
            if (
                any(previous.get(k) != v for k, v in task.items())
                or previous["trace_sha256"] != hashlib.sha256(trace.read_bytes()).hexdigest()
            ):
                raise ValueError(f"Invalid previous trial {name}")
            continue
        print(f"{datetime.now(timezone.utc).isoformat()} {name} of {len(plan)}", flush=True)
        if trace.exists():
            trace.rename(trace.with_suffix(f".rejected-{time.time_ns()}.pftrace"))
        try:
            result = trial(task, trace, device)
        except Exception as exc:
            with (root / "failures.log").open("a") as log:
                print(name, str(exc)[:500], file=log)
            raise
        print({k: v for k, v in result.items() if k not in ("trace_sha256", "gestures")}, flush=True)
        write_json(row, result)
    if metadata(args) != device:
        raise RuntimeError("Device or APK metadata changed during measurement")
    from report import export

    export(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apps", choices=APPS, nargs="+", default=["jvm", "native"])
    parser.add_argument(
        "--cases",
        choices=SCENARIOS,
        nargs="+",
        default=list(DEFAULT_SCENARIOS),
        help="The optional account drag rotates to landscape and restores portrait.",
    )
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument(
        "--input-hz", type=int, help="Pace MOVE events with the probe for animated drag trials"
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pilot", action="store_true", help="Allow a partial block for a trial run")
    parser.add_argument("--animations", action="store_true", help="Temporarily set animator scale to 1")
    parser.add_argument(
        "--monitor", action="store_true", help="Check refresh, thermal and battery state before each trial"
    )
    parser.add_argument(
        "--trace-app", action="store_true", help="Enable additional app trace sections at launch"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--resume", action="store_true", help="Continue an interrupted run with the same inputs"
    )
    args = parser.parse_args()
    if args.input_hz is not None and (
        not 30 <= args.input_hz <= 120 or set(args.cases) - set(ANIMATED_DRAGS)
    ):
        parser.error("--input-hz requires 30 to 120 Hz and --cases home menu pager or a subset")
    if args.trace_app and set(args.cases) - set(STARTS):
        parser.error("--trace-app is for startup diagnostics only. Specify --cases cold warm")
    if len(set(args.apps)) != len(args.apps) or len(set(args.cases)) != len(args.cases):
        parser.error("Supply unique app and scenario names")
    count = math.factorial(len(args.apps))
    if args.rounds <= 0 or (args.rounds % count and not args.pilot):
        parser.error(f"Use a positive multiple of {count} rounds for complete blocks")
    with animations(args.animations):
        run(args)
