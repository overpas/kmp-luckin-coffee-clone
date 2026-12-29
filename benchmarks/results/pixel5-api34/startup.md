# Launches and memory on Pixel 5

[Overview](README.md) · [Launches](startup.csv) · [Activity stages](stages.csv) · [Summary](summary.csv)

**Cold launches were close.** With the catalog already populated, Native's
median first presentation was 3.47 ms later than JVM's. Native was earlier
in 11 of 24 pairs. The median within-round difference was +2.58 ms, with a
middle 50% range of −9.61 to +16.39 ms.

**Recreating the activity was consistently slower on Native.** Even the
fastest Native recreation (218.92 ms) took longer than the slowest JVM
recreation (156.73 ms). The median paired difference was +126.91 ms
(+115.98 to +133.30 ms for the middle half).

![Time to first presentation for all 24 launches per build and scenario. The cold distributions overlap and the warm distributions are separate.](startup.svg)

## What reached the display?

- **Demo** follows the original 600 ms simulated load. The first app frame
  shows the loader. Native presented it earlier in 23 of 24 pairs. JVM
  reported the populated screen fully drawn earlier in 16 pairs, with one tie.
- **Cold** starts a new process with Home populated immediately. Filesystem
  caches stay available, and the Android packages use ART's `speed` filter.
- **Warm** opens Home, backgrounds it, clears the task and recreates the
  activity. The process must keep its PID and both Android and Perfetto must
  classify the launch as warm. Simply switching back to an existing activity
  would exercise a different path.

Each entry is the median of 24 trials. The first presentation column also
gives the first and third quartiles. Displayed is Android's `am start -W`
time and fully drawn comes from ActivityTaskManager. Both can precede the
completed display frame. Presentation uses the app layer, excluding Android's
splash screen. CPU sums scheduled time across all app threads through that
presentation. Memory comes from `dumpsys meminfo` three seconds after
`am start -W` returns.

| Scenario | Build | Displayed ms | Fully drawn ms | First presentation ms (Q1–Q3) | App CPU ms | PSS MiB | RSS MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Demo | JVM | 210.0 | 863.0 | 231.86 (226.07–242.11) | 165.37 | 90.9 | 198.4 |
| Demo | Native | 190.5 | 873.0 | 211.28 (200.97–222.30) | 162.76 | 102.5 | 202.8 |
| Demo | Local | 194.0 | 873.0 | 217.20 (204.79–221.80) | 185.84 | 102.3 | 202.7 |
| Demo | Legacy | 211.5 | 870.0 | 231.33 (224.41–237.09) | 161.96 | 106.5 | 213.9 |
| Cold | JVM | 245.5 | 253.5 | 277.66 (271.42–285.07) | 223.32 | 90.7 | 198.2 |
| Cold | Native | 259.5 | 259.5 | 281.13 (270.41–294.37) | 245.22 | 99.2 | 199.7 |
| Cold | Local | 263.0 | 263.0 | 279.94 (271.38–290.34) | 239.21 | 98.5 | 199.0 |
| Cold | Legacy | 254.0 | 261.5 | 282.86 (275.19–287.17) | 220.35 | 109.7 | 217.2 |
| Warm | JVM | 98.0 | 103.0 | 129.06 (123.97–135.42) | 86.60 | 104.4 | 213.0 |
| Warm | Native | 236.5 | 236.5 | 254.53 (250.48–262.60) | 236.35 | 100.3 | 201.9 |
| Warm | Local | 237.0 | 237.0 | 256.41 (248.44–266.04) | 235.67 | 100.1 | 201.6 |
| Warm | Legacy | 96.5 | 103.0 | 126.10 (120.96–130.68) | 86.82 | 137.3 | 245.9 |

## Where did recreation time go?

The first four timing columns partition startup wall time. Android's
`activityDestroy` for the previous activity falls **inside** the time before
the new activity starts. The last column is that subset. Start through resume
includes work between the callbacks. Submission is the first matching
`queueBuffer` call. All figures are medians in milliseconds, so totals
can differ from sums of the columns.

| Scenario | Build | Before start | Start through resume | Resume to submit | Submit to present | Of before start, destroy |
|---|---|---:|---:|---:|---:|---:|
| Cold | JVM | 82.37 | 29.62 | 132.02 | 32.89 | 0.00 |
| Cold | Native | 72.73 | 52.06 | 124.06 | 27.76 | 0.00 |
| Cold | Local | 74.82 | 52.00 | 124.88 | 25.02 | 0.00 |
| Cold | Legacy | 83.17 | 29.20 | 138.82 | 31.49 | 0.00 |
| Warm | JVM | 32.61 | 18.75 | 43.60 | 31.74 | 22.80 |
| Warm | Native | 112.43 | 16.67 | 100.34 | 26.66 | 83.45 |
| Warm | Local | 113.38 | 15.98 | 98.35 | 27.38 | 82.63 |
| Warm | Legacy | 32.67 | 17.42 | 44.64 | 32.34 | 22.43 |

