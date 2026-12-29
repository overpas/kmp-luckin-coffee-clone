# Comparing Luckin Coffee on Android

[Pixel 5 results](results/pixel5-api34/README.md) · [Emulator results](results/arm64-api36/README.md) · [Android build](../androidNative/README.md)

The benchmark exercises the same catalog, animations, Navigation Compose graph and
shopping controls on each host. Its launch, memory, frame and CPU measurements follow
the approach used for the Android Native experiments with Now in Android. The two
primary packages are `jvm` and `native`. The optional controls help separate a toolchain
upgrade from a change in the Android Native libraries.

| Key | Build | Application ID |
|---|---|---|
| `jvm` | Current Android release on ART | `com.luckin.clone.benchmark` |
| `native` | Kotlin/Native, public Compose alpha with both host fixes | `com.luckin.clone.nativeapp.benchmark` |
| `local` | Same native build with a local Compose and Skiko overlay and both fixes | `com.luckin.clone.nativeapp.local.benchmark` |
| `legacy` | Upstream dependency versions with the same measurement controls and release shrinking | `com.luckin.clone.legacy.benchmark` |

## Reproduce

Use a dedicated, unlocked, portrait Android device with adb. The capture and SQL
were tested on a 60 Hz, 1080 × 2400 Android 16 ARM64 emulator and a 90 Hz,
1080 × 2340 Pixel 5 on Android 14. The swipe positions,
tab hit areas, Perfetto events and SurfaceFlinger naming conventions depend on the device.
Check these before interpreting a run on another configuration. Keep the screen awake
and leave the device alone during collection. Use JDK 21 and Python 3.10 or later.
The first Perfetto analysis downloads its trace processor.

From the project root run

```sh
python3 scripts/prepare-android-native.py
python3 -m venv benchmarks/.venv
source benchmarks/.venv/bin/activate
python -m pip install -r benchmarks/requirements.txt
python -m unittest discover -s benchmarks

python benchmarks/build.py
adb install -r build/distributions/luckin-jvm-benchmark.apk
adb install -r build/distributions/luckin-native-benchmark.apk
adb install -r build/distributions/luckin-probe.apk
python benchmarks/smoke.py --animations --rotate --out benchmarks/runs/smoke
python benchmarks/compare.py --animations --rounds 6 --out benchmarks/runs/pair
python benchmarks/report.py benchmarks/runs/pair --traces benchmarks/runs/pair/traces
python benchmarks/apks.py build/distributions --device benchmarks/runs/pair/device.json \
    --out benchmarks/runs/pair/apks.json
```

In a VM using Android Bridge, first check `android-bridge status`. Prefix adb commands
and the smoke, fling and compare commands with `android-bridge run`. Run Gradle,
the APK builder and analysis in the VM. For example

```sh
android-bridge run benchmarks/.venv/bin/python benchmarks/compare.py \
    --animations --apps jvm native --out benchmarks/runs/pair-bridge
```

The runner clears **only the selected benchmark packages**, requests ART `speed`
compilation and launches each once before recording. It requires animator duration scale
1× so the JVM and native animations run together. `--animations` changes it temporarily
and restores its previous value on exit. Window and transition animation scales stay
unchanged. The optional `--rotate` smoke check restores the initial orientation mode.

The separate [UI probe](probe/src/main/java/com/luckin/clone/probe/Snapshot.java)
reads visible text and bounds from the specified Luckin window. It lives outside the
measured APKs. It avoids waiting for an endlessly animating UI to become idle.
Neither a probe call nor screenshot capture runs inside a timed drag.

### Pixel 5 over USB

On the stock Android 14 Pixel 5 at 440 dpi with gesture navigation, the Native
accessibility bounds were 136 pixels below the drawn controls in portrait.
This matched the cutout height. The following calibration shifts just the
driver's Native taps. It keeps raw scroll anchors and uses the same Order
tap at (640, 2213) in both builds. Check the coordinates again if the
display or system bars change.

