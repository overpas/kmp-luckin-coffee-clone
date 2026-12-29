# Scrolling and input on Pixel 5

[Overview](README.md) · [Scroll trials](scroll.csv) · [Individual drags](gestures.csv) · [Input queues](dispatch.csv) · [Tap trials](tap.csv)

![Both hosts presented about 90 frames per second. Native took more CPU per frame and received fewer motion events on Home and the pager.](input.svg)

## Animated screens

Each trial contains four alternating swipes after a forward and reverse
warm-up. The driver checked that the heading, latte card or banner moved
in the expected direction and returned. Every measured forward Menu
drag moved the anchor toward the top, including all 48 per Native build.

Native used **9.6% more app CPU per frame on Home, 12.7% more on Menu
and 17.6% more on the pager** than JVM, comparing the unrounded medians.
Within each screen, app CPU per frame was higher on Native in all 24
paired rounds. Native used less CPU per frame than Legacy on Home and
Menu. The local development overlay was close to the public Native build.

### Frames reaching the display

The analyzer counts completed SurfaceFlinger presentations of the activity
layer between input dispatches. A 90 Hz period is 11.11 ms. The long-gap
column pools frame intervals longer than 1.5 periods (16.67 ms) within
individual gestures. The 25 ms column keeps the emulator's fixed threshold.
Neither count includes the time between gestures. These are pacing
diagnostics. A gap alone cannot identify the reason for a delayed frame.

Values other than gap counts are medians over 24 trials. P95 is the median
of the 24 within-trial 95th percentiles. The last two columns sum scheduled
app CPU across cores per second of wall time. Before touch is a one-second
sample with the screen still animating.

| Screen | Build | FPS | P95 gap ms | Long gaps | >25 ms | CPU ms/frame | CPU ms/s | CPU ms/s before touch |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Home | JVM | 89.70 | 11.39 | 3/7,263 (0.04%) | 0 | 10.41 | 933 | 825 |
| Home | Native | 89.40 | 11.37 | 20/7,264 (0.28%) | 0 | 11.41 | 1,020 | 1,112 |
| Home | Local | 89.32 | 11.36 | 27/7,278 (0.37%) | 1 | 11.57 | 1,033 | 1,104 |
| Home | Legacy | 89.43 | 11.37 | 33/7,229 (0.46%) | 1 | 12.67 | 1,132 | 880 |
| Menu | JVM | 89.85 | 11.36 | 0/7,274 (0.00%) | 0 | 9.19 | 825 | 673 |
| Menu | Native | 89.24 | 11.37 | 8/7,241 (0.11%) | 0 | 10.36 | 924 | 1,016 |
| Menu | Local | 89.21 | 11.36 | 7/7,234 (0.10%) | 0 | 10.41 | 929 | 1,011 |
| Menu | Legacy | 89.21 | 11.40 | 54/7,219 (0.75%) | 1 | 11.79 | 1,046 | 784 |
| Pager | JVM | 89.79 | 11.38 | 1/7,273 (0.01%) | 0 | 10.93 | 982 | 811 |
| Pager | Native | 89.68 | 11.35 | 19/7,303 (0.26%) | 1 | 12.86 | 1,155 | 1,112 |
| Pager | Local | 89.74 | 11.35 | 32/7,292 (0.44%) | 0 | 12.90 | 1,158 | 1,099 |
| Pager | Legacy | 89.65 | 11.38 | 6/7,256 (0.08%) | 0 | 11.73 | 1,053 | 856 |

Across these screens, **4 of 21,810** JVM intervals and **47 of 21,808**
Native intervals exceeded 1.5 periods. One Native interval exceeded 25 ms.
A typical frame interval was close to a single refresh cycle in both builds.

### Where the CPU time went

The largest difference came from the main thread on all three screens.
On Home and Menu, the Native render worker used slightly less CPU per
frame than Android's RenderThread. Each column below is a separate median.
The CPU figures exclude GPU and compositor work and can exceed the wall
time per frame when threads run concurrently.

