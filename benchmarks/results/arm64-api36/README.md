# Luckin Coffee on an ARM64 Android 16 emulator

29 December 2026 · [Same APKs on Pixel 5](../pixel5-api34/README.md) · [Build instructions](../../../androidNative/README.md) · [Reproduction](../../README.md) · [Screenshots and APKs](builds.md)

**Native and JVM both kept the animated screens near 60 FPS.** The Native
build used more app CPU per frame and more memory. It presented populated
Home about 6 ms earlier from a cold process, but 56.5 ms later when
Android recreated the activity in the same process.

| Measurement | JVM | Native | Local | Legacy |
|---|---:|---:|---:|---:|
| Cold populated Home, first presentation (ms) | 188.18 | 182.15 | 181.04 | 185.35 |
| Warm recreation, first presentation (ms) | 82.94 | 139.44 | 143.75 | 74.40 |
| Cold populated Home, PSS (MiB) | 37.9 | 64.2 | 63.7 | 42.3 |
| Home scroll, app CPU (ms/frame) | 5.02 | 5.55 | 5.51 | 4.75 |
| Menu scroll, app CPU (ms/frame) | 4.43 | 5.35 | 5.28 | 4.56 |
| Horizontal pager, app CPU (ms/frame) | 4.52 | 5.68 | 5.79 | 4.65 |
| Tap Order, DOWN to first presentation (ms) | 30.47 | 40.34 | 35.74 | 35.55 |
| Drag Account from rest, DOWN to first presentation (ms) | 85.49 | 86.54 | 87.30 | 86.22 |
| ARM64 benchmark APK (MiB) | 1.35 | 18.58 | 18.59 | 1.25 |

![Across 24 launches per row, cold presentation times overlap. Warm JVM launches mostly finish earlier, with a smaller group near the Native times.](startup.svg)

- [Startup and memory](startup.md) covers the original 600 ms loader, the
  populated first frame, the launch timeline, CPU by thread, Skiko trace
  sections and Android's memory categories.
- [Scrolling and response](interaction.md) covers 1,152 drags on animated
  screens, 384 drags from rest, 96 taps and the difference between an
  in-flight buffer and a new submission.
- [Build and UI checks](builds.md) includes visual comparisons, release sizes,
  a repeated fling regression test and a process-death test. The public Native
  build needs two small host fixes for this app.

## Which builds were compared?

**JVM** and **Native** are the primary comparison. They run the same Kotlin
screens, mock catalog and navigation graph from
[`771a8cf`](https://github.com/overpas/kmp-luckin-coffee-clone/commit/771a8cfe0a97c81801525d60ed12908ac81f3b85).
JVM uses a regular Android activity and HWUI. Native uses Kotlin/Native,
`NativeActivity` and a Skiko GL worker. It builds against the
[public Android Native alpha](https://github.com/overpas/compose-multiplatform-core/releases/tag/android-native-0.1.0-alpha.1)
plus the two patches. Both can be built from the public fork.

**Local** uses the same patches with a development snapshot of Compose and
Skiko. Its exact reproduction requires those local revisions. **Legacy** uses
the original project's Kotlin 2.1.0 and Compose 1.7.1 with the same launch
controls and release shrinking. The original release disables shrinking.
[Framework identities](framework.json), [APK checks](apks.json) and
[device metadata](device.json) record the exact inputs.

## Conditions and verification

The emulator had four vCPUs, a 1080 × 2400 display at 420 dpi, 4 KiB pages
and Google's OpenGL ES translator on an Apple M5. Animator duration was 1×,
window and transition animation scales were zero and ART used the `speed`
filter. Results apply to this emulator. A phone's graphics drivers, CPU
and refresh rate can change both the timings and the ranking.

For each of seven primary scenarios, each build ran 24 times. All 24
permutations of the four launch positions appeared once per scenario in a
seeded random order. Figures above are medians except for APK sizes.
The [summary](summary.csv) includes quartiles and ranges. The original
traces remain local and each trial row records its trace SHA-256.

The runner stopped at [trial 123](retry.json) when the display period varied
by one nanosecond. The [refresh check](https://github.com/overpas/kmp-luckin-coffee-clone/commit/02848941b89124264bffe0b21164b6a9e45b8cd4)
now allows 1 µs around 16,666,666 ns. The original trace was retained,
the preceding 122 trials were verified, and the missing Legacy launch was
repeated in the same slot. Every accepted primary trace passed replay with
the same tolerance. No completed timing was dropped as an outlier.

The same APKs were used in three follow-up checks with the
[extended runner](https://github.com/overpas/kmp-luckin-coffee-clone/commit/87f596b6c7cf281ece3595da9e27f19e66ec98b8).
All [48 instrumented Native launches](profile/stages.csv) and [96 quiet drag
trials](account/scroll.csv) passed replay. Together with the primary run this
accounts for 816 distinct traces. All [24 memory samples](memory/memory.csv)
were checked against the original Android memory dumps.

From the project root these checks run offline with Python 3.9 or later.
Recording and replaying traces require the [benchmark environment](../../README.md#reproduce).

```sh
result=benchmarks/results/arm64-api36
python3 benchmarks/report.py "$result" --pair native jvm
python3 benchmarks/report.py "$result/account" --pair local native
python3 benchmarks/report.py "$result/profile"
python3 benchmarks/memory.py --check "$result/memory"
```