With Android Bridge, confirm the USB model with `android-bridge status` and
use `android-bridge run --usb` for device commands, including APK installs.
Run these commands after installing the benchmark packages and probe.

```sh
export LUCKIN_NATIVE_TOP_INSET=136 LUCKIN_ORDER_Y=2213
android-bridge run --usb benchmarks/.venv/bin/python benchmarks/smoke.py --rotate --animations
android-bridge run --usb benchmarks/.venv/bin/python benchmarks/compare.py \
    --monitor --animations --rounds 6 --out benchmarks/runs/pixel-pair
benchmarks/.venv/bin/python benchmarks/report.py benchmarks/runs/pixel-pair \
    --traces benchmarks/runs/pixel-pair/traces --stages --pair native jvm
unset LUCKIN_NATIVE_TOP_INSET LUCKIN_ORDER_Y
```

`--monitor` samples Android's thermal status, battery charge, battery status
and battery temperature in tenths of a degree Celsius before each trial.
It stops on a refresh change, battery saver or severe thermal throttling.
Collect these measurements with the screen awake and the device untouched.

Android 14 exposes the app's `startDispatchCycleLocked` within
`dispatchMotionLocked` where Android 16 exposes `publishMotionEvent`
with explicit action labels. On Android 14 the analyzer requires exactly
one matching app dispatch per motion. In each isolated single-pointer
gesture, the first and last dispatch mark DOWN and UP. The driver leaves
over a second between gestures. The analyzer splits at 500 ms of silence
and checks each burst against SurfaceFlinger's `TouchState` transitions.
The delayed touch boost reset only serves as a consistency check.

For Android 14 drags, run a second analysis on the same traces to measure
the spacing of injected motion events.

```sh
benchmarks/.venv/bin/python benchmarks/dispatch.py benchmarks/runs/pixel-pair \
    --traces benchmarks/runs/pixel-pair/traces
```

