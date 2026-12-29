# Scrolling and touch response

[Overview](README.md) · [Trial data](scroll.csv) · [Individual gestures](gestures.csv) · [Taps](tap.csv) · [Method](../../README.md)

## Animated content

The three animated workloads produced **59,264 app presentations during 1,152
drags**. Every trial included four alternating 850 ms drags after a round trip
to warm up the layout. The runner confirmed movement or the new banner text
after each drag. These are medians over 24 trials per build and workload, except
for the pooled gap counts.

| Screen | Build | FPS | P95 gap ms | Gaps over 25 ms | CPU ms/frame | CPU ms/s | CPU ms/s before touch |
|---|---|---:|---:|---:|---:|---:|---:|
| home | JVM | 59.49 | 20.73 | 6/4,804 (0.12%) | 5.02 | 299 | 271 |
| home | Native | 60.46 | 20.45 | 1/4,877 (0.02%) | 5.55 | 337 | 349 |
| home | Local | 60.40 | 20.58 | 2/4,882 (0.04%) | 5.51 | 333 | 342 |
| home | Legacy | 59.75 | 20.69 | 3/4,840 (0.06%) | 4.75 | 282 | 243 |
| menu | JVM | 59.57 | 20.59 | 5/4,802 (0.10%) | 4.43 | 264 | 221 |
| menu | Native | 60.40 | 20.20 | 5/4,876 (0.10%) | 5.35 | 322 | 293 |
| menu | Local | 60.32 | 20.05 | 3/4,877 (0.06%) | 5.28 | 318 | 287 |
| menu | Legacy | 59.47 | 20.49 | 4/4,804 (0.08%) | 4.56 | 270 | 217 |
| pager | JVM | 59.48 | 19.44 | 8/4,802 (0.17%) | 4.52 | 269 | 240 |
| pager | Native | 60.31 | 19.15 | 7/4,867 (0.14%) | 5.68 | 344 | 327 |
| pager | Local | 60.34 | 19.20 | 14/4,872 (0.29%) | 5.79 | 350 | 325 |
| pager | Legacy | 59.56 | 19.61 | 11/4,809 (0.23%) | 4.65 | 277 | 256 |

All four builds ran close to the 60 Hz ceiling. The runner counts completed
presentations within short DOWN–UP intervals, so a boundary can push the
calculated rate slightly above 60. P95 is the median of per-trial 95th
percentiles, using gaps inside each drag. Gaps above 25 ms indicate uneven
pacing on this display. They do not directly count Android jank events.

Native used **10.7% more app CPU per frame on Home, 20.6% more on Menu and
25.6% more on the pager** than the matched JVM build. In 70 of the 72 paired
rounds Native used more CPU per frame. The differences between the local
and public Native medians were much smaller, ranging from −1.3% to +1.9%.

Even without input, the app kept animating. All four builds presented a
median of 60 frames in the one-second baseline before the first drag. The
baseline includes automatic artwork and badge animation. Its CPU cost can be
as high as the cost during input, and the visible content changes as it scrolls.

### Where the CPU time went

These are scheduled milliseconds per presented frame across all app threads.
The render thread is the thread that submits the app buffer. The CPU split
excludes GPU and compositor work. Each column is a separate median.

| Screen | Build | Main | Render | Other | Total |
|---|---|---:|---:|---:|---:|
| home | JVM | 2.07 | 2.76 | 0.19 | 5.02 |
| home | Native | 3.05 | 2.23 | 0.29 | 5.55 |
| home | Local | 3.08 | 2.22 | 0.25 | 5.51 |
| home | Legacy | 1.83 | 2.80 | 0.31 | 4.75 |
| menu | JVM | 1.66 | 2.51 | 0.27 | 4.43 |
| menu | Native | 2.68 | 2.39 | 0.28 | 5.35 |
| menu | Local | 2.68 | 2.36 | 0.22 | 5.28 |
| menu | Legacy | 1.67 | 2.56 | 0.30 | 4.56 |
| pager | JVM | 1.87 | 2.44 | 0.22 | 4.52 |
| pager | Native | 2.69 | 2.77 | 0.26 | 5.68 |
| pager | Local | 2.74 | 2.77 | 0.25 | 5.79 |
| pager | Legacy | 1.81 | 2.57 | 0.32 | 4.65 |

Native used more main-thread time in every paired drag trial. On Home, the
Native GL worker spent about half a millisecond less CPU per frame than
HWUI RenderThread, partially offsetting the difference. On the horizontal
pager, both the main thread and the GL worker used more CPU.

### Did both lists move the same distance?

After a 1,030 px upward drag on Home the reference heading moved 1,125–1,159 px
across all four builds, including the fling. Each reverse drag returned it to
within 22 px of the original position. On Menu the exposed Native card's top
edge stops at the fixed header, while JVM exposes the product title. The
top-edge check confirms the direction of the drag. Its magnitude depends on
the accessibility node and clipping.

A [separate Menu check](menu-bottom.csv) tracked the bottom of the same card
or label, which stayed visible. After a 680 px drag and a one-second pause the
median displacement was **722.5 px JVM and 725 px Native**. Legacy moved
722.5 px and Local 725.5 px. This used six fresh launches per build. Horizontal
paging was checked by the title of the newly visible banner in each direction.

## When did the UI respond?