Native took longer both to destroy the old activity and to submit the
new frame after resume in all 24 pairs. The respective median paired
differences were **+60.34 ms** and **+55.64 ms**. From submission to
presentation Native was 6.36 ms faster at the paired median.

The destruction interval includes a nested `performDestroy` call. The
last column below counts time actually running on the app's main thread
during the entire `activityDestroy` interval. These values overlap.

| Warm build | activityDestroy ms | performDestroy ms | Main CPU during activityDestroy ms |
|---|---:|---:|---:|
| JVM | 22.80 | 11.22 | 10.54 |
| Native | 83.45 | 77.18 | 71.22 |
| Local | 82.63 | 76.29 | 70.50 |
| Legacy | 22.43 | 10.79 | 10.80 |

Most of the excess CPU during warm recreation was on the main thread.
Across the entire launch it used 180.39 ms on Native and 60.97 ms on JVM.
The corresponding first-frame workers consumed 44.45 and 20.87 ms.
The [stage rows](stages.csv) separate these from other app threads.
The trace boundaries identify two places to investigate. They cannot
assign every millisecond to an individual Kotlin or graphics routine.

## Inside the first Native frame

A [separate diagnostic run](profile/summary.csv) enabled app tracing for
12 cold and 12 warm launches per Native build. The table gives medians
in milliseconds from the [Skiko sections](profile/stages.csv).
Record runs on the main thread. The EGL, replay and submit sections run on
the submitting GL worker. Submit CPU counts just that worker during its
first submit. Later submit is each trial's median over the next ten submits,
then the median over trials.

| Scenario | Build | Init EGL | Attach EGL | Record | Replay | Submit | Submit CPU | Later submit |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Cold | Native | 7.65 | 2.72 | 63.37 | 5.14 | 35.14 | 33.13 | 1.34 |
| Cold | Local | 8.92 | 2.80 | 63.46 | 5.11 | 34.83 | 32.75 | 1.32 |
| Warm | Native | 6.12 | 2.30 | 55.92 | 0.74 | 22.91 | 22.67 | 2.13 |
| Warm | Local | 6.13 | 2.43 | 56.11 | 0.75 | 22.80 | 22.54 | 1.44 |

On warm recreation, the first `Skiko:record` took 55.92 ms and the first
`Skiko:submit` took 22.91 ms on Native. The submitting worker ran for
22.67 ms of CPU time in that section. Subsequent submits took a median
of 2.13 ms. The full resume-to-submission interval was 90.82 ms in this
run. App tracing and the cooler phone distinguish this diagnostic run
from the primary comparison. Sections can overlap, and the measurements
do not isolate the cost of individual draw commands.

The very first cold trial in each series also stands out. First submission
inside Skiko took 163.94 ms on Native and 165.23 ms on Local. All the
remaining cold submissions fell between 32.56 and 47.92 ms. Both early
trials are included in the table.

## Memory

In the primary [launch trials](startup.csv), Native's PSS exceeded JVM's in
all 24 cold pairs. After warm recreation it was lower in all 24 pairs.
The difference between the medians changed from +8.43 MiB to −4.19 MiB.

This also held at the median without Perfetto tracing. We collected 12
[cold](memory/memory.csv) and 12 [warm](memory-warm/memory.csv) samples
per matched build with the same three-second delay. Native's PSS was
7.52 MiB higher at the cold median (higher in 11 pairs) and 3.49 MiB
lower at the warm median (lower in all 12). These are separate launch
series, so absolute totals can differ from the traced launches.

| Scenario | Build | Java heap | Native heap | Code | Stack | Graphics | Private other | System | PSS | RSS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Cold | JVM | 17.7 | 12.8 | 12.4 | 0.4 | 43.5 | 1.8 | 7.0 | 95.6 | 205.4 |
| Cold | Native | 1.0 | 14.7 | 22.8 | 0.5 | 43.6 | 13.8 | 6.8 | 103.1 | 205.6 |
| Warm | JVM | 29.6 | 12.3 | 11.7 | 0.4 | 43.5 | 1.8 | 4.3 | 103.7 | 211.8 |
| Warm | Native | 1.3 | 13.9 | 22.4 | 0.5 | 43.6 | 14.5 | 4.2 | 100.2 | 201.5 |

Values are medians in MiB. Android's seven App Summary buckets add up to
total PSS for each individual sample. PSS apportions shared pages, while
RSS counts all resident pages. The independently computed medians need
not add up.

- The biggest change across the two JVM scenarios was Java heap, from
  17.7 to 29.6 MiB. Native's Java heap was 1.0 MiB cold and 1.3 MiB warm
  at the median. These snapshots do not establish retained memory over time.
- Native used more memory in Code and Private Other on both paths.
  Private font mappings within Code were about 4.6 MiB on Native and
  0.8 MiB on JVM. These mappings are already included in the totals.
- Graphics occupied about 43.5–43.6 MiB on both hosts at the median.
  One Native cold sample reported just 33.8 MiB in Graphics. The sample
  remains in the distribution.
