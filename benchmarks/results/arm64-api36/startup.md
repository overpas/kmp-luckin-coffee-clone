# Startup and memory

[Overview](README.md) · [Individual launches](startup.csv) · [Timing by stage](stages.csv) · [Quartiles and ranges](summary.csv)

## How soon did Home appear?

Cold starts use a new process with caches available and ART precompiled. The
`demo` case keeps the original 600 ms simulated load. The first app buffer shows
a placeholder. The `cold` case skips the timers and shows the catalog immediately.
For `warm`, the runner opens populated Home, backgrounds the app and replaces the
activity using NEW_TASK and CLEAR_TASK. Android and Perfetto both reported WARM
and the process ID remained the same. Simply resuming a visible task is a
different operation.

Values are medians of 24 trials. Times are milliseconds. Parentheses show the
25th and 75th percentiles for the first app frame presented on the display.
CPU sums the scheduled time of all app threads from Android's launch event
to that presentation. Memory is sampled three seconds after `am start -W` returns.

| Case | Build | Android display | Fully drawn | First presentation (Q1–Q3) | App CPU | PSS MiB | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| demo | JVM | 149.0 | 776.0 | 159.46 (142.69–166.42) | 106.15 | 38.5 | 171.3 |
| demo | Native | 145.0 | 786.5 | 151.93 (143.92–159.18) | 118.90 | 67.0 | 194.8 |
| demo | Local | 151.0 | 792.0 | 153.59 (149.41–162.69) | 113.48 | 67.0 | 194.8 |
| demo | Legacy | 146.0 | 779.0 | 157.72 (147.05–169.88) | 104.09 | 41.7 | 174.4 |
| cold | JVM | 177.0 | 179.0 | 188.18 (181.40–193.13) | 131.64 | 37.9 | 170.7 |
| cold | Native | 172.5 | 173.5 | 182.15 (172.57–188.49) | 151.37 | 64.2 | 192.0 |
| cold | Local | 172.0 | 172.5 | 181.04 (171.03–189.26) | 143.88 | 63.7 | 191.5 |
| cold | Legacy | 170.0 | 171.5 | 185.35 (176.02–192.99) | 129.29 | 42.3 | 175.0 |
| warm | JVM | 66.0 | 71.0 | 82.94 (67.98–128.25) | 43.75 | 46.0 | 180.4 |
| warm | Native | 135.0 | 136.0 | 139.44 (137.62–146.06) | 121.07 | 60.8 | 190.3 |
| warm | Local | 135.0 | 136.0 | 143.75 (136.86–147.99) | 123.14 | 61.4 | 190.8 |
| warm | Legacy | 59.5 | 66.0 | 74.40 (65.46–88.47) | 44.39 | 52.3 | 186.4 |

The three clocks answer different questions. Android display comes from
`am start -W`. Fully drawn is Android's log of a shared app signal issued
at a frame boundary after composing populated Home. Entrance animations can
still be running. First presentation follows the first app buffer through
SurfaceFlinger, excluding the system splash screen. This explains how a
fully drawn log can precede the presentation of a frame.

With demo behavior enabled, the Native placeholder arrived 7.53 ms earlier
at the median and the fully drawn marker arrived 10.5 ms later. With populated
Home, Native presented 6.03 ms earlier and consumed 15.0% more app CPU to do so.
The two cold presentation distributions overlap. Within each round, subtracting
the JVM time from the Native time gave a median of −5.61 ms, with the middle half
from −13.9 to +0.6 ms. Native presented earlier in 17 of the 24 cold rounds.

## Why was warm recreation slower?

The median gap widened to **56.50 ms in favor of JVM** on warm recreation.
Native took longer in 22 of 24 rounds and consumed more CPU in every round.
The paired difference had a median of +58.70 ms and a middle half from +14.0
to +74.3 ms. The wide spread on JVM matters here. Seven of its 24 Android
display times fell between 122 and 131 ms. The other 17 were 44–86 ms.

### The launch timeline

The trace replay divides wall time into four consecutive intervals. The
previous activity's destruction is shown separately and is **included** in
the first interval. The table uses median milliseconds. The four intervals
add to first presentation for every individual launch, but their medians
need not sum to the overall median.

| Case | Build | Before activityStart | Of which activityDestroy | Start through end of resume | Resume end to submission | Submission to display |
|---|---|---:|---:|---:|---:|---:|
| Cold | JVM | 57.73 | — | 36.98 | 80.85 | 10.57 |
| Cold | Native | 47.32 | — | 41.37 | 81.79 | 10.99 |
| Warm | JVM | 19.10 | 11.42 | 8.87 | 30.81 | 14.36 |
| Warm | Native | 44.56 | 23.47 | 5.83 | 80.93 | 9.98 |
| Warm | Local | 43.56 | 25.31 | 8.83 | 78.29 | 9.54 |
| Warm | Legacy | 18.65 | 10.93 | 9.10 | 27.31 | 14.32 |

