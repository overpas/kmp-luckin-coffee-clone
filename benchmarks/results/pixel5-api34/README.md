# Luckin Coffee on Pixel 5

29 December 2026 UTC · [Test setup and reproduction](method.md) · [Same APKs on the emulator](../arm64-api36/README.md)

**Cold startup was close. Recreating Home took nearly twice as long on
Kotlin/Native.** With a fresh process, Native presented the populated app
first in 11 of 24 pairs. With a running process and a new activity, JVM was
earlier in all 24 pairs. Both app versions kept the animated screens near
90 FPS. Native used more CPU per frame on each of them.

| Median per build | JVM | Native | Local | Legacy |
|---|---:|---:|---:|---:|
| Cold populated Home, first presentation (ms) | 277.66 | 281.13 | 279.94 | 282.86 |
| Warm recreation, first presentation (ms) | 129.06 | 254.53 | 256.41 | 126.10 |
| Cold populated Home, PSS (MiB) | 90.7 | 99.2 | 98.5 | 109.7 |
| Warm recreation, PSS (MiB) | 104.4 | 100.3 | 100.1 | 137.3 |
| Home scroll, app CPU (ms/frame) | 10.41 | 11.41 | 11.57 | 12.67 |
| Menu scroll, app CPU (ms/frame) | 9.19 | 10.36 | 10.41 | 11.79 |
| Pager swipe, app CPU (ms/frame) | 10.93 | 12.86 | 12.90 | 11.73 |
| Tap Order, first presentation after DOWN (ms) | 43.41 | 46.23 | 46.92 | 45.80 |
| Drag Account from rest, first presentation after DOWN (ms) | 93.17 | 94.55 | 94.79 | 95.98 |

## What explains the differences?

- [Launch traces](startup.md) show two consistent delays on warm recreation.
  Native spent a median of 60.34 ms longer destroying the previous activity
  and 55.64 ms longer from resume to first submission, measured within pairs.
  The gap was already present before the compositor received the first frame.
- [Memory measurements](startup.md#memory) depend on activity history. Native
  used 8.4 MiB more proportional memory after cold launch and 4.2 MiB less
  after warm recreation. The untraced memory runs confirmed both
  directions. The JVM Java heap rose from 17.7 to 29.6 MiB
  across those two test scenarios.
- [Interaction traces](interaction.md) show Native using 9.6% more CPU per
  frame on Home, 12.7% more on Menu and 17.6% more on the pager. The
  displayed frame rate hides differences in how frequently the Android
  shell delivered motion events. With [exactly 76 MOVEs per swipe](interaction.md#fixed-count-control),
  Native still used more CPU per frame in all 18 additional pairs.

![Frame rate, MOVE events per drag and CPU per displayed frame for JVM and Native on three screens.](input.svg)

## Which builds?

**JVM** and **Native** are the matched Kotlin 2.4.20 and Compose 1.13.0
builds. JVM uses an Android activity with HWUI. Native uses
`NativeActivity` with the public [Android Native alpha](https://github.com/overpas/compose-multiplatform-core/releases/tag/android-native-0.1.0-alpha.1),
[two host fixes](../../../androidNative/README.md) and a Skiko GL worker.
**Local** uses the same fixes over development snapshots of Compose and
Skiko which are needed to reproduce it. **Legacy** keeps the original
Kotlin 2.1.0 and Compose 1.7.1 dependencies with the same launch controls
and release shrinking.

The APKs match the [earlier builds](../arm64-api36/builds.md) byte for
byte. [Device metadata](device.json) and [framework identities](../arm64-api36/framework.json)
identify the exact inputs. The Pixel ran Android 14 on an Adreno 620 at
90 Hz. The Android 16 emulator ran at 60 Hz on a different graphics stack.
The direction of the warm launch and scroll CPU differences carried over.
The small cold-start advantage for Native on the emulator disappeared on the phone.

## Verification

The [672 primary trials](summary.csv) and [96 Account trials](account/summary.csv)
used all 24 orders of the four builds for each scenario. We also ran
[48 instrumented launches](profile/summary.csv) and [36 trials with paced input](paced/summary.csv).
All 852 accepted traces passed replay. We checked the 48 untraced memory
samples against the original dumps. The [setup notes](method.md) detail
the thermal conditions, input calibration and [one repeated tap](retries.json).