On the [Pixel 5 system build](https://source.android.com/docs/setup/reference/build-numbers),
the shell [swipe loop](https://android.googlesource.com/platform/frameworks/base/+/android-14.0.0_r28/services/core/java/com/android/server/input/InputShellCommand.java#398)
[waits for each injection to finish](https://android.googlesource.com/platform/frameworks/base/+/android-14.0.0_r28/services/core/java/com/android/server/input/InputShellCommand.java#182).
That means two swipes with the same coordinates and duration can deliver
different numbers of MOVE events. [InputDispatcher](https://android.googlesource.com/platform/frameworks/native/+/android-14.0.0_r28/services/inputflinger/dispatcher/InputDispatcher.cpp#6527)
tracks the number of outstanding events for each window with a `wq:` counter.
`dispatch.py` checks that the target queue goes from empty to one and back
to empty for each event before the next dispatch. For each pair of adjacent
MOVEs in the same drag it splits the interval into time before queue entry,
time in the queue, and time after removal. The queue interval includes
scheduling and acknowledgment. It does not measure app CPU or presentation.
The script writes per-drag means and percentiles to `dispatch.csv`. Run
without `--traces` to validate the table against the saved gestures.

### Match the MOVE count

On API 31 or later, `--input-hz 90` uses the probe to issue 76 MOVE events
for each 850 ms drag. It schedules the events against the uptime clock at
nominal 90 Hz and sends them [asynchronously](https://developer.android.com/reference/android/app/UiAutomation#injectInputEvent(android.view.InputEvent,boolean)).
The test checks the foreground window and uses the same endpoints as the
shell command. Each trace must contain the requested number of dispatches.
Scheduling jitter and app-side batching are still possible.

The [probe](probe/src/main/java/com/luckin/clone/probe/PacedSwipe.java)
connects without enabling accessibility during injection. Normal snapshots
continue to check each settled screen. Warm-up drags use the original shell
command. Run this control separately with the same app APKs and a probe
built from this revision. `dispatch.py` is for synchronous injection only.

```sh
python benchmarks/compare.py --cases home menu pager --input-hz 90 \
    --monitor --rounds 6 --out benchmarks/runs/paced
python benchmarks/report.py benchmarks/runs/paced --traces benchmarks/runs/paced/traces
```

### Optional controls

The [builder](build.py) extracts upstream commit
[`b42599f`](https://github.com/salem98/kmp-luckin-coffee-clone/commit/b42599fe6bafbee3323db12c3c3f45f457c213b6)
into a temporary directory for `--legacy`. Keep that commit available in the clone.
The build uses Kotlin 2.1.0, Compose 1.7.1, AGP 8.5.2, Gradle 8.7 and the original
target SDK 34. It uses installed compile SDK 35 and Build Tools 34.0.0. It adds the
three shared measurement files and Android launcher from this branch, sets an isolated
ID and enables release shrinking, ARM64 filtering and test signing. The rest of the
upstream UI and dependencies are unchanged. Treat this as a toolchain reference.
The original upstream release disables shrinking.

Prepare a [local framework overlay](../androidNative/README.md#testing-a-local-framework-revision)
before including `--local`. Omit that option and the `local` package to compare the three
publicly buildable versions in six rounds. For the full four-way comparison run

```sh
python benchmarks/build.py --legacy --local .gradle/android-native/local/arm64-v8a/maven
for app in legacy jvm native local; do
    adb install -r "build/distributions/luckin-$app-benchmark.apk"
done
adb install -r build/distributions/luckin-probe.apk
python benchmarks/smoke.py --apps legacy jvm native local --animations --rotate \
    --out benchmarks/runs/smoke-all
python benchmarks/compare.py --apps legacy jvm native local --rounds 24 --animations \
    --out benchmarks/runs/full
python benchmarks/report.py benchmarks/runs/full --traces benchmarks/runs/full/traces
python benchmarks/apks.py build/distributions --apps legacy jvm native local \
    --device benchmarks/runs/full/device.json --out benchmarks/runs/full/apks.json
```

Use a new output directory for each run. `--pilot --rounds 1` permits a short functional
check. The full runner permutes the launch order with a fixed seed. A balanced block uses
each possible order once per scenario. For an interrupted run use the same command with
`--resume` after correcting the problem. It checks device and APK identity, the plan and
completed trace hashes, and keeps rejected traces separately. Inspect `failures.log`
if an attempted measurement failed. Large traces and full screenshot sets stay in
the ignored `benchmarks/runs/` directory.

### Quiet drag and memory breakdown

The default scenarios stay in portrait. For a scrolling surface with no ongoing
animation, run `--cases account` separately. It opens Account, rotates to landscape
to expose more vertical scrolling, and restores the original portrait rotation
setting after each trial. Recheck the coordinates on a different display. As with
the primary run, use `--apps legacy jvm native local --rounds 24` for all four builds.

The separate [memory test](memory.py) repeats controlled cold launches of the
matched JVM and Native apps without tracing. Pass `--warm` in a separate run
to recreate Home and check that the process survives. It captures `dumpsys meminfo` once
per launch at the same three-second delay. The seven App Summary categories add
up to total PSS. The `code_*_kib` columns give private clean plus private dirty
pages for six types of mappings and the remaining Code total. The `Other mmap` and `Unknown`
PSS rows overlap App Summary categories.
The program checks the schedule and totals and can reparse the original dumps.

```sh
python benchmarks/compare.py --cases account --animations --rounds 6 --out benchmarks/runs/account
python benchmarks/report.py benchmarks/runs/account --traces benchmarks/runs/account/traces
python benchmarks/memory.py --rounds 12 --animations --out benchmarks/runs/memory
python benchmarks/memory.py --check benchmarks/runs/memory --dumps benchmarks/runs/memory
python benchmarks/memory.py --warm --rounds 12 --animations --out benchmarks/runs/memory-warm
python benchmarks/memory.py --check benchmarks/runs/memory-warm --dumps benchmarks/runs/memory-warm
```

In Android Bridge, prefix device runs with `android-bridge run` for the emulator
or `android-bridge run --usb` for an attached phone.
The report and `--check` commands work offline.

### Investigate startup

Pass `--stages` with `--traces` to the reporter to write `stages.csv` next to
the startup results. This analysis uses Android's activity callbacks, the
first buffer submission and the first display presentation. The duration
of `activityDestroy` is part of the interval before `activityStart`. New
reports also include the nested `performDestroy` wall time and main-thread
CPU time during `activityDestroy`.
The four consecutive wall times and the three thread CPU times are each
checked against their respective totals. Subsequent replays compare the saved
stage measurements with every trace.

```sh
python benchmarks/report.py benchmarks/runs/pair --traces benchmarks/runs/pair/traces --stages
python benchmarks/report.py benchmarks/runs/pair --pair native jvm
```

To see the first frame inside Skiko, collect a separate set of launches
with app tracing. This uses the same release binaries and enables additional
ATrace sections for the launched package. Keep these timings separate from
the primary run. App tracing can change the runtime cost.

```sh
python benchmarks/compare.py --apps native --cases cold warm --trace-app \
    --animations --rounds 12 --out benchmarks/runs/profile
python benchmarks/report.py benchmarks/runs/profile --traces benchmarks/runs/profile/traces --stages
```

To compare both native libraries, use `--apps native local`. The reporter
checks the recording and rendering threads and ties the first Skiko sections
to the first app buffer. `submit_ms` in this stage table is time in
`Skiko:submit` before the EGL swap, and `submit_cpu_ms` is scheduled CPU time
on the GL worker inside that section. EGL setup and picture recording can
overlap. The final column gives the median of the next ten submit durations.

## Workloads

Both launchers recognize the boolean intent extra `benchmark`. A normal launch keeps
the original simulated load, staggered entrances and automatically advancing banner.
Controlled launches skip those delays, seed the Best Sellers order and suspend automatic
paging. The other animations continue, including the banner artwork, badges and cart.

| Case | Action and check |
|---|---|
| `demo` | Force-stop, launch with demo behavior and wait for the populated Home screen. The first activity buffer shows the loading UI. |
| `cold` | Force-stop and launch directly into populated Home. |
| `warm` | Populate Home, background the app, and recreate its activity using NEW_TASK and CLEAR_TASK. Require WARM and the same PID. |
| `home` | Drag vertically across a nested product row. Track the “Recommend for You” heading. |
| `menu` | Scroll the product list next to the category sidebar. Track the first latte card or its title. |
| `pager` | Swipe the horizontal hero between “BLUE-MING NEW YEAR” and “LUCKIN DAY”. |
| `tap` | Tap Order from the settled Account screen. Verify the empty orders view. |
| `account` (optional) | In landscape, drag on the blue Account header and follow the login button. Require an idle display before each DOWN and a fresh submission afterward. |

Each drag trial warms the path in both directions, then records four alternating 850 ms
gestures. Bounds or banner text are checked after each settles. A forward vertical drag
must move its anchor by at least 20% of display height, and a reverse drag must return
within 10% of its starting height. JVM exposes the product label while Native merges the
card into one accessibility node, so absolute card coordinates can differ. The tap uses
the same coordinate in all four apps and checks that it is inside the Order target.
For Home and Menu the first anchor is the reference position before warming up.
Account uses the measured return position after its warm-up. Subsequent anchors
come from the end of the preceding drag.

## How to read the output

* `device.json` records the Git revision, packages and on-device APK hashes, display,
  build fingerprint, graphics and comparison settings. Release APKs use debug signing.
* `startup.csv` includes `am start -W` TotalTime, Android’s fully drawn log, the Perfetto
  startup duration, the callback timestamp and first app-layer submission and presentation.
  Time zero for the trace metrics is Android’s startup event. The app calls
  `reportFullyDrawn()` at a frame boundary after composing populated Home. The marker
  does not wait for every entrance animation or guarantee scan-out. PSS and RSS are
  `dumpsys meminfo` snapshots three seconds after the launch command returns. A cold
  launch here means a new process with caches and precompiled code available.
* `scroll.csv` counts completed display presentations of the app surface during input.
  [The analyzer](frames.py) links the app’s BLAST frame number to the layer latch and
  SurfaceFlinger commit, then to a completed FrameTimeline display token. It checks
  HWUI RenderThread or non-main EGL worker submission and fixed refresh period.
  The VSP-period estimate must stay within 1 µs of the device period. Android
  14 emits mode counters only on changes. For those traces the analyzer checks
  each change and the expected display schedule. Its median interval must
  match the device period within 3%, both overall and in rolling ten-interval
  groups, excluding gaps of 1.75 periods or more during compositor idle time.
  The nearest-rank p95 uses gaps inside individual drags. Recent runs count
  gaps longer than 1.5 refresh periods in addition to the fixed 25 ms threshold.
  A short window can straddle refresh boundaries, giving a measured rate
  just above the display rate. A new buffer may contain only an animation.
* CPU covers all scheduled app threads clipped to the input windows. This is CPU time
  summed across cores, excluding GPU and compositor work. The renderer is the thread
  that submits buffers. The idle sample is a one-second interval before the first drag
  with no touch input. Home, Menu and the pager are still animating. The optional
  Account drag requires zero app presentations in this baseline and in the 100 ms
  before each DOWN.
* `gestures.csv` preserves movement checks, motion event counts, presentation gaps
  and DOWN-to-first-presentation timings. The second timing excludes buffers queued
  before DOWN. Both can include an unrelated animated frame.
* `tap.csv` measures InputDispatcher DOWN to presentation on a quiet screen. The trace
  must have no presentations in the preceding 100 ms and no in-flight first frame.
  This can capture early press feedback. It does not measure physical touch-to-photon
  latency or the end of the tab transition.
* `summary.csv` contains per-case medians, inclusive quartiles and ranges.
  `python benchmarks/report.py benchmarks/results/arm64-api36` verifies the committed
  tables offline. With `--traces`, the reporter also rechecks each trace hash and
  recomputes the Perfetto fields. Command timings, memory and accessibility checks
  come from the live run.
  Pass `--pair native jvm` or `--pair local native` to show the median and quartiles
  of the within-round differences, plus how often the first value was lower.
  This can differ from subtracting the two independent medians.
* `apks.json` checks signatures, ZIP alignment, native exports and ELF LOAD alignment.
  With an unstripped ARM64 link file, it first matches the packaged .text bytes and
  then counts named code ranges once. The categories reflect symbol names and do
  not recover code inlined into another function.

## Regressions

`smoke.py` exercises all tabs, Back, opening and dismissing dialogs, selecting a
category, changing quantity, checking the cart total and restoring Menu after process
death. Use `--demo` for ordinary timers or `--regular` for the regular release packages.

To reproduce the velocity regression, install a Native benchmark APK built with
`-PprebuiltUi=true`, then repeat with the patched APK. Both use the same package ID.
The command below checks the final heading position and exits nonzero if a drag
reverses or overshoots the expected area. Give each build a distinct output file.

```sh
python benchmarks/fling.py --apps native --repeats 20 --animations --out benchmarks/runs/fling.csv
```

For an independent Menu distance check, use the bottom of the product title
or merged product card. The top edge used to confirm motion in `gestures.csv`
can be clipped by the fixed header on Native. The lower edge stays visible.

```sh
python benchmarks/fling.py --case menu --apps jvm native --repeats 6 --animations \
    --out benchmarks/runs/menu-distance.csv
```