| Screen | Build | Main ms/frame | Render ms/frame | Other ms/frame | Total ms/frame | Frames in second before touch |
|---|---|---:|---:|---:|---:|---:|
| Home | JVM | 4.37 | 4.93 | 1.08 | 10.41 | 90.0 |
| Home | Native | 6.20 | 4.38 | 0.82 | 11.41 | 90.0 |
| Home | Local | 6.37 | 4.35 | 0.83 | 11.57 | 90.0 |
| Home | Legacy | 6.14 | 4.86 | 1.63 | 12.67 | 90.0 |
| Menu | JVM | 3.56 | 4.87 | 0.75 | 9.19 | 90.0 |
| Menu | Native | 4.95 | 4.68 | 0.70 | 10.36 | 90.0 |
| Menu | Local | 5.03 | 4.63 | 0.74 | 10.41 | 89.0 |
| Menu | Legacy | 5.80 | 4.70 | 1.28 | 11.79 | 90.0 |
| Pager | JVM | 5.21 | 4.87 | 0.85 | 10.93 | 90.0 |
| Pager | Native | 6.69 | 5.19 | 0.96 | 12.86 | 90.0 |
| Pager | Local | 6.68 | 5.17 | 0.94 | 12.90 | 90.0 |
| Pager | Legacy | 5.61 | 4.73 | 1.42 | 11.73 | 90.0 |

Even before the swipes, Native used 35–51% more app CPU per second than
JVM. The visible content changes during each swipe, so subtracting this
baseline would give a poor estimate of input processing cost.

## Why frame rate alone misses a difference

