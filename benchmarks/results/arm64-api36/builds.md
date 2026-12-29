# Release builds and UI checks

[Timing results](README.md) · [Build the port](../../../androidNative/README.md) · [Repeat the checks](../../README.md)

## The same shopping flow

These are screenshots from the [automated UI test](../../smoke.py) on the
1080 × 2400 ARM64 emulator with animations at 1×. Controlled Home skips the demo
timers. The illustrations and cart continue to animate. The captures use the
same prices, tab order and catalog on each host.

| Screen | JVM | Android Native |
|---|---|---|
| Home | <img src="screenshots/jvm-home.png" alt="JVM Home with a hero pager and recommended products" width="240"> | <img src="screenshots/native-home.png" alt="Native Home with a hero pager and recommended products" width="240"> |
| Menu | <img src="screenshots/jvm-menu.png" alt="JVM Menu with categories, a product grid and the floating cart" width="240"> | <img src="screenshots/native-menu.png" alt="Native Menu with categories, a product grid and the floating cart" width="240"> |
| Two lattes | <img src="screenshots/jvm-quantity.png" alt="JVM latte dialog with quantity two and price $13.60" width="240"> | <img src="screenshots/native-quantity.png" alt="Native latte dialog with quantity two and price $13.60" width="240"> |

All four measured builds passed 16 checks each. The test opened a product from
Home, dismissed it with Back, switched to Menu, chose Coconut Series and added
two $6.80 lattes. The existing $11.05 cart changed from one item to three
items and $24.65. It visited Order and Account, rotated to landscape and back,
navigated back to Home, then tested process recreation on Menu.

The “Recommend for You” heading began at (42, 1378) on all four builds.
There are small differences in text spacing, shadows and status icons. Accessibility
also groups controls differently. For example, on Account the JVM's Order label
had bounds (608, 2265) to (673, 2295). Native exposed the full tab from
(574, 2164) to (706, 2316). The common tap at (640, 2280) fell inside both.

## Host regressions

**Vertical flings.** [The input patch](../../../androidNative/ui/AndroidNativeInput.patch)
supplies the original event position for historical samples. The velocity tracker
was reading zeros for batched moves. In a separate [regression test](../../fling.py)
each trial launched controlled Home, dragged up 1,030 px over 850 ms and waited one
second. Displacement includes the fling after release. A pass required the heading
to remain visible and move up by at least 840 px.

| Public alpha UI | Trials | Ended back at the top | Passed | Median displacement | Range |
|---|---:|---:|---:|---:|---:|
| [Prebuilt](fling-prebuilt.csv) | 20 | 14 | 4 | 0 px | 0–1,054 px |
| [Recompiled with patches](fling-patched.csv) | 20 | 0 | 20 | 1,142.5 px | 1,124–1,153 px |

**Restoring a task.** The alpha host decoded a saved map into a read-only
collection. Navigation tried to remove an entry when restoring a destination
and threw `UnsupportedOperationException`. [The saved-state patch](../../../androidNative/ui/AndroidNativeSavedState.patch)
decodes it into a mutable map. The test backgrounded the task, killed its
process with `am kill`, verified the PID disappeared and relaunched from the
launcher intent. Menu returned in a new process and the Order tab still worked.
The check covers the navigation state. The upstream mock cart has no persistent store.

Both changes apply to the host UI sources during the Native build. The app uses
the original gestures and Navigation Compose. The original Maven archive remains
intact. [Framework revisions and checksums](framework.json) identify both inputs,
the two patches and the prebuilt diagnostic APK.

## What the APKs contain

The measured releases all target ARM64, use local debug signing, run R8 and
shrink resources. [The APK inspection](apks.json) pairs each file with the
[installed hash](device.json). The four bundled font files match byte for byte.
Sizes here are bytes in the APK file or uncompressed bytes for individual entries.

| Measured release | APK | MiB | DEX | Native library |
|---|---:|---:|---:|---:|
| Legacy JVM | 1,310,574 | 1.25 | 1,833,224 | 10,096 |
| Matched JVM | 1,415,090 | 1.35 | 1,888,564 | 9,952 |
| Native | 19,482,979 | 18.58 | 19,248 | 19,149,928 |
| Native with local libraries | 19,491,551 | 18.59 | 19,248 | 19,158,504 |

The JVM APKs bundle AndroidX Graphics Path. The Native APKs keep Android
service callbacks in DEX and store `libluckin.so` uncompressed. The library
contains the app, Compose, Kotlin/Native runtime and Skiko. The public Native APK
is 17.23 MiB larger than the matched JVM APK. This is the on-disk APK size.
Download compression and installed footprint are separate measurements.

The [analyzer](../../apks.py) matched the public Native library's executable
`.text` against the unstripped link output and counted each code range once.
Of 11,872,628 bytes, Kotlin symbols named for this app cover 393,080 bytes
(3.3%) and `androidx.compose` symbols cover 3,417,788 (28.8%). Other Kotlin
symbols cover 1,279,436 bytes, other symbols 6,673,524 and unmapped bytes
108,800. Inlined code is counted in its containing function.

### Ordinary release APKs

Each [ordinary native build](releases.json) packages a single ABI. The ordinary JVM APK includes all
four variants of the AndroidX helper. Signature verification and ZIP alignment
checks passed for the five APKs. Each `libluckin.so` has 16 KiB ELF LOAD
alignment and exports only `ANativeActivity_onCreate`.

| Build | APK bytes | MiB | Execution check |
|---|---:|---:|---|
| JVM | 1,464,639 | 1.40 | ARM64 emulator |
| Native arm64-v8a | 19,482,971 | 18.58 | ARM64 emulator |
| Native armeabi-v7a | 17,180,185 | 16.38 | Build and binary checks only |
| Native x86_64 | 21,426,496 | 20.43 | Build and binary checks only |
| Native x86 | 20,986,521 | 20.01 | Build and binary checks only |

A fresh clone of [`771a8cf`](https://github.com/overpas/kmp-luckin-coffee-clone/commit/771a8cfe0a97c81801525d60ed12908ac81f3b85)
built the JVM and ARM64 Native releases with the Gradle build cache disabled.
The uncompressed APK entries matched the earlier local builds except for the
embedded Git revision. A launcher start without intent extras on both ordinary
APKs showed the first banner and automatically advanced to “LUCKIN DAY”.
These launches used the emulator’s original animator scale of zero. The app
keeps the simulated 600 ms loading delay in this mode. Both ordinary releases
also passed the shopping, rotation and task restoration checks at 1×.

Android release lint found no errors. The ARM64 build reports cover version
and ABI targeting, attributes used only on newer Android releases and unused
or incomplete adaptive icon resources. Build checks also covered the desktop
distributable, Wasm development bundle, iOS ARM64 compilation and iOS simulator
framework link. The Intel simulator compatibility configuration compiled
separately. Runtime testing was confined to the Android ARM64 emulator.