The first presentation after DOWN was already being submitted **before DOWN
in 1,144 of 1,152 drags**. A typical 7–9 ms wait for that presentation includes
an animation already in flight. Requiring a fresh submission helps, but
another animation can still produce the next buffer. Two checks on a settled
Account screen make the timing easier to interpret.

### Tap from Account to Order

The runner tapped the same position on the Order tab after Account settled.
It checked that the empty orders view appeared. No app buffer had been
presented in the preceding 100 ms. The first subsequent buffer had to be
submitted at or after InputDispatcher sent DOWN.

| Build | DOWN to submission ms | Submission to display ms | DOWN to display ms (Q1–Q3) |
|---|---:|---:|---:|
| JVM | 21.24 | 8.79 | 30.47 (26.33–36.64) |
| Native | 25.61 | 13.70 | 40.34 (33.22–48.53) |
| Local | 27.83 | 8.02 | 35.74 (32.25–39.87) |
| Legacy | 27.74 | 9.92 | 35.55 (32.51–42.37) |

The median difference between Native and JVM was 9.87 ms. Native presented
later in 19 of 24 matched rounds. The local libraries reduced the median by
4.60 ms relative to public Native. The paired difference was less consistent,
with Local earlier in 16 rounds and a median change of −2.09 ms (Q1–Q3
−13.57 to +4.17 ms). The two component columns are independent medians.

This measures the first app presentation, which can include press feedback.
It excludes hardware input latency and does not time the end of the tab transition.

### Drag from rest

In a separate [landscape run](account/device.json) each app started on the
settled Account screen, which has a longer scroll range in landscape.
The runner dragged on the plain blue header to the left of the login button,
moving 390 px over 850 ms. The test followed the button's vertical position.
It moved 384–402 px from the reference position and returned within 13 px.

All [384 gestures](account/gestures.csv) began without a presentation in
the preceding 100 ms or an in-flight first frame. Each of the [96 trials](account/scroll.csv)
also had zero app presentations in the one-second idle sample. The response
column shows the median and quartiles of 24 trial medians per build.

| Build | DOWN to display ms (Q1–Q3) | FPS | P95 gap ms | Gaps over 25 ms | CPU ms/frame |
|---|---:|---:|---:|---:|---:|
| JVM | 85.49 (81.60–88.78) | 53.99 | 19.63 | 10/4,356 (0.23%) | 5.59 |
| Native | 86.54 (84.44–89.02) | 54.06 | 19.74 | 57/4,342 (1.31%) | 6.09 |
| Local | 87.30 (83.10–89.99) | 54.22 | 20.16 | 43/4,345 (0.99%) | 6.00 |
| Legacy | 86.22 (82.80–87.66) | 53.96 | 19.73 | 15/4,350 (0.34%) | 5.61 |

The [response distributions](account/summary.csv) overlap. The median paired
Native minus JVM difference was +3.40 ms (Q1–Q3 −1.00 to +6.97 ms). There
was no consistent improvement from the local libraries on this drag. Local
was earlier than public Native in 13 of 24 rounds. Native had more long gaps
than JVM and used 8.8% more CPU per presented frame.

DOWN to presentation includes the time spent moving far enough to begin
scrolling. The frame rate counts the entire input interval, including that
initial wait. It cannot be compared directly with the already animating
portrait screens. Screen orientation, gesture speed and content also differ.

### Input spacing on the animated screens

For reference, these are the timing diagnostics behind the animated workloads.
“Fresh” measures DOWN to the first presentation submitted at or after DOWN.
Parentheses show the middle half of the 24 per-trial medians. The final
columns use the spacing between successive MOVE deliveries within a drag.
The median MOVE gap is the median of all 96 per-gesture medians.

| Screen | Build | Next display ms | Fresh ms (Q1–Q3) | First already queued | MOVE gap ms | MOVE gaps over 25 ms |
|---|---|---:|---:|---:|---:|---:|
| home | JVM | 7.45 | 36.67 (23.88–40.19) | 91/96 | 16.57 | 4/4792 |
| home | Native | 7.32 | 39.08 (37.42–40.34) | 96/96 | 16.69 | 101/4687 |
| home | Local | 8.91 | 39.97 (37.68–41.41) | 96/96 | 16.41 | 105/4915 |
| home | Legacy | 8.47 | 42.43 (39.42–43.63) | 96/96 | 16.64 | 6/4791 |
| menu | JVM | 7.68 | 39.05 (34.26–40.76) | 95/96 | 16.60 | 0/4799 |
| menu | Native | 7.38 | 39.39 (37.28–41.55) | 96/96 | 16.69 | 121/4673 |
| menu | Local | 7.40 | 39.47 (38.51–41.24) | 96/96 | 16.45 | 120/4906 |
| menu | Legacy | 8.84 | 38.33 (30.32–42.50) | 96/96 | 16.58 | 1/4798 |
| pager | JVM | 8.60 | 38.90 (36.21–40.12) | 96/96 | 16.65 | 8/4795 |
| pager | Native | 7.99 | 38.97 (36.36–40.48) | 96/96 | 16.65 | 103/4688 |
| pager | Local | 7.68 | 38.30 (34.75–39.83) | 96/96 | 16.55 | 96/4913 |
| pager | Legacy | 8.02 | 36.77 (30.43–41.25) | 94/96 | 16.63 | 14/4785 |

There were more long gaps between MOVE deliveries on both Native builds.
These are InputDispatcher events, which can batch touch samples. The app
still presented frames between events. The [fling regression](builds.md#host-regressions)
tested the independent question of whether the final scroll position made sense.
