<div align="center">

# ☕ Luckin Coffee Clone

### Kotlin Multiplatform + Compose Multiplatform

**1 Codebase → 4 Platforms: Android • iOS • Web • Desktop**

[![Kotlin](https://img.shields.io/badge/Kotlin-2.4.20-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org)
[![Compose](https://img.shields.io/badge/Compose_Multiplatform-1.13.0-4285F4?logo=jetpackcompose&logoColor=white)](https://www.jetbrains.com/lp/compose-multiplatform/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](#-license)
[![Platform](https://img.shields.io/badge/Platform-Android%20|%20iOS%20|%20Web%20|%20Desktop-blue)]()

</div>

---

## Android Native experiment

This branch runs [Phạm Thành Nhân’s Luckin Coffee UI](https://github.com/salem98/kmp-luckin-coffee-clone/tree/b42599fe6bafbee3323db12c3c3f45f457c213b6)
on both Android hosts. The same shared Kotlin screens, navigation and mock catalog run in
a regular Android activity on ART and in a Kotlin/Native shared library on `NativeActivity`.

- [Build the two Android apps and inspect the two host fixes](androidNative/README.md)
- [Compare the screens and ARM64 APKs](benchmarks/results/arm64-api36/builds.md)
- [Reproduce the interaction tests and Perfetto comparison](benchmarks/README.md)
- [Read the Pixel 5 measurements on Android 14](benchmarks/results/pixel5-api34/README.md)
- [Read the ARM64 Android 16 emulator results](benchmarks/results/arm64-api36/README.md)

The same release APKs ran on both devices. These are median times to the first
presented frame of populated Home across 24 rounds per scenario.

| Device | Cold JVM | Cold Native | Warm JVM | Warm Native |
|---|---:|---:|---:|---:|
| Pixel 5, 90 Hz | 277.66 ms | 281.13 ms | 129.06 ms | 254.53 ms |
| ARM64 emulator, 60 Hz | 188.18 ms | 182.15 ms | 82.94 ms | 139.44 ms |

Warm launches recreate the activity in the same process. On the Pixel 5, both
builds kept the animated screens near 90 FPS. Native used 9.6–17.6% more app
CPU per frame during the scripted swipes. The [input measurements](benchmarks/results/pixel5-api34/interaction.md)
also show how often Android delivered motion events to each host.

Quick start for an ARM64 Android device with the SDK, NDK and JDK installed

```sh
python3 scripts/prepare-android-native.py
./gradlew --max-workers=3 -PandroidNative=arm64-v8a :androidApp:assembleRelease :nativeApp:assembleRelease
```

Both release APKs are locally debug-signed for testing. Ordinary Android, iOS, web and desktop
builds work without the Native repository or the Gradle property.

---

## 🎯 Giới thiệu

Đây là dự án **clone UI ứng dụng Luckin Coffee** được xây dựng hoàn toàn bằng **Kotlin Multiplatform (KMP)** và **Compose Multiplatform** - công nghệ cho phép viết 1 lần, chạy trên nhiều nền tảng.

> 💡 **Mục đích**: Học tập, nghiên cứu và chia sẻ kiến thức về cross-platform development với Kotlin.

---

## ✨ Tính năng nổi bật

| Feature | Mô tả |
|---------|-------|
| 🎨 **Premium UI** | Giao diện cao cấp với animations mượt mà |
| 🎠 **Hero Carousel** | Banner slider với lerp transitions |
| ✨ **Shimmer Effect** | Loading skeleton hiện đại |
| 📱 **Edge-to-Edge** | Tận dụng toàn bộ màn hình, xử lý safe area |
| 🎯 **Canvas Icons** | Icons tự vẽ bằng code, không cần assets |
| 🌈 **Luckin Blue Theme** | Hệ thống theme chuẩn brand identity |

---

## 🛠️ Tech Stack

```
📦 Kotlin Multiplatform (KMP)
├── 🎨 Compose Multiplatform 1.13.0
├── 🧭 Navigation Compose
├── 🎯 Material 3 Design
├── 📐 Window Insets (Safe Area)
└── 🔤 Typography (FontFamily.Default)
```

---

## 📱 Các màn hình

| Màn hình | Mô tả |
|----------|-------|
| 🏠 **Home** | Hero banner, danh sách sản phẩm cuộn ngang |
| ☕ **Menu** | Danh mục, lưới sản phẩm và giỏ hàng |
| 🛒 **Order** | Danh sách đơn hàng với animations |
| 👤 **Account** | Thông tin tài khoản, settings |
| 📦 **Product Detail** | Popup chi tiết sản phẩm |

---

## 🚀 Cài đặt & Chạy

### Yêu cầu
- JDK 21
- Android SDK 37.2
- Kotlin 2.4.20

### Clone project

```bash
git clone -b android-native https://github.com/overpas/kmp-luckin-coffee-clone.git
cd kmp-luckin-coffee-clone
```

### Chạy Android

```bash
./gradlew :androidApp:installDebug
```

### Chạy Desktop

```bash
./gradlew :composeApp:run
```

### Chạy Web (WASM)

```bash
./gradlew :composeApp:wasmJsBrowserDevelopmentRun
```

---

## 📂 Cấu trúc dự án

```
androidApp/                # Android JVM
androidNative/             # Kotlin/Native và hai bản vá Compose UI
nativeApp/                 # Android NativeActivity APK
benchmarks/                # Kiểm thử và đo hiệu năng
composeApp/
└── src/
    ├── commonMain/          # 🎯 Code dùng chung cho tất cả platforms
    │   └── kotlin/
    │       └── com/luckin/clone/
    │           ├── ui/
    │           │   ├── components/   # UI Components
    │           │   ├── screens/      # Các màn hình
    │           │   └── theme/        # Theme, Colors, Typography
    │           ├── data/             # Models, Mock data
    │           └── navigation/       # Navigation setup
    │
    ├── iosMain/             # 🍎 Code riêng iOS
    ├── desktopMain/         # 🖥️ Code riêng Desktop
    └── wasmJsMain/          # 🌐 Code riêng Web
```

---

## 🎨 UI Components

### Đã implement:
- ✅ `HeroBannerCarousel` - Auto-sliding banner với page indicators
- ✅ `AnimatedProductCard` - Card sản phẩm với hover/press animations
- ✅ `CategorySidebar` - Sidebar phân loại với scroll fade
- ✅ `ShimmerEffect` - Loading placeholder
- ✅ `LuckinIcons` - Custom Canvas-drawn icons
- ✅ `ProductDetailPopup` - Bottom sheet chi tiết sản phẩm
- ✅ `ScreenScaffold` - Base layout với safe area handling

---

## 📚 Học được gì từ dự án này?

1. **Kotlin Multiplatform Architecture** - Cách tổ chức code shared/platform-specific
2. **Compose Multiplatform** - Xây dựng UI declarative cho multi-platform
3. **Custom Animations** - Lerp transitions, spring animations
4. **Canvas Drawing** - Vẽ icons/graphics bằng code
5. **Theme System** - Xây dựng Design System hoàn chỉnh
6. **Edge-to-Edge UI** - Xử lý safe area insets đúng cách

---

## 🤝 Đóng góp

Mọi đóng góp đều được chào đón! Hãy:

1. ⭐ **Star** repo nếu thấy hữu ích
2. 🍴 **Fork** và tạo Pull Request
3. 🐛 **Report bugs** qua Issues
4. 💡 **Đề xuất features** mới

---

## 📞 Liên hệ

Có thắc mắc gì về KMP/Compose Multiplatform? Liên hệ mình qua:

<div align="center">

[![Facebook](https://img.shields.io/badge/Facebook-Phạm_Thành_Nhân-1877F2?style=for-the-badge&logo=facebook&logoColor=white)](https://fb.me/ptnhan98)

</div>

---

## 📄 License

```
MIT License

Copyright (c) 2026 Phạm Thành Nhân

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
```

---

<div align="center">

**Made with ❤️ and ☕ in Vietnam**

*Nếu dự án này giúp ích cho bạn, hãy cho mình một ⭐ nhé!*

</div>