The biggest difference was between the end of `activityResume` and the first
buffer submission. On warm recreation this interval fell to about 31 ms for
JVM but stayed near 81 ms for Native. Native also spent more time destroying
the old activity. The display wait after submission was shorter on Native.

| Case | Build | Main CPU ms | Rendering CPU ms | Other app CPU ms |
|---|---|---:|---:|---:|
| Cold | JVM | 43.78 | 80.49 | 4.87 |
| Cold | Native | 49.38 | 61.52 | 37.37 |
| Warm | JVM | 19.61 | 22.21 | 0.99 |
| Warm | Native | 50.48 | 63.66 | 5.18 |
| Warm | Local | 51.17 | 63.59 | 5.39 |
| Warm | Legacy | 20.72 | 21.10 | 0.94 |

The renderer is the thread that submitted the first displayed buffer.
In the 17 faster warm JVM launches, RenderThread consumed a median 19.84 ms
of CPU. In the seven slower launches, it consumed 82.53 ms. Main-thread CPU
was similar in both groups (19.84 and 18.11 ms). This split describes the
observed sample. All launches contribute to the reported medians.

### Inside the Native first frame

A separate [diagnostic run](profile/startup.csv) enabled ATrace sections
for the measured Native package on the [same emulator and APKs](profile/device.json).
Each build had 12 cold and 12 warm launches in balanced order.
[Trace replay](profile/stages.csv) matched the first Skiko sections to the
rendering thread and first displayed app buffer. App tracing adds overhead.
These times are useful for locating work inside that run.

| Case | Build | Init EGL | Attach EGL | Record | Replay | First submit | CPU in submit | Next 10 submits |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Cold | Native | 19.84 | 4.24 | 18.68 | 2.69 | 64.17 | 61.97 | 0.99 |
| Cold | Local | 18.85 | 6.47 | 19.68 | 2.30 | 62.28 | 60.71 | 0.94 |
| Warm | Native | 2.86 | 7.02 | 16.95 | 0.62 | 59.47 | 57.18 | 1.35 |
| Warm | Local | 2.79 | 4.21 | 17.71 | 0.59 | 59.44 | 56.72 | 1.22 |

Values are median milliseconds. EGL setup on the worker can overlap picture
recording on the main thread. The last column takes the median of the next
ten submits in each launch, then the median of those 12 results.

**The first `Skiko:submit` is the clearest place to profile further.**
It took longer than the median of the following ten submits in all 48
launches. Even after warm recreation the GL worker consumed about 57 ms of
CPU in this section. Both versions of `AndroidGlRenderer.kt` wrap
`gpu.submit()` here, before `eglSwapBuffers`. This is a CPU-side trace
duration. The data does not isolate shader compilation, command processing
or the emulator's translation layer, or measure GPU execution time directly.

## Memory

PSS divides shared pages among processes. RSS counts resident pages at their
full size. On a cold, populated Home, Native had about 26.3 MiB more PSS than
JVM. The Native PSS was higher in all 24 rounds. The gap was 28.5 MiB with the
original demo timing and 14.8 MiB after warm recreation.

### Which categories changed?

A [separate memory run](memory/memory.csv) collected 12 new cold launches per
build without Perfetto. It used the [same APKs](memory/device.json) and the
same three-second delay, balanced the launch order and read `dumpsys meminfo`
once per process before the UI check. The gap was **26.52 MiB** in these
snapshots. The table shows medians in MiB. Each snapshot's seven App Summary
categories added up to its total PSS.

| App Summary | JVM | Native | Native − JVM |
|---|---:|---:|---:|
| Java Heap | 10.82 | 1.15 | −9.67 |
| Native Heap | 11.75 | 18.22 | +6.48 |
| Code | 9.43 | 26.74 | +17.31 |
| Stack | 0.43 | 0.50 | +0.06 |
| Graphics | 0.00 | 0.00 | 0.00 |
| Private Other | 1.88 | 14.65 | +12.77 |
| System | 4.03 | 3.63 | −0.40 |
| **Total PSS** | **38.33** | **64.85** | **+26.52** |

Android's **Code** category includes private pages mapped from files. Its
largest changes are below. These rows are part of Code and overlap the table
above. Each value sums private clean and private dirty pages before taking
the median.

| Mapping | JVM MiB | Native MiB | Native − JVM MiB |
|---|---:|---:|---:|
| APK | 0.00 | 14.91 | +14.91 |
| TrueType fonts | 0.89 | 10.73 | +9.84 |
| DEX | 7.89 | 0.08 | −7.81 |
| Shared libraries | 0.62 | 0.95 | +0.32 |

The two APKs bundle identical Poppins files. The screens use the default
font family and emoji. The aggregate `.ttf mmap` category does not name
individual files. The Native APK stores the shared library uncompressed,
so the APK and shared-library rows alone cannot identify the cost of any
one function. The detailed Unknown PSS category grew by 9.41 MiB. Assigning
that to a specific allocator would require more instrumentation.

The zero Graphics row reflects this emulator's accounting. Both renderers
submitted real buffers. All differences in the tables use unrounded values.
