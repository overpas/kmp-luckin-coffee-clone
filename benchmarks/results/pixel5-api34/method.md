# How the Pixel 5 run was collected

[Results](README.md) · [Benchmark runner](../../README.md) · [Device and APK hashes](device.json)

## Device controls

The phone ran Android 14 build `UP1A.231105.001.B2` on a Qualcomm SM7250
with eight CPU cores, an Adreno 620 and 4 KiB memory pages. The display
was 1080 × 2340 at 440 dpi. SurfaceFlinger reported 11,111,111 ns per
refresh. The driver checked this before every trial and verified the display
schedule in each trace. The phone stayed on external power. Battery saver
was off. The existing stay-awake setting kept the display on. Window and
transition animations were 1×, and the animator scale used Android's default.

Android reported [light thermal throttling](https://developer.android.com/reference/android/os/PowerManager#THERMAL_STATUS_LIGHT)
before every primary trial. Battery temperatures are from the battery
service and do not give the CPU temperature. The phone charged during
collection, so the repeated launch order matters. The CPU numbers measure
scheduled time summed across the app's threads. They do not measure cycles,
battery drain or energy.

| Primary group | Trials | Battery charge | Battery temperature |
|---|---:|---:|---:|
| Original loader | 96 | 28–40% | 34.1–35.6 °C |
| Cold populated Home | 96 | 40–52% | 34.8–36.3 °C |
| Warm recreation | 96 | 52–62% | 36.1–36.5 °C |
| Home | 96 | 62–76% | 36.0–36.3 °C |
| Menu | 96 | 77–93% | 35.7–36.1 °C |
| Pager | 96 | 93–100% | 35.0–35.7 °C |
| Order tap | 96 | 100% | 33.4–35.0 °C |

The follow-up checks ran at 100% charge. For Account, battery temperature
ranged from 30.6 to 33.4 °C. Android reported light throttling for the first
six trials and none for the remaining 90. It reported none for the separate
Skiko traces (30.6–30.9 °C), memory samples (31.0–31.5 °C) and paced
swipes (31.8–33.4 °C).

## Identical app binaries

The four isolated release packages and the original visibility probe matched
the [emulator inputs](../arm64-api36/device.json) byte for byte. The phone
had none of these packages before testing. Each app passed a shopping flow
including the product dialog, adding items, cart totals, all tabs, Back,
rotation and restoration of Menu after the process was killed.

The Native accessibility bounds included an extra 136 px in portrait on this
device. That matched the cutout height. The “Recommend for You” text was
drawn on the same pixel rows in both apps. The driver compensated only when
tapping a Native element or checking the tap's bounds. Both apps used
(640, 2213) for the timed tap on Order. The first product badge was visible
even when the product title fell below the fold. The Home check used that
badge along with the navigation and recommendation labels.

Each group starts by clearing only the selected benchmark packages, requesting
ART `speed` compilation and warming each app once. Every primary scenario
and the landscape Account test use all 24 permutations of the four builds.
Each build appears six times in each slot. The order is shuffled with seed
42. Paired comparisons subtract the observations from the same round.
A reported difference between medians can differ from the median of these
paired differences. Scenarios ran consecutively, so compare builds within
a scenario first.

## Traces and acceptance checks

The [Android 14 runner](https://github.com/overpas/kmp-luckin-coffee-clone/commit/4d6027a5bd00886b4fba7ff91cda7cb15f72132f)
uses Android's motion dispatch to the app plus SurfaceFlinger's independent
touch state. Android 14 traces on this device lack the explicit action
labels used on the emulator. See the [input and display checks](../../README.md#pixel-5-over-usb).
The [extended analysis](https://github.com/overpas/kmp-luckin-coffee-clone/commit/18791cb0dd44d8b4e5cd0ba3f892b4d576fa4c25)
also measures queue waits, main-thread CPU during destruction and the nested
`performDestroy` interval.

The first attempt at [trial 609](retries.json), a tap on Local, contained
two app dispatches but only the reset of the touch boost signal. The runner
required the matching activation as well. It retained that trace separately,
verified the preceding 608 trace hashes and repeated the missing slot at
the beginning of round 9 after the standard preparation step. The same
check passed on retry. The primary command was resumed while the optional
diagnostics were being added. Their input and memory modes were off.
The complete primary run passed replay with the extended analyzer. No
completed timing was removed for being unusually high or low.

Raw system traces and memory dumps stay on the measurement host. Each
published traced trial includes a SHA-256 for the source trace. The CSVs can
be checked without a phone using the [offline commands](#offline-validation).

The original visibility probe was used for every launch, memory, quiet
drag and synchronous input comparison. Only the separate fixed-count test
used the [updated helper](https://github.com/overpas/kmp-luckin-coffee-clone/commit/711bb279d9551b1fc025b43d0c841ed45ea33d5e).
The initial two-trial pilot exposed a delay while Android prepared DOWN.
The final helper starts its movement timer after that call returns. The
pilot is excluded from all reported measurements. The [control metadata](paced/device.json)
records the updated helper hash and the unchanged app hashes.

## Collection commands

After building and installing the four packages and the test helper as
described in the [runner instructions](../../README.md), use these commands
on a dedicated Pixel 5 with the same display and navigation configuration.
The VM uses Android Bridge with a shared USB phone. With a direct adb
connection omit the bridge prefix. The current probe supports both input
modes, so one installation is sufficient to repeat the experiments.

```sh
android-bridge status
export LUCKIN_NATIVE_TOP_INSET=136 LUCKIN_ORDER_Y=2213
source benchmarks/.venv/bin/activate
android-bridge run --usb python benchmarks/smoke.py --apps jvm native legacy local --rotate --animations
android-bridge run --usb python benchmarks/compare.py --monitor --animations \
    --apps legacy jvm native local --rounds 24 --out benchmarks/runs/pixel5-main
android-bridge run --usb python benchmarks/compare.py --monitor --animations \
    --apps legacy jvm native local --rounds 24 --cases account --out benchmarks/runs/pixel5-account
android-bridge run --usb python benchmarks/compare.py --monitor --animations \
    --apps native local --rounds 12 --cases cold warm --trace-app --out benchmarks/runs/pixel5-profile
android-bridge run --usb python benchmarks/memory.py --monitor --animations \
    --rounds 12 --out benchmarks/runs/pixel5-memory
android-bridge run --usb python benchmarks/memory.py --monitor --animations \
    --rounds 12 --warm --out benchmarks/runs/pixel5-memory-warm
android-bridge run --usb python benchmarks/compare.py --monitor --animations \
    --apps jvm native --cases home menu pager --input-hz 90 --rounds 6 --out benchmarks/runs/pixel5-paced
unset LUCKIN_NATIVE_TOP_INSET LUCKIN_ORDER_Y
```

For a new collection, replay the local traces to derive the stage and
queue tables. For example, from the repository root run

```sh
r=benchmarks/runs/pixel5-main
python benchmarks/report.py "$r" --traces "$r/traces" --stages
python benchmarks/dispatch.py "$r" --traces "$r/traces"
```

## Offline validation

```sh
r=benchmarks/results/pixel5-api34
python benchmarks/report.py "$r" --pair native jvm
python benchmarks/dispatch.py "$r"
python benchmarks/report.py "$r/account" --pair native jvm
python benchmarks/dispatch.py "$r/account"
python benchmarks/report.py "$r/profile" --pair local native
python benchmarks/memory.py --check "$r/memory"
python benchmarks/memory.py --check "$r/memory-warm"
python benchmarks/report.py "$r/paced" --pair native jvm
```