For all 1,152 animated drags, the first presented buffer was already
queued before DOWN. The first buffer submitted after DOWN might also
show just an animation. The [quiet-screen tests](#response-from-rest)
isolate the start of visible feedback.

The shell's [swipe implementation](https://android.googlesource.com/platform/frameworks/base/+/android-14.0.0_r28/services/core/java/com/android/server/input/InputShellCommand.java#398)
[waits for each event to finish](https://android.googlesource.com/platform/frameworks/base/+/android-14.0.0_r28/services/core/java/com/android/server/input/InputShellCommand.java#182).
That links the event count to how quickly the app and system handle
the previous event. Between consecutive MOVE dispatches, the app's
[InputDispatcher wait queue](https://android.googlesource.com/platform/frameworks/native/+/android-14.0.0_r28/services/inputflinger/dispatcher/InputDispatcher.cpp#6527)
was occupied for most of the interval.

The MOVE count and median columns are medians over 96 gestures per row.
The means weight each MOVE-to-MOVE interval equally. The last column is
total time in the wait queue divided by total time between adjacent MOVEs.
The [queue check](../../dispatch.py) requires one complete wait per event,
with no overlap. These measurements characterize injected input on this
Android build. They cannot establish how many physical touch samples a
user would generate.

| Screen | Build | MOVEs per drag | Median MOVE interval ms | Median wait ms | Mean interval ms | Mean wait ms | Time in queue |
|---|---|---:|---:|---:|---:|---:|---:|
| Home | JVM | 76.0 | 11.13 | 10.29 | 11.19 | 10.38 | 92.7% |
| Home | Native | 43.0 | 21.55 | 20.69 | 19.75 | 18.89 | 95.7% |
| Home | Local | 52.0 | 17.95 | 17.12 | 16.30 | 15.49 | 95.0% |
| Home | Legacy | 75.0 | 11.16 | 10.35 | 11.31 | 10.52 | 93.0% |
| Menu | JVM | 76.0 | 11.17 | 10.35 | 11.17 | 10.36 | 92.7% |
| Menu | Native | 69.0 | 11.49 | 10.63 | 12.39 | 11.54 | 93.2% |
| Menu | Local | 84.0 | 11.06 | 10.21 | 10.19 | 9.39 | 92.2% |
| Menu | Legacy | 75.0 | 11.15 | 10.36 | 11.33 | 10.54 | 93.0% |
| Pager | JVM | 76.0 | 11.22 | 10.43 | 11.16 | 10.39 | 93.1% |
| Pager | Native | 44.0 | 20.04 | 19.23 | 19.35 | 18.55 | 95.9% |
| Pager | Local | 53.0 | 18.15 | 17.35 | 16.03 | 15.26 | 95.2% |
| Pager | Legacy | 75.0 | 11.16 | 10.37 | 11.32 | 10.55 | 93.2% |

## Fixed-count control

To give each host the same number of motion events, the [probe](../../probe/src/main/java/com/luckin/clone/probe/PacedSwipe.java)
sent motion events asynchronously on a nominal 90 Hz schedule. This changed only the
test helper. The app binaries, swipe coordinates, direction changes and
screen checks stayed the same. All [144 measured drags](paced/gestures.csv)
delivered exactly 76 MOVEs each, for 10,944 in total.

There were six counterbalanced rounds per screen for the matched builds.
The [trial data](paced/scroll.csv) use the same frame and CPU definitions
as the main comparison. The median MOVE interval is the median of the
24 per-drag medians. A short measurement window can include a boundary
frame and yield a rate slightly above 90 FPS.

| Screen | Build | MOVEs per drag | Median interval ms | FPS | Long gaps | CPU ms/frame | CPU ms/s |
|---|---|---:|---:|---:|---:|---:|---:|
| Home | JVM | 76.0 | 11.24 | 90.10 | 1/1,815 (0.06%) | 9.18 | 826 |
| Home | Native | 76.0 | 11.24 | 89.42 | 9/1,804 (0.50%) | 10.29 | 924 |
| Menu | JVM | 76.0 | 11.25 | 90.12 | 0/1,816 (0.00%) | 7.81 | 704 |
| Menu | Native | 76.0 | 11.13 | 89.94 | 3/1,816 (0.17%) | 8.98 | 808 |
| Pager | JVM | 76.0 | 11.28 | 89.81 | 0/1,810 (0.00%) | 9.68 | 869 |
| Pager | Native | 76.0 | 11.25 | 89.13 | 13/1,794 (0.72%) | 12.30 | 1,096 |

The median dispatch duration was 851.6 ms. None of the 10,800 adjacent
MOVE intervals exceeded 25 ms. Native used more app CPU per frame in all
18 paired rounds, by **12.1% on Home, 15.0% on Menu and 27.0% on the
pager** at the respective medians. Use the within-run comparisons here. The fixed-count
run used a different injection path, fewer rounds and a cooler device.
Absolute CPU times across the two runs can reflect any of those changes.
The trace counts dispatches to the window. The app can still batch
the samples it processes.

## Response from rest

### Tap Order

From Account in portrait, the runner tapped (640, 2213) and checked the
empty orders screen. The app layer must be quiet for 100 ms before DOWN
and submit its next buffer after DOWN. A new frame may show press feedback
before the destination is fully visible. The clock starts at dispatch, so
these measurements exclude physical input hardware latency.

| Build | DOWN to submit ms | Submit to display ms | DOWN to display ms (Q1–Q3) |
|---|---:|---:|---:|
| JVM | 14.97 | 28.02 | 43.41 (39.91–50.18) |
| Native | 20.12 | 26.63 | 46.23 (40.18–53.35) |
| Local | 22.34 | 24.64 | 46.92 (44.77–51.86) |
| Legacy | 14.55 | 28.56 | 45.80 (41.69–49.95) |

Native submitted later than JVM in 20 of 24 paired rounds. The final
presentation times overlapped substantially. Native presented earlier in
11 pairs and later in 13. The paired median difference was +0.56 ms,
with the middle half between −5.55 and +9.56 ms. The [repeated trial](retries.json)
affected Local. Excluding its entire round as a sensitivity check gives
43.01 ms for JVM and 46.41 ms for Native.

### Drag Account

To make the static Account page scrollable, the test rotated to landscape
and dragged on the blue header. Every [trial](account/scroll.csv) had zero
presentations in the one-second idle baseline. Each of the [384 drags](account/gestures.csv)
passed the same 100 ms quiet check as the tap test and produced a new
submission. Vertical displacement and return were checked against the
login button.

| Build | DOWN to display ms (Q1–Q3) | MOVEs per drag | FPS | Long gaps | CPU ms/frame |
|---|---:|---:|---:|---:|---:|
| JVM | 93.17 (91.65–95.24) | 76 | 80.17 | 34/6,478 | 5.77 |
| Native | 94.55 (92.71–96.23) | 76 | 79.79 | 44/6,448 | 6.78 |
| Local | 94.79 (93.55–97.37) | 99 | 79.63 | 47/6,444 | 6.74 |
| Legacy | 95.98 (93.23–98.29) | 76 | 79.98 | 42/6,463 | 6.45 |

The median paired response difference was +1.05 ms for Native, with the
middle half between −1.00 and +3.70 ms. Native used 17.4% more CPU per
frame than JVM. The rate includes the time spent waiting for movement
to start. Once frames were appearing, the median trial P95 gap was
11.31 ms for JVM and 11.33 ms for Native. No interval between successive
frames exceeded 25 ms. [Queue data](account/dispatch.csv) show how input
delivery varied in this scenario.
